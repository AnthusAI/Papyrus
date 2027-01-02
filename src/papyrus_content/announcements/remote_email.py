"""The email channel for a process that holds none of the site's Caducus wiring: the shared procedure runner, where an approved issue's time comes (PPY-de0b7a).

It is ``email_channel.CaducusEmail`` with its three reaches replaced by calls to the site's own broadcast function (``notifications.handler.broadcast``), which an X post already goes
through (``remote_broadcaster``): the hand-over of an attempt's event, the answer about it, and the counts of its readers. The runner makes the event (it can read the lists' settings and
the issue's words); the site checks it against its own record of the Delivery before anything reaches Caducus (``notifications.email_handover``). No reader's row leaves the site.

``site_email`` asks the site first whether it sends email this way. A site with no notifications plugin (Shipped and Distinctive Mark send with the ``newsletter`` plugin) has no such
function, and one not deployed yet does not know the question: both have no email channel here, and no attempt is opened.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence

from .attempts import Answer
from .email_channel import CaducusEmail
from .remote_broadcaster import RemoteBroadcaster

READY, SUBMIT, DELIVERY, TOTALS = "email_ready", "email_submit", "email_delivery", "email_totals"
OPERATIONS = (READY, SUBMIT, DELIVERY, TOTALS)


class RemoteEmail(CaducusEmail):
    def __init__(self, call: Callable[..., Mapping[str, Any]], site_id: str, facts_of: Callable[[Mapping[str, Any], str], Mapping[str, Any]],
                 lists: Mapping[str, Mapping[str, Any]], site_lists: Sequence[str]):
        super().__init__(None, None, site_id, facts_of, lists=lists)
        self._call, self.site_lists = call, frozenset(site_lists)

    def takes(self, row: Mapping[str, Any]) -> bool:
        """Whether the Delivery is this channel's: it is for lists the site's notifications plugin mails. Any other stays as it is."""
        return bool(row.get("audience")) and set(row["audience"]) <= self.site_lists

    def hand_over(self, row: Mapping[str, Any], event: Mapping[str, Any]) -> None:
        self._call(SUBMIT, deliveryId=row["id"], revision=int(row.get("revision") or 1), event=dict(event))

    def records(self, event_id: str) -> Sequence[Mapping[str, Any]]:
        raise NotImplementedError("The readers' rows stay at the site; ask for the totals.")

    def delivery(self, event_id: str) -> Answer | None:
        found = self._call(DELIVERY, eventId=event_id).get("answer")
        return Answer(str(found["status"]), code=found.get("code"), cost=found.get("cost")) if found else None

    def totals(self, event_ids: Sequence[str]) -> tuple[dict[str, int], str | None]:
        answer = self._call(TOTALS, eventIds=list(event_ids))
        return {str(key): int(value) for key, value in answer["counts"].items()}, answer.get("cost")


def site_email(function_name: str | None, lists: Callable[[], Mapping[str, Mapping[str, Any]]], other_facts: Callable[[Mapping[str, Any], str], Mapping[str, Any]],
               invoke: Callable[[str, dict], dict] | None = None) -> RemoteEmail | None:
    """The site's email channel through its broadcast function, or None where the site does not send email this way."""
    from botocore.exceptions import ClientError

    from papyrus_content.list_cadence.roundup_email import message_facts

    if not function_name:
        return None
    remote = RemoteBroadcaster(function_name, invoke)
    try:
        ready = remote.answer(READY)
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "ResourceNotFoundException":
            return None   # no notifications plugin on this site
        raise
    if not ready.get("ok"):
        if ready.get("message") in (f"Unknown broadcast operation {READY!r}.", NOT_WIRED_FOR_X):
            return None   # the site is on a release from before its function sent email
        from .caducus_errors import refusal

        raise refusal(ready)
    return RemoteEmail(remote.call, ready["siteId"], message_facts(lists, ready["fromName"], ready["siteUrl"], other_facts), lists(), ready["lists"])


#: What a broadcast function from before this release answers to anything on a site with no X.
NOT_WIRED_FOR_X = "This site is not wired for X (X_QUEUE_URL is not set), so nothing can be posted."
