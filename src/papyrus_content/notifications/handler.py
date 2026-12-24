"""Lambda entry points of the ``notifications`` plugin. Each builds its dependencies once per container.

* ``router``     direct (asynchronous) invocations: Caducus events handed over by an email Delivery's attempt (``announcements/email_channel.py``), reader actions from the CMS routes (Caducus's public audience)
* ``email``      the site's email queue: one queued delivery, or one fan-out page of a public kind, per message; also a direct call for one test copy of an issue (``trial_send.py``)
* ``x``         the site's x queue: one queued announcement post per message (``x_sender.py``); only where the site is wired for X
* ``broadcast``  direct (synchronous) invocations by the shared procedure runner: submit, read or withdraw one X announcement through this site's Caducus wiring
                 (``announcements/remote_broadcaster.py``; only where the site is wired for X), or hand over and read one email Delivery's attempt (``email_handover.py``)
* ``flush``      every minute: groups whose window ended, and each email Delivery whose Caducus record changed is settled (``email_handover.settle_marked``)
* ``ses_events`` EventBridge, SES events of the site's configuration set for mail this site sent
* ``pause``      EventBridge, the bounce and complaint alarms: turns sending off (only on a site without the newsletter)
"""

from __future__ import annotations

import json
import os
from typing import Any, Mapping

from . import public
from .pause import handle_alarm
from .runtime import Runtime
from .sending import apply_ses_event
from .settings import Settings
from papyrus_content.bundled_settings import load_bundled_environment

load_bundled_environment()  # the site's settings travel in the bundle, not the 4 KB Lambda environment (bundled_settings.py)


def _ignored(reason: str) -> dict[str, Any]:
    return {"status": "ignored", "reason": reason}


def route(rt: Runtime, event: Mapping[str, Any]) -> dict[str, Any]:
    if event.get("action") in public.READER_ACTIONS:
        return public.handle(rt.audience, rt.keys, rt.legacy.translate(event) if rt.legacy else event)
    return _ignored("unknown_event")


