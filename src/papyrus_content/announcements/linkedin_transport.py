"""Caducus's ``linkedin`` channel as the attempt log sees it: the same contract as ``x_channel.XChannel`` for a Delivery on the channel ``linkedin``, without threads or a budget.

``submit`` hands one attempt's event to Caducus (the same event id for the same attempt, which Caducus dedupes) with the post's words, the Story's link, its title and description and the
verified cover. ``delivery`` reads Caducus's record as the attempt log's ``Answer``. A post that LinkedIn may or may not have made is never made again: Caducus answers it as failed with the
words "outcome unknown", and the owner looks at the page first.
"""
from __future__ import annotations

from typing import Any, Mapping

from .attempts import ANSWER_FAILED, ANSWER_REFUSED, ANSWER_SENT, QUEUED, Answer
from .channel import FAILED, REFUSED, SENT, WITHDRAWN, Broadcaster
from .records import PAUSED_CODE, RecordError
from .x_channel import Removal, _removal, link_of

CHANNEL = "linkedin"


def post_url(post_urn: str) -> str:
    return f"https://www.linkedin.com/feed/update/{post_urn}/"


class LinkedInTransport:
    def __init__(self, broadcaster: Broadcaster):
        self.broadcaster = broadcaster

    def submit(self, row: Mapping[str, Any], text: str, event_id: str) -> None:
        if row["channel"] != CHANNEL:
            raise RecordError(f"{row['id']} is a {row['channel']} Delivery; this is the linkedin channel.")
        image = row.get("shareImage")
        self.broadcaster.submit(account_id=row["accountId"], event_id=event_id, text=text, url=link_of(text), title=str(row.get("shareTitle") or ""),
                                description=str(row.get("shareDescription") or ""), image=image if isinstance(image, Mapping) else None, image_required=False)

    def supports_threads(self) -> bool:
        return False

    def delivery(self, event_id: str) -> Answer | None:
        view = self.broadcaster.delivery(event_id)
        if view is None:
            return None
        if view.status not in (SENT, FAILED, REFUSED, WITHDRAWN):
            return Answer(QUEUED)
        if view.status in (SENT, WITHDRAWN):
            return Answer(ANSWER_SENT, provider_id=view.post_id, url=post_url(view.post_id) if view.post_id else None, cost=view.cost)
        if view.status == FAILED:
            return Answer(ANSWER_FAILED, code=view.reason or "refused by LinkedIn", cost=view.cost)
        return Answer(ANSWER_REFUSED, code=PAUSED_CODE, cost=view.cost)

    def removal(self, event_id: str) -> Removal | None:
        view = self.broadcaster.delivery(event_id)
        return _removal(view) if view is not None and view.status == WITHDRAWN else None

    def delete(self, event_id: str, *, by: str) -> Removal:
        already = self.removal(event_id)
        if already is not None:
            return already
        view = self.broadcaster.delivery(event_id)
        if view is None or view.status != SENT:
            raise RecordError(f"The LinkedIn post of {event_id} is not up (Caducus records it as {view.status if view else 'unknown'}), so there is nothing to delete.")
        return _removal(self.broadcaster.withdraw(event_id, by=by))
