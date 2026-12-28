"""Taking a sent X post back from a lane that holds no X channel: the request is recorded on the Delivery and handed to the site's runner, which does the deletion.

The hosted tools function and the signed-in lane have no right to the site's X broadcast function, and the shared procedure runner has. A person's (or their agent's) withdraw of a post that
went is therefore a request: it is checked and recorded where it is made, one wake goes to the site's own wake queue (the grant the image rounds already use), and the runner performs the one
fixed step, ``Withdrawals.withdraw``, with the requester recorded as who withdrew. No model decides anything and nothing is worded by it.

* The Delivery's history says what happened: ``withdrawal requested by <who>``, then either the ordinary ``withdrawn by <who>: the post was deleted`` or ``withdrawal asked by <who> failed: <why>``
  with one flag raised for a person. A request that is still waiting is never sent twice; one that failed may be asked for again.
* The wake key names the Delivery and the revision it was asked at, so one request is one wake however often the queue delivers it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Callable, Mapping

from .. import agent_wakes, wake_keys
from .deliveries import Deliveries
from .records import DELIVERY_WITHDRAWN, SENT, json_list

PROCEDURE_KEY = "withdraw-post"
REQUEST = "withdrawPost"
REQUESTED_NOTE, FAILED_NOTE = "withdrawal requested by ", "withdrawal asked by "
PENDING, FAILED, NOT_ASKED = "requested", "failed", "not_asked"
REQUIRED_ENVIRONMENT = (("PAPYRUS_AGENT_PUBLICATION_ID", "publicationId"), ("PAPYRUS_GRAPHQL_ENDPOINT", "appsyncEndpoint"))
FLAG_RAISER = "announce"
FLAG_SUBJECT = "delivery"


def wiring_problem(environ: Mapping[str, str]) -> str | None:
    missing = [name for name, _ in REQUIRED_ENVIRONMENT if not (environ.get(name) or "").strip()]
    return f"this lane cannot hand a withdrawal to the site's runner: {', '.join(missing)} is not set" if missing else None


def status_of(row: Mapping[str, Any]) -> str:
    """Where the last request for this Delivery stands, from its history alone: asked and not answered, asked and failed, or never asked."""
    status = NOT_ASKED
    for line in json_list(row.get("history")):
        note = str(line.get("note") or "")
        if note.startswith(REQUESTED_NOTE):
            status = PENDING
        elif note.startswith(FAILED_NOTE) and " failed: " in note:
            status = FAILED
        elif note.startswith("withdrawn by "):
            status = NOT_ASKED
    return status


def reason_of_last_failure(row: Mapping[str, Any]) -> str:
    for line in reversed(json_list(row.get("history"))):
        note = str(line.get("note") or "")
        if note.startswith(FAILED_NOTE) and " failed: " in note:
            return note.split(" failed: ", 1)[1]
    return ""


def wake_request(row: Mapping[str, Any], by: str, environ: Mapping[str, str]) -> dict[str, Any]:
    problem = wiring_problem(environ)
    if problem:
        raise ValueError(problem)
    request_id = hashlib.sha256(f"{row['id']}|{row.get('revision')}".encode("utf-8")).hexdigest()[:40]
    request: dict[str, Any] = {"wakeKey": wake_keys.manual_key(wake_keys.owner(None, PROCEDURE_KEY), request_id), "actorLabel": "Papyrus withdrawals",
                               REQUEST: {"deliveryId": row["id"], "by": by},
                               "trigger": {"kind": PROCEDURE_KEY, "title": f"Delete the post of {row['id']}"[:200], "summary": f"Delete the sent X post of {row['id']}, which {by} asked to withdraw"[:500]}}
    for name, field in REQUIRED_ENVIRONMENT:
        request[field] = environ[name].strip()
    for name, field in (("PAPYRUS_TENANT_ID", "tenantId"), ("PAPYRUS_SITE_BUCKET", "siteBucket")):
        if (environ.get(name) or "").strip():
            request[field] = environ[name].strip()
    return request


def request_withdrawal(deliveries: Deliveries, row: Mapping[str, Any], *, by: str, environ: Mapping[str, str], send: Callable[[dict], None] | None = None) -> dict[str, Any]:
    """Record the request on the Delivery, then hand it to the runner. A request already waiting changes nothing. A hand-over that fails is recorded as failed, so the caller reads it and may ask again."""
    if status_of(row) == PENDING:
        return dict(row)
    recorded = deliveries._change(row, {}, by=by, note=f"{REQUESTED_NOTE}{by}: the post is deleted by the site's runner, which holds the X channel")
    try:
        (send or agent_wakes.wake_sender())(wake_request(recorded, by, environ))
    except Exception as error:
        return deliveries._change(recorded, {}, by=by, note=f"{FAILED_NOTE}{by} failed: the request could not be handed to the site's runner ({type(error).__name__}), so nothing was deleted")
    return recorded


def validate(request: Mapping[str, Any]) -> dict[str, str]:
    from ..procedure_runner import APPSYNC_ENDPOINT

    given = request.get(REQUEST) or {}
    delivery, by = given.get("deliveryId"), given.get("by")
    if not isinstance(delivery, str) or not delivery or not isinstance(by, str) or not by:
        raise ValueError("a withdrawal wake names its Delivery and who asked")
    if not APPSYNC_ENDPOINT.match(str(request.get("appsyncEndpoint") or "")):
        raise ValueError("appsyncEndpoint must be an AppSync GraphQL URL")
    tenant = request.get("tenantId")
    if tenant is not None and not (isinstance(tenant, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", tenant)):
        raise ValueError("tenantId must be a valid publication tenant id")
    return {"deliveryId": delivery, "by": by, "appsyncEndpoint": request["appsyncEndpoint"], "tenantId": tenant or ""}


def perform(client: Any, delivery_id: str, by: str, broadcaster: Any, *, now: str | None = None) -> dict[str, Any]:
    """The one fixed step: delete the post through the X channel and withdraw the Delivery as ``by``. A refusal is written on the Delivery and flagged; the Delivery is never left reading withdrawn
    or waiting without saying so."""
    from .decisions import Announcements
    from .records import RecordError
    from .withdrawals import Withdrawals
    from .x_channel import XChannel

    deliveries = Deliveries(client)
    announcements = Announcements(client, deliveries)
    row = deliveries.get(delivery_id)
    if row is None:
        return {"deliveryId": delivery_id, "result": "not_found"}
    if row.get("state") == DELIVERY_WITHDRAWN:
        return {"deliveryId": delivery_id, "result": "already_withdrawn"}
    if row.get("state") != SENT or broadcaster is None:
        reason = "the site's X channel is not wired in the runner" if broadcaster is None else f"the Delivery is {row.get('state')}, not a sent post"
        return _failed(deliveries, row, by, reason, now)
    channel = XChannel(broadcaster)
    try:
        withdrawn = Withdrawals(deliveries, announcements, lambda _row: channel).withdraw(delivery_id, by=by, now=now)
    except RecordError as refused:
        return _failed(deliveries, row, by, str(refused), now)
    except Exception as error:
        return _failed(deliveries, row, by, f"X or Caducus did not take the deletion ({type(error).__name__}: {error})", now)
    return {"deliveryId": delivery_id, "result": "withdrawn", "state": withdrawn["state"], "cost": withdrawn.get("cost")}


def _failed(deliveries: Deliveries, row: Mapping[str, Any], by: str, reason: str, now: str | None) -> dict[str, Any]:
    from ..review_requests import raise_review
    from .attempts import flag_id

    current = deliveries.get(row["id"]) or row
    deliveries._change(current, {}, by=by, note=f"{FAILED_NOTE}{by} failed: {reason}", now=now)
    raise_review(deliveries.client, subject={"type": FLAG_SUBJECT, "id": row["id"]}, mode="flag", raised_by=FLAG_RAISER, request_id=flag_id(row["id"], "withdrawal failed: " + reason),
                 reason=f"The post was not deleted: {reason}.", ask=f"{row['channel']} {row['accountId']}: {by} asked to withdraw this post and it is still up. Look at the Delivery, then ask again or delete it where it was posted.")
    return {"deliveryId": row["id"], "result": "failed", "reason": reason}


def run_wake(request: dict, event: Any, context: Any) -> dict[str, Any]:
    """The runner's handling of one withdrawal wake. The result is written on the Delivery, so the wake itself never raises for a refusal."""
    from ..graphql_authoring import PapyrusGraphQLAuthoringClient
    from ..list_cadence.story_wake import remote_broadcaster
    from ..procedure_runner import child_environment
    from ..tenancy import TENANT_ID_ENVIRONMENT_VARIABLE

    checked = validate(request)
    os.environ.update(PAPYRUS_GRAPHQL_ENDPOINT=checked["appsyncEndpoint"], PAPYRUS_GRAPHQL_AUTH="iam")
    os.environ.pop(TENANT_ID_ENVIRONMENT_VARIABLE, None)
    if checked["tenantId"]:
        os.environ[TENANT_ID_ENVIRONMENT_VARIABLE] = checked["tenantId"]
    outcome = perform(PapyrusGraphQLAuthoringClient(), checked["deliveryId"], checked["by"], remote_broadcaster(child_environment(request, None)))
    print(json.dumps({REQUEST: outcome}, default=str))
    return {**outcome, "runStatus": "made"}
