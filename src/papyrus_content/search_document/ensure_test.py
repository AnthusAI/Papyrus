from . import store
from .backfill_test import BUCKET, Client as RebuildClient, fixture
from .ensure import BUILD_TASK, build_search_document, ensure_search_document
from .fakes import FakeS3


class SiteClient(RebuildClient):
    """The rebuild's client, which also lists the corpora the way a deploy's does."""

    def __init__(self, *args, corpora=("knowledge-corpus-x",)):
        super().__init__(*args)
        self.corpora = corpora

    def list_records(self, model, *args, **kwargs):
        assert model == "KnowledgeCorpus"
        return [{"id": corpus} for corpus in self.corpora]


def site(corpora=("knowledge-corpus-x",)):
    base = fixture()
    return SiteClient(base.heads, base.references, corpora=corpora)


def writer():
    s3 = FakeS3()
    return store.SearchDocumentWriter(s3, BUCKET, sleep=lambda seconds: None), s3


def test_a_deploy_that_finds_no_marker_starts_the_build_and_one_that_finds_it_does_nothing():
    document, s3 = writer()
    scheduled = []
    assert ensure_search_document(document, lambda task: scheduled.append(task) or True) == {"searchDocument": "build started"}
    assert scheduled == [{"task": BUILD_TASK}] and s3.puts == []
    build_search_document(site(), document, echo=lambda line: None)
    scheduled.clear()
    assert ensure_search_document(document, lambda task: scheduled.append(task) or True) == {"searchDocument": "already built"}
    assert scheduled == []
    assert ensure_search_document(*(writer()[0], lambda task: False)) == {"searchDocument": "build could not be started"}


def test_the_build_writes_every_story_and_reference_and_the_marker_last_and_a_second_run_does_nothing():
    document, s3 = writer()
    result = build_search_document(site(), document, echo=lambda line: None)
    assert result["searchDocument"] == "built" and result["stories"] > 0 and result["references"] == 2
    assert s3.puts[-1] == store.BUILT_KEY and s3.puts.count(store.BUILT_KEY) == 1
    assert document.is_built()
    puts = list(s3.puts)
    assert build_search_document(site(), document, echo=lambda line: None) == {"searchDocument": "already built"}
    assert s3.puts == puts


def test_a_new_site_with_no_corpus_still_builds_its_stories():
    document, _ = writer()
    result = build_search_document(site(corpora=()), document, echo=lambda line: None)
    assert result["searchDocument"] == "built" and result["stories"] > 0 and result["references"] == 0
    assert document.is_built()


def test_a_build_that_fails_part_way_leaves_no_marker_so_the_next_deploy_asks_again():
    document, s3 = writer()
    s3.fail_next_put = ["InternalError"]
    try:
        build_search_document(site(), document, echo=lambda line: None)
    except Exception:   # noqa: BLE001 - whichever way the write fails
        pass
    assert not document.is_built()
    assert ensure_search_document(document, lambda task: True) == {"searchDocument": "build started"}


def _content_actions():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "amplify/functions/content-actions/handler.py"
    spec = importlib.util.spec_from_file_location("search_document_content_actions", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_content_actions_runs_the_ensure_and_build_tasks_and_counts_the_build_as_a_sweep(monkeypatch):
    handler = _content_actions()
    document, _ = writer()
    monkeypatch.setattr(store.SearchDocumentWriter, "in_storage_bucket", classmethod(lambda cls: document))
    scheduled = []
    monkeypatch.setattr(handler, "schedule_projection_task", lambda task, error: scheduled.append(task) or True)
    assert handler.run_search_document_ensure() == {"searchDocument": "build started"}
    assert scheduled == [{"task": BUILD_TASK}]
    assert handler.run_search_document_build(site())["searchDocument"] == "built"
    assert handler.run_search_document_ensure() == {"searchDocument": "already built"}
    assert handler.metered_caller({"projectionTask": {"task": BUILD_TASK}}) == (f"lambda:content-actions:{BUILD_TASK}", True)
