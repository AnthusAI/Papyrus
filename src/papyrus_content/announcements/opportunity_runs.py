"""Tenant-scoped X search receipts, separate from the budget counter and raw results."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4

from .x_account import AnnouncementError


RUN_RETENTION = timedelta(days=30)


class RunStore:
    def __init__(self, table: Any, tenant_id: str,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        if not tenant_id:
            raise ValueError("An opportunities run needs a tenant.")
        self.table, self.tenant_id, self.clock = table, tenant_id, clock

    def key(self, run_id: str) -> dict:
        return {"pk": f"OPPORTUNITY_RUN#{self.tenant_id}", "sk": f"RUN#{run_id}"}

    def stamp(self) -> str:
        return self.clock().astimezone(timezone.utc).isoformat()

    def start(self, query: str, limit: int, subject: str) -> str:
        now = self.clock().astimezone(timezone.utc)
        run_id = f"{now.strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4()}"
        self.table.put_item(Item={**self.key(run_id), "runId": run_id, "startedAt": now.isoformat(),
                                  "ttl": int((now + RUN_RETENTION).timestamp()),
                                  "status": "running", "query": query, "maxResults": limit,
                                  "actorSubject": subject},
                            ConditionExpression="attribute_not_exists(pk)")
        return run_id

    def reserve(self, run_id: str, amount: str) -> None:
        self.table.update_item(Key=self.key(run_id), UpdateExpression="SET reservedUsd = :usd",
                               ConditionExpression="#status = :running",
                               ExpressionAttributeNames={"#status": "status"},
                               ExpressionAttributeValues={":running": "running", ":usd": amount})

    def finish(self, run_id: str, status: str, summary: dict) -> None:
        self.table.update_item(Key=self.key(run_id),
                               UpdateExpression="SET #status = :status, completedAt = :stamp, resultSummary = :summary",
                               ConditionExpression="#status = :running",
                               ExpressionAttributeNames={"#status": "status"},
                               ExpressionAttributeValues={":running": "running", ":status": status,
                                                          ":stamp": self.stamp(), ":summary": summary})


def _unavailable() -> AnnouncementError:
    return AnnouncementError("search_run_store_unavailable", "The search history is unavailable. Nothing was searched.")


def record_search(store: RunStore, query: str, limit: int, subject: str, search: Callable) -> dict:
    try:
        run_id = store.start(query, limit, subject)
    except Exception as error:
        raise _unavailable() from error
    reserved = False

    def reservation(amount: str) -> None:
        nonlocal reserved
        reserved = True
        store.reserve(run_id, amount)

    def failed(code: str) -> None:
        store.finish(run_id, "failed" if reserved else "refused", {"errorCode": code})

    try:
        result = search(reservation)
    except AnnouncementError as error:
        try:
            failed(error.code)
        except Exception:
            return {"ok": False, "runId": run_id, "error": "search_run_update_failed",
                    "message": "The search ended, but its outcome could not be saved. Check the budget before retrying."}
        return {"ok": False, "runId": run_id, "error": error.code, "message": error.message}
    except Exception:
        try:
            store.finish(run_id, "failed", {"errorCode": "search_interrupted"})
        except Exception:
            pass
        return {"ok": False, "runId": run_id, "error": "search_interrupted",
                "message": "The search could not finish. Check the budget before retrying."}

    try:
        receipt = result["receipt"]
        summary = {key: receipt[key] for key in ("postsReturnedByX", "usersReturnedByX", "publicPosts",
                                                 "reservedUsd", "estimatedUsd")}
        store.finish(run_id, "completed" if receipt["publicPosts"] else "empty", summary)
    except Exception:
        return {"ok": False, "runId": run_id, "error": "search_run_update_failed",
                "message": "The search ran, but its outcome could not be saved. Check the budget before retrying."}
    return {"ok": True, "runId": run_id, **result}
