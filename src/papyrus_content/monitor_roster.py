"""The monitors' records in the monitoring table: the roster row of each monitor, its CONFIG, CONFIG#router and AUDIT# rows (PPY-596f35).

Kept apart from ``monitor_settings`` (the rules of who may change what) so the collector can read the roster without carrying the router.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping

ROSTER_PK = "MONITORS"


def _clean(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


class Roster:
    """The monitors' records in the table. ``table`` is the monitoring table (boto3 ``Table``)."""

    def __init__(self, table: Any):
        self.table = table

    def ids(self) -> list[str]:
        items, kwargs = [], {}
        while True:
            page = self.table.query(KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": ROSTER_PK}, **kwargs)
            items += page.get("Items", [])
            if not page.get("LastEvaluatedKey"):
                return sorted(str(i["sk"]).removeprefix("MONITOR#") for i in items)
            kwargs = {"ExclusiveStartKey": page["LastEvaluatedKey"]}

    def get(self, monitor_id: str, sk: str) -> dict | None:
        item = self.table.get_item(Key={"pk": f"MONITOR#{monitor_id}", "sk": sk}, ConsistentRead=True).get("Item")
        return _clean(item) if item else None

    def put(self, monitor_id: str, sk: str, item: Mapping) -> None:
        from .monitoring_cloud import _storable

        self.table.put_item(Item=_storable({**item, "pk": f"MONITOR#{monitor_id}", "sk": sk}))

    def register(self, monitor_id: str, source_type: str, owner: str | None) -> None:
        self.table.put_item(Item={"pk": ROSTER_PK, "sk": f"MONITOR#{monitor_id}", "sourceType": source_type, **({"ownerPublication": owner} if owner else {})})