def router(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
    from .runtime import runtime

    return route(runtime(), event)


def email_with(rt: Runtime, event: Mapping[str, Any]) -> dict[str, Any]:
    from caducus.notify.handlers.email_sender import handle_batch

    def fan_out(body: Mapping[str, Any]) -> int:
        covered = rt.router.fan_out_page(body)
        rt.pages.handled(body)
        return covered

    answer = handle_batch(rt.store, rt.email, event, fan_out=fan_out)
    # Before the batch is answered: a failure here returns the messages, and handling one again mails nobody twice.
    for event_id in sorted({str(body.get("fanout") or body.get("eventId") or "") for body in (json.loads(record["body"]) for record in event["Records"])}):
        rt.marks.change(event_id)
    return answer


def email(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
    if event.get("action") == "test_send":   # a direct call from the newsroom's AppSync operation (``ops_proxy.py``), not a queue batch: one test copy of an issue (``trial_send.py``)
        from .trial_send import email_trial_send

        return email_trial_send(event)
    from .runtime import runtime

    return email_with(runtime(), event)


def x_with(rt: Runtime, event: Mapping[str, Any]) -> dict[str, Any]:
    from .x_sender import handle_batch

    if rt.x is None:
        raise RuntimeError("This function is not wired for X (X_QUEUE_URL is not set), so it cannot post.")
    return handle_batch(rt.store, rt.x, event, posted=delivery_settler(rt))


def delivery_settler(rt: Runtime, deliveries: Any = None) -> Any:
    """Closes the site's Delivery for a posted event from Caducus's record, read through this site's broadcaster. The Deliveries are the site's own records, read and
    written with this function's role (``PAPYRUS_GRAPHQL_ENDPOINT``, the operator lane). A function without the site's API settles nothing."""
    import os

    from papyrus_content.announcements.settle_after_post import settle_after_post
    from papyrus_content.announcements.x_channel import XChannel

    if rt.broadcaster is None or (deliveries is None and not os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT")):
        return None
    made: dict[str, Any] = {}

    def site_deliveries() -> Any:
        if deliveries is not None:
            return deliveries
        if "deliveries" not in made:
            from papyrus_content.announcements.deliveries import Deliveries
            from papyrus_content.graphql_authoring import create_authoring_client

            made["deliveries"] = Deliveries(create_authoring_client()[0])
        return made["deliveries"]

    return lambda event_id: settle_after_post(site_deliveries(), XChannel(rt.broadcaster), event_id)


def linkedin_with(rt: Runtime, event: Mapping[str, Any]) -> dict[str, Any]:
    from papyrus_content.announcements.linkedin_transport import CHANNEL as LINKEDIN
    from papyrus_content.announcements.linkedin_transport import LinkedInTransport
    from papyrus_content.announcements.settle_after_post import settle_after_post

    from .x_sender import handle_batch

    if rt.linkedin is None:
        raise RuntimeError("This function is not wired for LinkedIn (LINKEDIN_QUEUE_URL is not set), so it cannot post.")
    posted = None
    if rt.linkedin_broadcaster is not None and os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT"):
        transport = LinkedInTransport(rt.linkedin_broadcaster)
        posted = lambda event_id: settle_after_post(site_deliveries(), transport, event_id, channel=LINKEDIN)   # noqa: E731
    return handle_batch(rt.store, rt.linkedin, event, posted=posted)


def linkedin(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
    from .runtime import runtime

    return linkedin_with(runtime(), event)


def x(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
    from .runtime import runtime

    return x_with(runtime(), event)


def site_deliveries() -> Any:
    """The site's own Delivery records, read and written with this function's role (the operator lane)."""
    from papyrus_content.announcements.deliveries import Deliveries
    from papyrus_content.graphql_authoring import create_authoring_client

    return Deliveries(create_authoring_client()[0])


def broadcast_with(rt: Runtime, event: Mapping[str, Any], deliveries: Any = site_deliveries) -> dict[str, Any]:
    """One Broadcaster call for the runner. A refusal is an answer (``ok`` false, with its kind), so the runner raises the same error the in-process Broadcaster would."""
    from papyrus_content.announcements.caducus_errors import error_code
    from papyrus_content.announcements.records import RecordError
    from papyrus_content.announcements.remote_broadcaster import view_payload
    from papyrus_content.announcements.remote_email import OPERATIONS as EMAIL_OPERATIONS

    if event.get("operation") in EMAIL_OPERATIONS:
        from .email_handover import operate

        try:
            return operate(rt, deliveries, event)
        except KeyError as missing:
            return {"ok": False, "error": "record", "message": f"The request is missing {missing.args[0]}."}
        except RecordError as error:
            return {"ok": False, "error": error_code(error), "message": str(error)}
    if event.get("channel") == "linkedin":
        return linkedin_broadcast(rt, event)
    if rt.broadcaster is None:
        return {"ok": False, "error": "record", "message": "This site is not wired for X (X_QUEUE_URL is not set), so nothing can be posted."}
    operation = event.get("operation")
    try:
        if operation == "submit":
            image = event.get("image")
            rt.broadcaster.submit(account_id=str(event["accountId"]), event_id=str(event["eventId"]), text=str(event["text"]), url=str(event["url"]),
                                  image=image if isinstance(image, Mapping) else None, image_required=event.get("shareImageRequired") is True)
            return {"ok": True}
        if operation == "supports_threads":
            return {"ok": True, "supported": rt.broadcaster.supports_threads()}
        if operation == "submit_thread":
            posts, after = event["posts"], event.get("after", [])
            if not isinstance(posts, list) or not all(isinstance(post, Mapping) for post in posts):
                raise RecordError("The thread posts must be a list of objects.")
            if not isinstance(after, list) or not all(isinstance(post_id, str) for post_id in after):
                raise RecordError("The thread continuation must be a list of post IDs.")
            rt.broadcaster.submit_thread(account_id=str(event["accountId"]), event_id=str(event["eventId"]),
                                         posts=posts, url=str(event["url"]), after=after)
            return {"ok": True}
        if operation == "delivery":
            return {"ok": True, "delivery": view_payload(rt.broadcaster.delivery(str(event["eventId"])))}
        if operation == "count":
            return {"ok": True, "count": rt.broadcaster.recent_count(account_id=str(event["accountId"]), query=str(event["query"]))}
        if operation == "withdraw":
            return {"ok": True, "delivery": view_payload(rt.broadcaster.withdraw(str(event["eventId"]), by=str(event.get("by") or "the procedure runner")))}
    except KeyError as missing:
        return {"ok": False, "error": "record", "message": f"The request is missing {missing.args[0]}."}
    except RecordError as error:
        return {"ok": False, "error": error_code(error), "message": str(error)}
    return {"ok": False, "error": "record", "message": f"Unknown broadcast operation {operation!r}."}


def linkedin_broadcast(rt: Runtime, event: Mapping[str, Any]) -> dict[str, Any]:
    """One call for the LinkedIn Broadcaster: submit, read or withdraw one post through this site's Caducus ``linkedin`` channel."""
    from papyrus_content.announcements.caducus_errors import error_code
    from papyrus_content.announcements.records import RecordError
    from papyrus_content.announcements.remote_broadcaster import view_payload

    broadcaster = rt.linkedin_broadcaster
    if broadcaster is None:
        return {"ok": False, "error": "record", "message": "This site has no LinkedIn sender installed (LINKEDIN_QUEUE_URL is not set), so nothing can be posted."}
    operation = event.get("operation")
    try:
        if operation == "submit":
            image = event.get("image")
            broadcaster.submit(account_id=str(event["accountId"]), event_id=str(event["eventId"]), text=str(event["text"]), url=str(event["url"]), title=str(event.get("title") or ""),
                               description=str(event.get("description") or ""), image=image if isinstance(image, Mapping) else None)
            return {"ok": True}
        if operation == "supports_threads":
            return {"ok": True, "supported": False}
        if operation == "delivery":
            return {"ok": True, "delivery": view_payload(broadcaster.delivery(str(event["eventId"])))}
        if operation == "withdraw":
            return {"ok": True, "delivery": view_payload(broadcaster.withdraw(str(event["eventId"]), by=str(event.get("by") or "the procedure runner")))}
    except KeyError as missing:
        return {"ok": False, "error": "record", "message": f"The request is missing {missing.args[0]}."}
    except RecordError as error:
        return {"ok": False, "error": error_code(error), "message": str(error)}
    return {"ok": False, "error": "record", "message": f"Unknown LinkedIn broadcast operation {operation!r}."}


def broadcast(event: Mapping[str, Any], context: Any = None) -> dict[str, Any]:
    from .runtime import runtime

    return broadcast_with(runtime(), event)


def flush_with(rt: Runtime, deliveries: Any = site_deliveries, *, now: str | None = None) -> dict[str, int]:
    from .email_handover import settle_marked

    sent = rt.router.tick()   # first, so a settling that fails holds back no group
    return {"sent": sent, "settled": settle_marked(rt, deliveries, now=now)}


def flush(event: Any = None, context: Any = None) -> dict[str, int]:
    from .runtime import runtime

    return flush_with(runtime())


def ses_events_with(rt: Runtime, event: Mapping[str, Any]) -> str:
    return apply_ses_event(rt.store, rt.log, rt.settings, event, rt.audience, rt.marks)


def ses_events(event: Mapping[str, Any], context: Any = None) -> Mapping[str, Any]:
    from .runtime import runtime

    return {"result": ses_events_with(runtime(), event)}


def pause(event: Mapping[str, Any], context: Any = None) -> Mapping[str, Any]:
    import boto3

    return {"result": handle_alarm(Settings.from_environment(), boto3.client("sesv2"), event)}
