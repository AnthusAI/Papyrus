"""Private editor decisions, keyed by a verified site's logical X conversation.

Callers must separately authorize the person and resolve an accepted Reference.
Never pass raw X post text, lookup data, or account information to this store.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable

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

    def record(self, decision: ReviewDecision, actor_subject: str) -> bool:
        """First decision wins. A later run or a concurrent save cannot erase a dismissal."""
        if not isinstance(actor_subject, str) or not actor_subject.strip() or len(actor_subject) > 256:
            raise ValueError("An identified editor is required.")
        try:
            self.table.put_item(
                Item={**self._key(decision.conversation_id), **asdict(decision), "actorSubject": actor_subject,
                      "decidedAt": self.clock().astimezone(timezone.utc).isoformat()},
                ConditionExpression="attribute_not_exists(pk)",
            )
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            return False
        return True

    def get(self, conversation_id: str) -> dict | None:
        """Reopen a decision from storage, with no call to X."""
        row = self.table.get_item(Key=self._key(conversation_id), ConsistentRead=True).get("Item")
        if row is None:
            return None
        return {field: row[field] for field in (*ReviewDecision.__dataclass_fields__, "decidedAt")}
