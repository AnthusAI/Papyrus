"""A wake the runner refuses for its site says why on the Run-now row that started it, so the row does not stay starting."""
from papyrus_content import procedure_runner, run_outcomes
from papyrus_content.agent_wakes import WakeSiteRejected

PARTITION = "MONITOR#hn"
ROW_KEY = "MANUAL#site.translate#2026-12-26T18:11:10Z"


class RowsTable:
    def __init__(self, rows):
        self.rows, self.updates = rows, []

    def get_item(self, Key):
        row = self.rows.get((Key["pk"], Key["sk"]))
        return {"Item": row} if row else {}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeNames, ExpressionAttributeValues):
        self.updates.append((Key, ExpressionAttributeValues))


def refused(trigger, queue_site="machines-on-machines"):
    request = {"wakeKey": "wake-1", "trigger": trigger}
    rejected = WakeSiteRejected("the message's openaiKeyParameter is not what the record says; nothing was run", queue_site)
    return request, rejected


def trigger_for(sk=ROW_KEY, pk=PARTITION):
    return {"kind": "manual", "pk": pk, "sk": sk}


def test_a_refused_wake_writes_its_reason_on_the_run_now_row_of_the_queues_own_site():
    table = RowsTable({(PARTITION, ROW_KEY): {"publicationId": "machines-on-machines", "status": "starting"}})
    request, rejected = refused(trigger_for())
    procedure_runner.record_rejected_site(lambda: table, request, rejected)
    (key, values), = table.updates
    assert key == {"pk": PARTITION, "sk": ROW_KEY}
    assert values[":s"] == "notRunnable" and values[":o"] == "failed" and values[":w"] == run_outcomes.WAKE_SITE_REJECTED and "openaiKeyParameter" in values[":e"]


def test_a_run_now_row_of_another_site_is_not_written():
    table = RowsTable({(PARTITION, ROW_KEY): {"publicationId": "shipped", "status": "starting"}})
    request, rejected = refused(trigger_for())
    procedure_runner.record_rejected_site(lambda: table, request, rejected)
    assert table.updates == []


def test_a_row_that_does_not_exist_is_not_created_by_a_refusal():
    table = RowsTable({})
    request, rejected = refused(trigger_for())
    procedure_runner.record_rejected_site(lambda: table, request, rejected)
    assert table.updates == []


def test_a_message_cannot_aim_the_write_outside_the_monitoring_partitions():
    table = RowsTable({("SOMETHING#else", ROW_KEY): {"publicationId": "machines-on-machines"}})
    request, rejected = refused(trigger_for(pk="SOMETHING#else"))
    procedure_runner.record_rejected_site(lambda: table, request, rejected)
    assert table.updates == []
