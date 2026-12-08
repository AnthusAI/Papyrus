from . import store
from .entries import shard_of
from .fakes import FakeS3, record, reference_row, story_row
from .stream import stream_handler

BUCKET = "bucket"


def setup():
    s3 = FakeS3()
    return store.SearchDocumentWriter(s3, BUCKET, sleep=lambda seconds: None), s3


def held(writer, kind, lineage):
    return writer.stored(kind, shard_of(kind, lineage)).get(lineage)


def run(writer, records, **options):
    return stream_handler({"Records": records}, writer=writer, tenant=options.pop("tenant", ""), text_reader=options.pop("text_reader", lambda row: "captured text"), **options)


def test_item_and_reference_records_update_the_document():
    writer, _ = setup()
    answer = run(writer, [record("Item", None, story_row("s1", title="School board"), "1"), record("Reference", None, reference_row("r1", title="Agent memory"), "2")])
    assert answer == {"batchItemFailures": []}
    assert held(writer, "stories", "s1")["title"] == "School board"
    assert held(writer, "references", "r1")["title"] == "Agent memory" and " captured " in held(writer, "references", "r1")["textTokens"]
    # a new version: the new head takes over and the old row losing its key changes nothing
    old = story_row("s1", title="School board")
    run(writer, [record("Item", story_row("s1", version=2, head=False, title="x"), story_row("s1", version=2, title="Second"), "3"),
                 record("Item", old, {**old, "headStageKey": None, "versionState": "superseded"}, "4")])
    assert held(writer, "stories", "s1")["title"] == "Second"


def test_a_failed_shard_reports_only_its_records():
    writer, s3 = setup()
    names = [f"s{n}" for n in range(40)]
    first = names[0]
    other = next(name for name in names if shard_of("stories", name) != shard_of("stories", first))
    original = writer._apply_shard

    def failing(kind, shard, changes):
        if shard == shard_of("stories", first):
            raise RuntimeError("boom")
        return original(kind, shard, changes)
    writer._apply_shard = failing
    answer = run(writer, [record("Item", None, story_row(first), "1"), record("Item", None, story_row(other), "2")])
    assert answer == {"batchItemFailures": [{"itemIdentifier": "1"}]}
    assert held(writer, "stories", other) is not None


def test_other_tenants_and_system_items_are_ignored():
    writer, s3 = setup()
    run(writer, [record("Item", None, story_row("mine", tenantId="t1"), "1"), record("Item", None, story_row("theirs", tenantId="t2"), "2"),
                 record("Item", None, story_row("page", type="doctrine", tenantId="t1"), "3"), record("Reference", None, reference_row("other-ref", tenantId="t2"), "4")], tenant="t1")
    assert held(writer, "stories", "mine") and not held(writer, "stories", "theirs") and not held(writer, "stories", "page") and not held(writer, "references", "other-ref")


def test_remove_events_remove_the_entry():
    writer, _ = setup()
    story, ref = story_row("s1"), reference_row("r1")
    run(writer, [record("Item", None, story, "1"), record("Reference", None, ref, "2")])
    assert held(writer, "stories", "s1") and held(writer, "references", "r1")
    run(writer, [record("Item", story, None, "3"), record("Reference", ref, {**ref, "feedStateKey": None}, "4")])   # a delete; a Reference that left its feed
    assert held(writer, "stories", "s1") is None and held(writer, "references", "r1") is None
    run(writer, [record("Reference", None, ref, "5"), record("Reference", ref, None, "6")])
    assert held(writer, "references", "r1") is None


def test_reference_text_is_read_only_when_capture_changes():
    writer, _ = setup()
    reads = []

    def reader(row):
        reads.append(row["id"])
        return "recollection"
    ref = reference_row("r1")
    run(writer, [record("Reference", None, ref, "1")], text_reader=reader)
    run(writer, [record("Reference", ref, {**ref, "starRating": 5}, "2")], text_reader=reader)   # a rating: no new read, the text words are kept
    assert reads == ["r1-v1"] and held(writer, "references", "r1")["starRating"] == 5 and " recollection " in held(writer, "references", "r1")["textTokens"]
    run(writer, [record("Reference", ref, {**ref, "captureState": "failed"}, "3")], text_reader=reader)
    assert len(reads) == 2
    run(writer, [record("Reference", ref, {**ref, "contentHash": "h2"}, "4")], text_reader=lambda row: None)   # a read that fails shows in the entry
    assert held(writer, "references", "r1")["textIndexed"] is False


def test_a_replayed_batch_changes_nothing():
    writer, s3 = setup()
    records = [record("Item", None, story_row("s1"), "1"), record("Reference", None, reference_row("r1"), "2")]
    run(writer, records)
    s3.puts.clear()
    run(writer, records)
    assert s3.puts == []
