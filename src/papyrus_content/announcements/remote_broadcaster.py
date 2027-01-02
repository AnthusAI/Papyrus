"""A Broadcaster (``channel.Broadcaster``) for a process that holds none of the site's Caducus wiring: the shared procedure runner, where the announce agent decides and sends.

It hands each call to the site's own broadcast function (``papyrus-notifications-broadcast-<siteId>``, ``notifications.handler.broadcast``), which builds the Caducus runtime
from the site's tables, queues and X token as its other notification functions do. The runner holds no token and no table of the site's: it may only invoke that function.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from typing import Any, Callable, Mapping, Sequence

from .channel import DeliveryView
from .records import RecordError

FUNCTION_PREFIX = "papyrus-notifications-broadcast-"
FUNCTION_NAME = re.compile(r"papyrus-notifications-broadcast-[a-z0-9-]{1,40}")
ENVIRONMENT = "X_BROADCAST_FUNCTION"


def function_name_for(site_id: str) -> str:
    return f"{FUNCTION_PREFIX}{site_id}"


def view_payload(view: DeliveryView | None) -> dict[str, Any] | None:
    return asdict(view) if view is not None else None


def view_from(payload: Mapping[str, Any] | None) -> DeliveryView | None:
    return DeliveryView(**{key: payload.get(key) for key in DeliveryView.__dataclass_fields__ if key in payload}) if payload else None


class RemoteBroadcaster:
    def __init__(self, function_name: str, invoke: Callable[[str, dict], dict] | None = None, channel: str | None = None):
        if not FUNCTION_NAME.fullmatch(function_name):
            raise ValueError(f"{function_name!r} is not a site's broadcast function name.")
        self.function_name, self._invoke = function_name, invoke or lambda_invoker()
        self.channel = channel

    def answer(self, operation: str, **arguments: Any) -> dict:
        """The function's own answer, a refusal included."""
        return self._invoke(self.function_name, {"operation": operation, **({"channel": self.channel} if self.channel else {}), **arguments})

    def call(self, operation: str, **arguments: Any) -> dict:
        """The function's answer, or its refusal raised as the error the in-process call would raise."""
        answer = self.answer(operation, **arguments)
        if not answer.get("ok"):
            from .caducus_errors import refusal

            raise refusal(answer)
        return answer

    def submit(self, *, account_id: str, event_id: str, text: str, url: str,
               image: Mapping[str, Any] | None = None, image_required: bool = False, title: str = "", description: str = "") -> None:
        self.call("submit", accountId=account_id, eventId=event_id, text=text, url=url,
                   image=dict(image) if image is not None else None, shareImageRequired=image_required, **({"title": title, "description": description} if self.channel else {}))

    def supports_threads(self) -> bool:
        answer = self._invoke(self.function_name, {"operation": "supports_threads"})
        if answer.get("ok"):
            return answer.get("supported") is True
        # A site can still be on the previous broadcast contract during rollout.
        if answer.get("message") == "Unknown broadcast operation 'supports_threads'.":
            return False
        from .caducus_errors import refusal

        raise refusal(answer)

    def submit_thread(self, *, account_id: str, event_id: str, posts: Sequence[Mapping[str, Any]], url: str,
                      after: Sequence[str] = ()) -> None:
        self.call("submit_thread", accountId=account_id, eventId=event_id,
                   posts=[dict(post) for post in posts], url=url, after=list(after))

    def delivery(self, event_id: str) -> DeliveryView | None:
        return view_from(self.call("delivery", eventId=event_id).get("delivery"))

    def recent_count(self, *, account_id: str, query: str) -> int:
        return int(self.call("count", accountId=account_id, query=query)["count"])

    def withdraw(self, event_id: str, *, by: str) -> DeliveryView:
        view = view_from(self.call("withdraw", eventId=event_id, by=by).get("delivery"))
        if view is None:
            raise RecordError(f"The broadcast function returned no delivery for {event_id}.")
        return view


def lambda_invoker() -> Callable[[str, dict], dict]:
    import boto3

    client = boto3.client("lambda")

    def invoke(function_name: str, payload: dict) -> dict:
        response = client.invoke(FunctionName=function_name, InvocationType="RequestResponse", Payload=json.dumps(payload).encode("utf-8"))
        body = response["Payload"].read()
        if response.get("FunctionError"):
            raise RuntimeError(f"The site's broadcast function {function_name} failed: {body[:500].decode('utf-8', 'replace')}")
        return json.loads(body)

    return invoke


def site_broadcaster(environ: Mapping[str, str]) -> Any:
    """The site's Broadcaster for a process that is not the notifications function: its own Caducus wiring where the environment has the site's queues (``EMAIL_QUEUE_URL``), else the site's
    broadcast function named by the shared runner. None where neither is there (X is not wired)."""
    if environ.get("EMAIL_QUEUE_URL"):
        from papyrus_content.notifications.runtime import build_runtime

        return build_runtime(environ).broadcaster
    name = (environ.get(ENVIRONMENT) or "").strip()
    return RemoteBroadcaster(name) if name else None


def site_linkedin_broadcaster(environ: Mapping[str, str]) -> Any:
    """The site's LinkedIn Broadcaster: its own Caducus wiring where the environment has the site's LinkedIn queue, else the site's broadcast function asked for the ``linkedin`` channel.
    None where neither is there."""
    if environ.get("EMAIL_QUEUE_URL") and environ.get("LINKEDIN_QUEUE_URL"):
        from papyrus_content.notifications.runtime import build_runtime

        return build_runtime(environ).linkedin_broadcaster
    name = (environ.get(ENVIRONMENT) or "").strip()
    return RemoteBroadcaster(name, channel="linkedin") if name else None


def site_activity(environ: Mapping[str, str], connection: Callable[[], Mapping[str, Any]]) -> Callable[[str], int] | None:
    """``hashtag -> its posts on X in the last seven days`` through the site's Caducus ``x`` channel (the same pause, budget and token as a post), or None where X is not wired. The Broadcaster and
    the connected account are looked up when the first hashtag is counted, so a site that never drafts reads neither. It raises when it cannot count (``hashtags.Activity`` turns that into no hashtag)."""
    if not (environ.get("EMAIL_QUEUE_URL") or (environ.get(ENVIRONMENT) or "").strip()):
        return None

    def count(query: str) -> int:
        account_id = connection().get("accountId")
        broadcaster = site_broadcaster(environ)
        if not account_id or broadcaster is None:
            raise RecordError("No X account is connected to this site, so hashtag activity cannot be counted.")
        return broadcaster.recent_count(account_id=str(account_id), query=query)

    return count
