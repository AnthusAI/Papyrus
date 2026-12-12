from . import store
from .backfill import rebuild
from .entries import shard_of
from .fakes import FakeS3, reference_row, story_row

BUCKET = "bucket"


class Client:
    def __init__(self, heads: dict[str, list[dict]], references: dict[str, list[dict]]):
        self.heads, self.references, self.reads, self.index_calls = heads, references, [], []

    def list_by_index(self, name, key):
        self.index_calls.append((name, key))
        if name == "itemsByHeadStage":
            return [{"id": row["id"]} for row in self.heads.get(key, [])]
        assert name == "referencesByCurationStatusKey"
        return self.references.get(key, [])

    def get_records_by_id(self, model, ids):
        assert model == "Item"
        return {row["id"]: row for rows in self.heads.values() for row in rows if row["id"] in ids}

    def list_records(self, *args, **kwargs):
        raise AssertionError("a rebuild never scans a table")


def fixture():
    heads = {"published": [story_row("s1"), story_row("s2", stage="published", title="Two")], "spiked": [story_row("s3", stage="spiked")]}
    refs = {"knowledge-corpus-x#pending": [reference_row("r1")], "knowledge-corpus-x#accepted": [reference_row("r2", curationStatus="accepted")]}
    return Client(heads, refs)


def writer():
    s3 = FakeS3()
    return store.SearchDocumentWriter(s3, BUCKET, sleep=lambda seconds: None), s3


def test_rebuild_reads_heads_by_stage_and_references_by_status_never_a_scan():
    client = fixture()
    w, _ = writer()
    counts = rebuild(client, w, dry_run=False, corpus_ids=["knowledge-corpus-x"], reference_text=lambda row: "text")
    assert counts["stories"] == 3 and counts["references"] == 2
    assert {call[0] for call in client.index_calls} == {"itemsByHeadStage", "referencesByCurationStatusKey"}
    assert ("itemsByHeadStage", "retired") in client.index_calls and ("referencesByCurationStatusKey", "knowledge-corpus-x#rejected") in client.index_calls
    assert w.stored("stories", shard_of("stories", "s3"))["s3"]["stage"] == "spiked"


def test_preview_writes_nothing():
    client = fixture()
    w, s3 = writer()
    counts = rebuild(client, w, dry_run=True, corpus_ids=["knowledge-corpus-x"], reference_text=lambda row: "text")
    assert counts["storiesWritten"] == 3 and counts["referencesWritten"] == 2 and s3.puts == []


def test_rebuild_keeps_newer_stream_entries():
    client = fixture()
    w, _ = writer()
    newer = story_row("s1", version=5, title="Written by the stream")
    from .entries import story_entry
    w.apply("stories", [{"lineageId": "s1", "entry": story_entry(newer), "rowId": newer["id"], "removeIfRowId": None}])
    rebuild(client, w, kinds=("stories",), dry_run=False)
    assert w.stored("stories", shard_of("stories", "s1"))["s1"]["title"] == "Written by the stream"


def test_rebuild_writes_the_built_marker_last_and_a_second_run_writes_nothing():
    client = fixture()
    w, s3 = writer()
    rebuild(client, w, dry_run=False, corpus_ids=["knowledge-corpus-x"], reference_text=lambda row: "text")
    assert s3.puts[-1] == store.BUILT_KEY and store.SearchDocumentReader(s3, BUCKET).built()["counts"] == {"stories": 3, "references": 2}
    s3.puts.clear()
    counts = rebuild(client, w, dry_run=False, corpus_ids=["knowledge-corpus-x"], reference_text=lambda row: "text")
    assert counts["storiesWritten"] == 0 and counts["referencesWritten"] == 0 and s3.puts == [store.BUILT_KEY]


def test_a_site_with_no_tenant_id_rebuilds_and_its_stream_consumer_takes_a_story_with_no_tenant():
    from .fakes import record
    from .stream import stream_handler

    client = fixture()
    assert getattr(client, "tenant_id", None) is None   # the rebuild asks for the stage and status partitions as they are, with no tenant prefix
    w, _ = writer()
    counts = rebuild(client, w, dry_run=False, corpus_ids=["knowledge-corpus-x"], reference_text=lambda row: "text")
    assert counts["stories"] == 3 and counts["references"] == 2
    assert stream_handler({"Records": [record("Item", None, story_row("s9", title="New"), "1")]}, writer=w, tenant="", text_reader=lambda row: None) == {"batchItemFailures": []}
    assert w.stored("stories", shard_of("stories", "s9"))["s9"]["title"] == "New"
