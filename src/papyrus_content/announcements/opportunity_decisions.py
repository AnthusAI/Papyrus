"""Private editor decisions, keyed by a verified site's logical X conversation.

Callers must separately authorize the person and resolve an accepted Reference.
Never pass raw X post text, lookup data, or account information to this store.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Literal

from .opportunity_runs import RUN_ID_PATTERN


@dataclass(frozen=True, slots=True)
class ReviewDecision:
    conversation_id: str
    target_post_id: str
    reference_id: str
    run_id: str
    action: str
    draft: str
    reason: str

    def __post_init__(self):
        ids = (self.conversation_id, self.target_post_id)
        if not all(isinstance(v, str) and re.fullmatch(r"[0-9]{1,20}", v) for v in ids):
            raise ValueError("The target and conversation must be exact X post IDs.")
        if not isinstance(self.run_id, str) or not re.fullmatch(RUN_ID_PATTERN, self.run_id):
            raise ValueError("A valid search run ID is required.")
        if not isinstance(self.reference_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:#-]{1,256}", self.reference_id):
            raise ValueError("A valid Reference ID is required.")
        if (self.action not in ("saved", "dismissed") or not isinstance(self.draft, str)
                or not isinstance(self.reason, str) or len(self.draft) > 1000 or len(self.reason) > 500):
            raise ValueError("The decision or editor notes are invalid.")
        if self.action == "saved" and not self.draft.strip():
            raise ValueError("A saved opportunity needs a draft contribution.")
        if self.action == "dismissed" and self.draft:
            raise ValueError("A dismissal does not retain a draft contribution.")


@dataclass(frozen=True, slots=True)
class RecordedDecision:
    outcome: Literal["recorded", "confirmed_retry", "conflict"]
    decision: dict


class DecisionStore:
    def __init__(self, table: Any, tenant_id: str,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        if not tenant_id:
            raise ValueError("An opportunity decision needs a verified tenant.")
        self.table, self.tenant_id, self.clock = table, tenant_id, clock

    def _key(self, conversation_id: str) -> dict:
        if not isinstance(conversation_id, str) or not re.fullmatch(r"[0-9]{1,20}", conversation_id):
            raise ValueError("A valid conversation ID is required.")
        return {"pk": f"OPPORTUNITY_DECISION#{self.tenant_id}", "sk": f"X#{conversation_id}"}

    def record(self, decision: ReviewDecision, actor_subject: str) -> RecordedDecision:
        """Keep the first decision and distinguish a confirmed retry from a conflict."""
        if not isinstance(actor_subject, str) or not actor_subject.strip() or len(actor_subject) > 256:
            raise ValueError("An identified editor is required.")
        key = self._key(decision.conversation_id)
        details = asdict(decision)
        row = {**details, "decidedAt": self.clock().astimezone(timezone.utc).isoformat()}
        try:
            self.table.put_item(
                Item={**key, **row, "actorSubject": actor_subject},
                ConditionExpression="attribute_not_exists(pk)",
            )
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            stored = self._read(key)
            if stored is None:
                # Do not return success without proving what was recorded.
                raise RuntimeError("The existing opportunity decision could not be confirmed.") from None
            same = stored["actorSubject"] == actor_subject and all(stored[k] == v for k, v in details.items())
            return RecordedDecision("confirmed_retry" if same else "conflict", self._visible(stored))
        return RecordedDecision("recorded", row)

    def _read(self, key: dict) -> dict | None:
        return self.table.get_item(Key=key, ConsistentRead=True).get("Item")

    @staticmethod
    def _visible(row: dict) -> dict:
        return {field: row[field] for field in (*ReviewDecision.__dataclass_fields__, "decidedAt")}

    def get(self, conversation_id: str) -> dict | None:
        """Reopen a decision from storage, with no call to X."""
        row = self._read(self._key(conversation_id))
        return self._visible(row) if row is not None else None

    def list_page(self, cursor: str | None = None) -> dict:
        partition = f"OPPORTUNITY_DECISION#{self.tenant_id}"
        options = {"KeyConditionExpression": "pk = :pk", "ExpressionAttributeValues": {":pk": partition},
                   "Limit": 25, "ScanIndexForward": False, "ConsistentRead": True}
        if cursor is not None:
            options["ExclusiveStartKey"] = self._key(cursor)
        page = self.table.query(**options)
        tail = page.get("LastEvaluatedKey")
        return {"decisions": [self._visible(row) for row in page["Items"]],
                "nextCursor": tail["sk"].removeprefix("X#") if tail else None}
