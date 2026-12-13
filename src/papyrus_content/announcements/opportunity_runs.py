"""Tenant-scoped X search receipts, separate from the budget counter and raw results."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4

from .x_account import AnnouncementError


RUN_RETENTION = timedelta(days=30)
# Allow grace beyond the 28-second search Lambda; see announcements/resource.ts.
RUN_TIMEOUT = timedelta(minutes=1)
RUN_ID_PATTERN = r"[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
RECEIPT_FIELDS = ("runId", "query", "maxResults", "status", "startedAt", "completedAt", "reservedUsd")
SUMMARY_FIELDS = ("publicPosts", "estimatedUsd", "errorCode", "providerRequestMade")


class RunStore:
    def __init__(self, table: Any, tenant_id: str,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        if not tenant_id:
            raise ValueError("An opportunities run needs a tenant.")
        self.table, self.tenant_id, self.clock = table, tenant_id, clock

    def key(self, run_id: str) -> dict:
        return {"pk": f"OPPORTUNITY_RUN#{self.tenant_id}", "sk": f"RUN#{run_id}"}

    def list_recent(self, cursor: str | None) -> dict:
        now = self.clock().astimezone(timezone.utc)
        pk = f"OPPORTUNITY_RUN#{self.tenant_id}"
        # Take advantage of the chronological sort key to exclude older pages even before TTL deletion.
        cutoff = (now - RUN_RETENTION).strftime("%Y%m%dT%H%M%S%fZ")
        options: dict[str, Any] = {
            "KeyConditionExpression": "pk = :pk AND sk >= :cutoff",
            "ExpressionAttributeValues": {":pk": pk, ":cutoff": f"RUN#{cutoff}"},
            "ScanIndexForward": False, "Limit": 10, "ConsistentRead": True,
        }
        if cursor:
            options["ExclusiveStartKey"] = self.key(cursor)
        page = self.table.query(**options)
        runs = []
        for row in page["Items"]:
            if row.get("ttl", 0) <= int(now.timestamp()):
                continue
            receipt = {name: row[name] for name in RECEIPT_FIELDS if name in row}
            receipt["maxResults"] = int(receipt["maxResults"])
            receipt["summary"] = {name: row.get("resultSummary", {})[name] for name in SUMMARY_FIELDS
                                  if name in row.get("resultSummary", {})}
            if "publicPosts" in receipt["summary"]:
                receipt["summary"]["publicPosts"] = int(receipt["summary"]["publicPosts"])
            if receipt["status"] == "running" and datetime.fromisoformat(receipt["startedAt"]) + RUN_TIMEOUT <= now:
                receipt["status"] = "interrupted"
            runs.append(receipt)
        last = page.get("LastEvaluatedKey")
        return {"runs": runs, "nextCursor": last["sk"].removeprefix("RUN#") if last else None}

    def stamp(self) -> str:
        return self.clock().astimezone(timezone.utc).isoformat()

    def start(self, query: str, limit: int, subject: str, request_id: str | None = None) -> str:
        now = self.clock().astimezone(timezone.utc)
        run_id = f"{now.strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4()}"
        if request_id is not None:
            self.admit(request_id, subject, run_id, now)
        self.table.put_item(Item={**self.key(run_id), "runId": run_id, "startedAt": now.isoformat(),
                                  "ttl": int((now + RUN_RETENTION).timestamp()),
                                  "status": "running", "query": query, "maxResults": limit,
                                  "actorSubject": subject},
                            ConditionExpression="attribute_not_exists(pk)")
        return run_id

    def admit(self, request_id: str, subject: str, run_id: str, now: datetime) -> None:
        """Admit a request id once: the first claim writes its marker, and a repeat is refused with the run it started, before any money is reserved or X is called. The marker
        is a row of the same table under ``REQUEST#``, which sorts before ``RUN#``, so the history list never reads it. It is kept as long as a run."""
        try:
            self.table.put_item(Item={"pk": f"OPPORTUNITY_RUN#{self.tenant_id}", "sk": f"REQUEST#{request_id}", "runId": run_id, "actorSubject": subject,
                                      "ttl": int((now + RUN_RETENTION).timestamp())},
                                ConditionExpression="attribute_not_exists(pk)")
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            first = (self.table.get_item(Key={"pk": f"OPPORTUNITY_RUN#{self.tenant_id}", "sk": f"REQUEST#{request_id}"}, ConsistentRead=True).get("Item") or {}).get("runId")
            raise AnnouncementError("search_replayed", "This request was already admitted"
                                    + (f" as run {first}" if isinstance(first, str) else "") + ". Nothing was reserved or searched again.") from None

    def reserve(self, run_id: str, amount: str) -> None:
        self.table.update_item(Key=self.key(run_id), UpdateExpression="SET reservedUsd = :usd",
                               ConditionExpression="#status = :running",
                               ExpressionAttributeNames={"#status": "status"},
                               ExpressionAttributeValues={":running": "running", ":usd": amount})

    def candidate_binding(self, run_id: str, subject: str) -> dict | None:
        if not re.fullmatch(RUN_ID_PATTERN, run_id):
            return None
        row = self.table.get_item(Key=self.key(run_id), ConsistentRead=True).get("Item") or {}
        if (row.get("status") != "completed" or row.get("actorSubject") != subject
                or row.get("ttl", 0) <= int(self.clock().timestamp())):
            return None
        return (row.get("resultSummary") or {}).get("candidateBinding")

    def finish(self, run_id: str, status: str, summary: dict, *, reserved_usd: str | None = None,
               candidate_binding: dict | None = None) -> None:
        if candidate_binding is not None:
            summary = {**summary, "candidateBinding": candidate_binding}
        update = "SET #status = :status, completedAt = :stamp, resultSummary = :summary"
        values = {":running": "running", ":status": status, ":stamp": self.stamp(), ":summary": summary}
        if reserved_usd is not None:
            update += ", reservedUsd = :usd"
            values[":usd"] = reserved_usd
        self.table.update_item(Key=self.key(run_id), UpdateExpression=update,
                               ConditionExpression="#status = :running",
                               ExpressionAttributeNames={"#status": "status"},
                               ExpressionAttributeValues=values)


