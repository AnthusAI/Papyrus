from __future__ import annotations

from datetime import datetime, timezone

from botocore.exceptions import ClientError


class FakeLedgerTable:
    """The monitoring table as far as the ledger uses it: transactional puts with a not-exists condition, and numeric ADD updates."""

    name = "monitoring"

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}
        self.transactions = 0
        self.meta = type("Meta", (), {"client": self})()

    def transact_write_items(self, TransactItems):
        self.transactions += 1
        self.before_write()
        writes = [item.get("Put") or item["Update"] for item in TransactItems]
        keys = [(write.get("Item") or write["Key"])["pk"] + "|" + (write.get("Item") or write["Key"])["sk"] for write in writes]
        assert len(set(keys)) == len(keys), "a transaction names each row once"
        reasons = [{"Code": "None" if self._holds(write) else "ConditionalCheckFailed"} for write in writes]
        if any(reason["Code"] != "None" for reason in reasons):
            raise ClientError({"Error": {"Code": "TransactionCanceledException", "Message": "cancelled"}, "CancellationReasons": reasons}, "TransactWriteItems")
        for item in TransactItems:
            if "Put" in item:
                self.rows[(item["Put"]["Item"]["pk"], item["Put"]["Item"]["sk"])] = dict(item["Put"]["Item"])
            else:
                update = item["Update"]
                row = self.rows.setdefault((update["Key"]["pk"], update["Key"]["sk"]), dict(update["Key"]))
                values, names = update["ExpressionAttributeValues"], update.get("ExpressionAttributeNames") or {}
                additions, _, settings = update["UpdateExpression"].rpartition("SET ")
                for addition in filter(None, additions.strip().removeprefix("ADD ").split(", ")):
                    field, name = addition.split()
                    row[field] = row.get(field, 0) + values[name]
                for setting in settings.split(", "):
                    field, name = setting.split(" = ")
                    row[names.get(field, field)] = values[name]

    def before_write(self):
        """Another writer's moment: a test replaces it to change the table between a read and the write that depends on it."""

    def _holds(self, write):
        condition = write.get("ConditionExpression")
        if not condition:
            return True
        key = write.get("Item") or write["Key"]
        row, names, values = self.rows.get((key["pk"], key["sk"])) or {}, write.get("ExpressionAttributeNames") or {}, write.get("ExpressionAttributeValues") or {}

        def true(term):
            if term.startswith("attribute_not_exists("):
                return term[len("attribute_not_exists("):-1] not in row
            field, operator, name = term.split()
            held = row.get(names.get(field, field))
            return held is not None and (held == values[name] if operator == "=" else held != values[name])

        return any(all(true(term) for term in option.split(" AND ")) for option in condition.split(" OR "))

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ReturnValues=None):
        """The one update the X counter makes: ADD microUsd :cost, calls :one SET updatedAt = :stamp."""
        assert UpdateExpression == "ADD microUsd :cost, calls :one SET updatedAt = :stamp", UpdateExpression
        row = self.rows.setdefault((Key["pk"], Key["sk"]), dict(Key))
        row["microUsd"] = row.get("microUsd", 0) + ExpressionAttributeValues[":cost"]
        row["calls"] = row.get("calls", 0) + ExpressionAttributeValues[":one"]
        row["updatedAt"] = ExpressionAttributeValues[":stamp"]
        return {"Attributes": dict(row)} if ReturnValues == "ALL_NEW" else {}

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeValues=None):
        """The one conditional put the last-post record makes: not-exists, or one named field equal to a value."""
        key = (Item["pk"], Item["sk"])
        held = self.rows.get(key)
        if ConditionExpression == "attribute_not_exists(pk)":
            holds = held is None
        elif ConditionExpression:
            field, name = ConditionExpression.split(" = ")
            holds = held is not None and held.get(field) == ExpressionAttributeValues[name]
        else:
            holds = True
        if not holds:
            raise ClientError({"Error": {"Code": "ConditionalCheckFailedException", "Message": "The conditional request failed"}}, "PutItem")
        self.rows[key] = dict(Item)

    def query(self, KeyConditionExpression, FilterExpression, ExpressionAttributeNames, ExpressionAttributeValues, ConsistentRead=False, ExclusiveStartKey=None):
        """The one query the ledger makes, for reservations nobody closed. Each row is a page of its own, so a reader that stops at the first page is caught."""
        assert KeyConditionExpression == "pk = :pk AND begins_with(sk, :prefix)" and FilterExpression == "#state = :held AND reservedAt < :before"
        values = ExpressionAttributeValues
        rows = sorted((sk, row) for (pk, sk), row in self.rows.items() if pk == values[":pk"] and sk.startswith(values[":prefix"]))
        rows = [(sk, row) for sk, row in rows if ExclusiveStartKey is None or sk > ExclusiveStartKey["sk"]]
        if not rows:
            return {"Items": []}
        sk, row = rows[0]
        held = row[ExpressionAttributeNames["#state"]] == values[":held"] and row["reservedAt"] < values[":before"]
        return {"Items": [dict(row)] if held else [], **({"LastEvaluatedKey": {"pk": values[":pk"], "sk": sk}} if len(rows) > 1 else {})}

    def get_item(self, Key, ConsistentRead=False):
        row = self.rows.get((Key["pk"], Key["sk"]))
        return {"Item": dict(row)} if row else {}


MOMENT = datetime(2026, 11, 18, 15, 0, tzinfo=timezone.utc)   # a Wednesday


def test_a_run_with_no_model_call_adds_nothing():
    from papyrus_content.procedure_runner import record_spend, spend_of

    class Decision:
        responsibility, state = "rate", None

    assert spend_of({"tenantId": "alpha"}, Decision(), {"toolsUsed": {"x": 1}}, None) is None
    assert spend_of({"tenantId": "alpha"}, Decision(), None, None) is None
    table = FakeLedgerTable()
    record_spend(table, None, {"runId": "run-1", "spend": None})
    assert table.rows == {} and table.transactions == 0


def test_a_site_with_no_budget_is_counted_by_the_month():
    from papyrus_content.procedure_runner import spend_of

    class Decision:
        responsibility, state = None, None

    spend = spend_of({"tenantId": "alpha"}, Decision(), {"calls": 2, "unpricedCalls": 0}, 0.01)
    assert spend["period"] == "month" and spend["responsibility"] is None


def test_the_cycle_is_the_day_the_monday_or_the_first():
    from papyrus_content.spend_ledger import cycle_start

    assert cycle_start("day", MOMENT).isoformat() == "2026-11-18"
    assert cycle_start("week", MOMENT).isoformat() == "2026-11-16"
    assert cycle_start("month", MOMENT).isoformat() == "2026-11-01"
