from . import remove_from_search, remove_story, store
from .entries import shard_of, story_entry
from .fakes import FakeS3, story_row

BUCKET = "bucket"


def test_remove_from_search_removes_and_forgets():
    s3 = FakeS3()
    writer = store.SearchDocumentWriter(s3, BUCKET, sleep=lambda seconds: None)
    row = story_row("s1")
    writer.apply("stories", [{"lineageId": "s1", "entry": story_entry(row), "rowId": row["id"], "removeIfRowId": None}])
    reader = store.SearchDocumentReader(s3, BUCKET)
    assert [entry["lineageId"] for entry in reader.entries("stories")] == ["s1"]
    assert remove_from_search("stories", "s1", writer=writer, reader=reader) == {"removed": True}
    assert reader.entries("stories") == [] and "s1" not in writer.stored("stories", shard_of("stories", "s1"))
    assert remove_from_search("stories", "s1", writer=writer, reader=reader) == {"removed": False}


def test_without_a_writer_it_reports_the_stream_will_remove_it(monkeypatch):
    monkeypatch.setattr(store.SearchDocumentWriter, "available", classmethod(lambda cls: None))
    monkeypatch.delenv(store.BUCKET_ENV, raising=False)
    assert remove_from_search("stories", "s1") == {"removed": False, "pending": "stream"}
    assert remove_story(object(), "s1") == {"removed": False, "pending": "stream"}
