from datetime import timedelta

import pytest

from . import store
from .entries import reference_entry, shard_of, story_entry
from .fakes import FakeS3, reference_row, story_row

BUCKET = "bucket"


def change(entry, **extra):
    return {"lineageId": entry["lineageId"], "entry": entry, "rowId": entry["id"], "versionNumber": entry["versionNumber"], "updatedAt": entry["updatedAt"],
            "removeIfRowId": None, **extra}


def removal(lineage, row_id, **extra):
    return {"lineageId": lineage, "entry": None, "rowId": row_id, "removeIfRowId": row_id, **extra}


def writer(s3=None):
    s3 = s3 or FakeS3()
    return store.SearchDocumentWriter(s3, BUCKET, sleep=lambda seconds: None), s3


def lineages_in_different_shards(count=2):
    found, seen = [], set()
    for number in range(500):
        lineage = f"story-{number}"
        if shard_of("stories", lineage) not in seen:
            seen.add(shard_of("stories", lineage))
            found.append(lineage)
        if len(found) == count:
            return found


def test_a_change_rewrites_only_its_shard():
    a, b = lineages_in_different_shards()
    w, s3 = writer()
    w.apply("stories", [change(story_entry(story_row(a))), change(story_entry(story_row(b)))])
    assert len(s3.puts) == 2
    s3.puts.clear()
    w.apply("stories", [change(story_entry(story_row(a, version=2)))])
    assert s3.puts == [store.shard_key("stories", shard_of("stories", a))]


def test_a_write_conflict_is_retried_and_merged():
    a = lineages_in_different_shards(1)[0]
    w, s3 = writer()
    w.apply("stories", [change(story_entry(story_row(a)))])
    other, _ = writer(s3)
    original = w._read

    def read_then_lose_the_race(key):
        answer = original(key)
        if not s3.fail_next_put and not getattr(read_then_lose_the_race, "raced", False):
            read_then_lose_the_race.raced = True
            sibling = next(name for name in (f"story-x{n}" for n in range(500)) if shard_of("stories", name) == shard_of("stories", a))
            other.apply("stories", [change(story_entry(story_row(sibling)))])   # another writer changes the shard after this one read it
        return answer
    w._read = read_then_lose_the_race
    assert w.apply("stories", [change(story_entry(story_row(a, version=2)))]) == {}
    held = w.stored("stories", shard_of("stories", a))
    assert held[a]["versionNumber"] == 2 and len(held) == 2   # the other writer's entry survived the retry


def test_a_write_that_keeps_conflicting_fails_its_shard_and_names_its_records():
    a = lineages_in_different_shards(1)[0]
    w, s3 = writer()
    s3.fail_next_put = ["412"] * 20
    failed = w.apply("stories", [change(story_entry(story_row(a)), sequence="seq-1")])
    assert failed == {shard_of("stories", a): ["seq-1"]}


def test_an_older_version_never_replaces_a_newer_entry():
    a = lineages_in_different_shards(1)[0]
    w, _ = writer()
    w.apply("stories", [change(story_entry(story_row(a, version=3, title="new")))])
    w.apply("stories", [change(story_entry(story_row(a, version=2, title="old")))])
    assert w.stored("stories", shard_of("stories", a))[a]["title"] == "new"


def test_a_superseded_row_removes_the_entry_only_while_it_is_the_head():
    a = lineages_in_different_shards(1)[0]
    w, _ = writer()
    w.apply("stories", [change(story_entry(story_row(a, version=2)))])
    w.apply("stories", [removal(a, f"{a}-v1")])   # the old head losing its key arrives late
    assert a in w.stored("stories", shard_of("stories", a))
    w.apply("stories", [removal(a, f"{a}-v2")])
    assert a not in w.stored("stories", shard_of("stories", a))


def test_an_unchanged_entry_writes_nothing():
    a = lineages_in_different_shards(1)[0]
    w, s3 = writer()
    entry = story_entry(story_row(a))
    w.apply("stories", [change(entry)])
    s3.puts.clear()
    w.apply("stories", [change(entry)])
    assert s3.puts == []


def test_the_reader_refetches_only_changed_shards_after_the_ttl():
    a, b = lineages_in_different_shards()
    w, s3 = writer()
    w.apply("stories", [change(story_entry(story_row(a))), change(story_entry(story_row(b)))])
    now = [0.0]
    reader = store.SearchDocumentReader(s3, BUCKET, ttl=20.0, clock=lambda: now[0])
    assert {entry["lineageId"] for entry in reader.entries("stories")} == {a, b}
    s3.gets.clear()
    reader.entries("stories")
    assert s3.gets == []   # inside the ttl: no request at all
    now[0] = 25.0
    w.apply("stories", [change(story_entry(story_row(a, version=2, title="changed")))])
    s3.gets.clear()
    titles = {entry["lineageId"]: entry["title"] for entry in reader.entries("stories")}
    assert titles[a] == "changed"
    asked_with_etag = {key for key, sent in s3.gets if sent}
    assert asked_with_etag == {store.shard_key("stories", shard_of("stories", name)) for name in (a, b)}   # the two shards the reader holds were asked "changed?"
    s3.gets.clear()
    now[0] = 50.0
    reader.entries("stories")
    assert reader._shards["stories"][shard_of("stories", b)].entries[b]["title"] == f"Title of {b}"   # an unchanged shard answered 304 and kept its copy