def validated_cursor(payload: dict) -> str | None:
    cursor = payload.get("cursor")
    if set(payload) - {"cursor"} or (cursor is not None and
                                     (not isinstance(cursor, str) or not re.fullmatch(RUN_ID_PATTERN, cursor))):
        raise AnnouncementError("history_invalid_input", "Use a search history cursor from the preceding page.")
    return cursor


def _unavailable() -> AnnouncementError:
    return AnnouncementError("search_run_store_unavailable", "The search history is unavailable. Nothing was searched.")


def record_search(store: RunStore, query: str, limit: int, subject: str, search: Callable, *, select_candidate=None, request_id: str | None = None) -> dict:
    try:
        run_id = store.start(query, limit, subject, request_id) if request_id is not None else store.start(query, limit, subject)
    except AnnouncementError:
        raise
    except Exception as error:
        raise _unavailable() from error
    reserved = False
    reservation_write_failed: str | None = None

    def reservation(amount: str) -> None:
        nonlocal reserved, reservation_write_failed
        reserved = True
        try:
            store.reserve(run_id, amount)
        except Exception:
            reservation_write_failed = amount
            raise AnnouncementError("search_reservation_receipt_failed",
                                    f"Nothing was searched on X. ${amount} was reserved from the site's allowance; "
                                    "check the budget before retrying.") from None

    def failed(code: str) -> None:
        summary = {"errorCode": code}
        if reservation_write_failed is not None:
            store.finish(run_id, "failed", {**summary, "providerRequestMade": False},
                         reserved_usd=reservation_write_failed)
        else:
            store.finish(run_id, "failed" if reserved else "refused", summary)

    try:
        result = search(reservation)
    except AnnouncementError as error:
        try:
            failed(error.code)
        except Exception:
            if reservation_write_failed is not None:
                return {"ok": False, "runId": run_id, "error": error.code,
                        "message": f"{error.message} The run receipt could not be saved."}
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
        if select_candidate is None:
            store.finish(run_id, "completed" if receipt["publicPosts"] else "empty", summary)
        else:
            from .opportunity_inbox import binding
            try:
                result["candidate"] = select_candidate(result)
            except Exception:
                # The paid read already happened. Keep its accounting and do not
                # imply the absence of a suggestion or encourage another paid read.
                result["candidate"] = None
                result["candidateError"] = "Ranking is unavailable; this search was recorded. Do not retry just to reopen it."
                summary["errorCode"] = "opportunity_ranking_unavailable"
            store.finish(run_id, "completed" if receipt["publicPosts"] else "empty", summary,
                         candidate_binding=binding(result["candidate"]))
    except Exception:
        return {"ok": False, "runId": run_id, "error": "search_run_update_failed",
                "message": "The search ran, but its outcome could not be saved. Check the budget before retrying."}
    return {"ok": True, "runId": run_id, **result}
