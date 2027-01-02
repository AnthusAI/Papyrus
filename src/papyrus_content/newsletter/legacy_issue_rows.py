"""The old ``ISSUE#`` rows, read only: what the two conversion commands read and nothing else does.

Before roundups were Announcements and Deliveries an issue was ``ISSUE#<id>`` / ``META`` (listed by the ``byList`` index under the constant ``#issues``), its rendered mail was
``ISSUE#<id>`` / ``RENDER`` and one draft for each list and week was claimed by ``ROUNDUP#<listId>`` / ``PERIOD#<yyyy-ww>``. Nothing writes those rows any more. The conversions
(``announcements.issue_conversion``, ``announcements.alert_conversion``) read them once, and the rows stay in the table as history. This class has no write method.
"""
from __future__ import annotations

from typing import Any

from .store import Store, _de, _ser

ISSUE_INDEX_PARTITION = "#issues"


class LegacyIssueRows:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.client = store.client
        self.table = store.table_name

    def get(self, issue_id: str) -> dict[str, Any] | None:
        response = self.client.get_item(TableName=self.table, Key=_ser({"pk": f"ISSUE#{issue_id}", "sk": "META"}), ConsistentRead=True)
        return _de(response["Item"]) if "Item" in response else None

    def get_render(self, issue_id: str) -> dict[str, Any] | None:
        response = self.client.get_item(TableName=self.table, Key=_ser({"pk": f"ISSUE#{issue_id}", "sk": "RENDER"}), ConsistentRead=True)
        return _de(response["Item"]) if "Item" in response else None

    def list_all(self) -> list[dict[str, Any]]:
        keys: list[dict[str, Any]] = []
        start: dict[str, Any] | None = None
        while True:
            page = self.client.query(
                TableName=self.table, IndexName="byList", KeyConditionExpression="gsiList = :l", ExpressionAttributeValues=_ser({":l": ISSUE_INDEX_PARTITION}),
                **({"ExclusiveStartKey": start} if start else {}),
            )
            keys += [{"pk": item["pk"], "sk": item["sk"]} for item in page.get("Items", [])]
            start = page.get("LastEvaluatedKey")
            if not start:
                break
        rows: list[dict[str, Any]] = []
        for offset in range(0, len(keys), 100):
            pending = {self.table: {"Keys": keys[offset : offset + 100], "ConsistentRead": True}}
            while pending:
                response = self.client.batch_get_item(RequestItems=pending)
                rows += [_de(item) for item in response.get("Responses", {}).get(self.table, [])]
                pending = response.get("UnprocessedKeys") or {}
        return rows