def test_a_missing_shard_is_empty():
    reader = store.SearchDocumentReader(FakeS3(), BUCKET)
    assert reader.entries("references") == [] and reader.built() is None and reader.document_updated_at("references") is None


def test_an_oversized_shard_is_refused(monkeypatch):
    a = lineages_in_different_shards(1)[0]
    w, s3 = writer()
    monkeypatch.setattr(store, "MAX_SHARD_BYTES", 200)
    failed = w.apply("stories", [change(story_entry(story_row(a, bodyMarkus="words " * 200)), sequence="s")])
    assert failed and s3.puts == []


def test_a_reference_entry_round_trips_and_the_marker_is_read():
    w, s3 = writer()
    entry = reference_entry(reference_row("r1"), text="hello world")
    w.apply("references", [change(entry)])
    w.write_built_marker({"stories": 0, "references": 1})
    reader = store.SearchDocumentReader(s3, BUCKET)
    assert reader.entries("references")[0]["lineageId"] == "r1" and reader.built()["counts"] == {"stories": 0, "references": 1}
    assert reader.document_updated_at("references").endswith("Z")
    reader.forget("references", "r1")
    assert reader.entries("references") == []


def test_the_command_line_reader_turns_an_s3_refusal_into_a_sentence(monkeypatch):
    s3 = FakeS3()
    s3.denied = True
    checked = store._AccessChecked(store.SearchDocumentReader(s3, BUCKET))
    from ..command_runner import ToolForbidden

    with pytest.raises(ToolForbidden, match="editors and admins"):
        checked.entries("stories")


def test_the_content_actions_writer_uses_the_storage_bucket_it_already_names(monkeypatch):
    # content-actions holds the storage bucket's name once (PAPYRUS_MEDIA_BUCKET_NAME); the search document lives in that bucket.
    monkeypatch.delenv(store.BUCKET_ENV, raising=False)
    monkeypatch.setenv(store.STORAGE_BUCKET_ENV, "site-storage")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    assert store.SearchDocumentWriter.in_storage_bucket().bucket == "site-storage"


def test_the_content_actions_writer_refuses_without_the_storage_bucket(monkeypatch):
    monkeypatch.delenv(store.STORAGE_BUCKET_ENV, raising=False)
    monkeypatch.setenv(store.BUCKET_ENV, "not-read-here")
    with pytest.raises(RuntimeError, match="PAPYRUS_MEDIA_BUCKET_NAME"):
        store.SearchDocumentWriter.in_storage_bucket()


# --- one document per tenant on a shared stack (PPY-a1861c) ---

from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE  # noqa: E402
from . import SearchDocumentTenantRequired, document_prefix  # noqa: E402


def test_a_dedicated_stack_keeps_its_one_document_whatever_its_tenant(monkeypatch):
    monkeypatch.delenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, raising=False)
    assert document_prefix(None) == document_prefix("mom") == "search/v1/"
    w, s3 = writer()
    w.tenant = "mom"
    w.apply("stories", [change(story_entry(story_row("s1")))])
    w.write_built_marker({})
    assert all(key.startswith("search/v1/stories/") or key == "search/v1/built.json" for key in s3.puts) and store.BUILT_KEY in s3.puts


def test_a_shared_stack_keeps_one_document_per_tenant_and_refuses_one_with_no_tenant(monkeypatch):
    monkeypatch.setenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, "shared")
    assert document_prefix("alpha") == "search/v1/alpha/"
    with pytest.raises(SearchDocumentTenantRequired):
        document_prefix(None)
    root, s3 = writer()
    with pytest.raises(SearchDocumentTenantRequired):
        root.apply("stories", [change(story_entry(story_row("s1")))])
    with pytest.raises(SearchDocumentTenantRequired):
        store.SearchDocumentReader(s3, BUCKET).entries("stories")
    assert s3.puts == [] and s3.gets == []
    alpha, beta = root.for_tenant("alpha"), root.for_tenant("beta")
    alpha.apply("stories", [change(story_entry(story_row("a1")))])
    alpha.write_built_marker({})
    assert s3.puts == [store.shard_key("stories", shard_of("stories", "a1"), "search/v1/alpha/"), "search/v1/alpha/built.json"]
    assert alpha.is_built() and not beta.is_built()
    assert [entry["lineageId"] for entry in store.SearchDocumentReader(s3, BUCKET, tenant="alpha").entries("stories")] == ["a1"]
    assert store.SearchDocumentReader(s3, BUCKET, tenant="beta").entries("stories") == []
