from papyrus_content.read_memo import ReadsOnce


class CountingClient:
    tenant_id = "tenant-a"

    def __init__(self):
        self.reads = []

    def get_record(self, model, record_id):
        self.reads.append(("get_record", model, record_id))
        return {"id": record_id, "tags": ["x"]}

    def list_by_index(self, index, key, *, limit=100):
        self.reads.append(("list_by_index", index, key, limit))
        return [{"id": key}]

    def upsert(self, model, record):
        self.reads.append(("upsert", model))


def test_a_repeated_read_is_answered_from_the_first_and_costs_no_round_trip():
    client = CountingClient()
    reads = ReadsOnce(client)
    assert reads.list_by_index("itemBySlug", "glossary") == reads.list_by_index("itemBySlug", "glossary")
    reads.get_record("Item", "a"), reads.get_record("Item", "a")
    assert client.reads == [("list_by_index", "itemBySlug", "glossary", 100), ("get_record", "Item", "a")]
    assert reads.repeated_reads_saved == 2


def test_reads_that_differ_in_any_argument_are_all_made():
    client = CountingClient()
    reads = ReadsOnce(client)
    reads.list_by_index("itemBySlug", "a"), reads.list_by_index("itemBySlug", "b"), reads.list_by_index("itemBySlug", "a", limit=5)
    assert len(client.reads) == 3 and reads.repeated_reads_saved == 0


def test_a_caller_that_changes_its_answer_changes_nothing_for_the_next_read():
    reads = ReadsOnce(CountingClient())
    reads.get_record("Item", "a")["tags"].append("changed")
    assert reads.get_record("Item", "a")["tags"] == ["x"]


def test_everything_else_goes_straight_to_the_client():
    client = CountingClient()
    reads = ReadsOnce(client)
    assert reads.tenant_id == "tenant-a"
    reads.upsert("Item", {})
    assert client.reads == [("upsert", "Item")]
