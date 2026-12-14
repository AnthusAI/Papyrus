"""The ``topicsWrite`` door: how a signed-in editor's own session records a topic analysis and places pending References (PPY-39cc01).

A run, its saved sample and a placement live under ``topics/`` in the site's storage bucket (``topic_runs.py``). The editor and admin groups' sign-in roles may only read there; the data API's
service function writes. ``papyrus topics model`` and ``papyrus topics context`` do their work on the person's own session, so only the *write* goes through the door: the command asks
for an upload address for one key, the function checks who is asking and what the key is for, and answers with an address that accepts exactly that one object. The person's role gains
nothing, and the bytes (a sample may be large) do not pass through the data API.

What the door lets a signed-in session write, and when (the fit's own objects, ``analysis.json`` and ``topics/latest/``, are an operator's and are never offered):

* ``topics/runs/<runId>/run.json`` and ``sample.json``: only while the run does not exist or has ``failed``, so a recorded, running or finished run is never overwritten (the same rule as
  ``topic_runs.request_run``).
* ``topics/context/<runId>.json`` and ``topics/context/latest/<scope>.json``: only for a run that is ``finished``.

The hosted tools run in the tools function, whose role writes ``topics/*`` itself (``allowTopicRunsAccess``), so they use the store directly and never this door.
"""
from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Mapping

from . import topic_runs
from .images.handlers import error_envelope

OPERATION = "topics_write_slot"
URL_LIFETIME_SECONDS = 300
CONTENT_TYPE = "application/json"
_RUN_OBJECT = re.compile(rf"^{re.escape(topic_runs.PREFIX)}runs/(?P<run>topics-[0-9a-f]{{16}})/(?:run|sample)\.json$")
_CONTEXT_OBJECT = re.compile(rf"^{re.escape(topic_runs.PREFIX)}context/(?:(?P<run>topics-[0-9a-f]{{16}})|latest/[A-Za-z0-9_.-]{{1,128}})\.json$")
_RUN_OF_LATEST = re.compile(r"^topics-[0-9a-f]{16}$")

TOPICS_WRITE = ("mutation TopicsWrite($op: String!, $input: AWSJSON, $requestId: ID!, $actorKind: String) "
                "{ topicsWrite(op: $op, input: $input, requestId: $requestId, actorKind: $actorKind) }")


def refusal(key: str, store: topic_runs.Store, run_id: str | None = None) -> str | None:
    """Why a signed-in session may not write this key now, or None when it may."""
    run_match = _RUN_OBJECT.match(key)
    if run_match:
        existing = topic_runs.read_run(store, run_match["run"])
        if existing is not None and existing.get("status") != topic_runs.FAILED:
            return f"Run {run_match['run']} is {existing.get('status')}; a recorded request is never recorded again."
        return None
    context_match = _CONTEXT_OBJECT.match(key)
    if context_match:
        run = context_match["run"] or run_id
        if not run or not _RUN_OF_LATEST.match(run):
            return "Name the run (runId) this placement belongs to."
        record = topic_runs.read_run(store, run)
        if record is None or record.get("status") != topic_runs.FINISHED:
            return f"Run {run} is not finished; pending References are placed into a finished analysis."
        return None
    return "A signed-in session writes only a run's request and its placement, never an analysis."


def handle(payload: Any, env: Mapping[str, str], *, s3: Any = None, bucket: str | None = None) -> dict:
    """The door's answer for one ``topics_write_slot``: ``{"url", "contentType", "key"}`` for the key, or the refusal. ``s3`` and ``bucket`` stand in for the function's own (tests)."""
    from .tenancy import is_shared_stack

    key = payload.get("key") if isinstance(payload, dict) else None
    if not isinstance(key, str) or not key.startswith(topic_runs.PREFIX):
        return error_envelope(OPERATION, "invalid_input", "Give the key of one object under topics/.", details={"path": "key"})
    if is_shared_stack():
        return error_envelope(OPERATION, "service_unavailable", "Topic analyses are stored for a dedicated site, not yet for a shared stack's tenants.")
    if s3 is None:
        import boto3

        s3 = boto3.client("s3")
    if bucket is None:
        from .guidelines.s3_files import bucket_from

        bucket = bucket_from(env)
    why = refusal(key, topic_runs.Store(s3, bucket), payload.get("runId"))
    if why:
        return error_envelope(OPERATION, "not_authorized", why, details={"path": "key"})
    url = s3.generate_presigned_url("put_object", Params={"Bucket": bucket, "Key": key, "ContentType": CONTENT_TYPE}, ExpiresIn=URL_LIFETIME_SECONDS)
    return {"ok": True, "result": {"key": key, "url": url, "contentType": CONTENT_TYPE}}


class DoorStore(topic_runs.Store):
    """The signed-in command line's store: reads with the session's own S3 credentials, writes through the ``topicsWrite`` door."""

    def __init__(self, s3: Any, bucket: str, client: Any, *, upload=None) -> None:
        super().__init__(s3, bucket)
        self.client = client
        self.upload = upload or _upload

    def put(self, key: str, value: Mapping[str, Any]) -> None:
        from uuid import uuid4

        answer = self.client.graphql(TOPICS_WRITE, {"op": OPERATION, "input": json.dumps({"key": key, "runId": _run_of(key) or (value.get("runId") if isinstance(value, Mapping) else None)}), "requestId": str(uuid4()), "actorKind": "person"})["topicsWrite"]
        envelope = json.loads(answer) if isinstance(answer, str) else answer
        if not envelope.get("ok"):
            from .command_runner import Unavailable

            error = envelope.get("error") or {}
            raise Unavailable(str(error.get("message") or "The site did not accept the write."))
        slot = envelope["result"]
        self.upload(slot["url"], json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8"), slot["contentType"])


def _run_of(key: str) -> str | None:
    found = re.search(r"(topics-[0-9a-f]{16})", key)
    return found.group(1) if found else None


def _upload(url: str, body: bytes, content_type: str) -> None:
    request = urllib.request.Request(url, data=body, method="PUT", headers={"Content-Type": content_type})
    with urllib.request.urlopen(request, timeout=60):   # noqa: S310 - the address is the one the site's function just signed
        return
