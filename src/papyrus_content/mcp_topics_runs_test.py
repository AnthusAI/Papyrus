import pytest

from . import topic_analysis, topic_runs
from .command_runner import InvalidArgument, NotFound, Principal
from .mcp_topics import StaffTopics
from .topic_runs_test import Bucket
from .topic_dry_run import vector_key

PRINCIPAL = Principal(kind="user", subject="editor-1", is_agent=True)


class Tools(StaffTopics):
    groups = frozenset({"editor"})
    client = type("Client", (), {"index_many": lambda self, index, keys, limit=100: {key: [] for key in keys}})()
    search_document_not_wired = False

    def __init__(self, bucket):
        self.search_store = type("Reader", (), {"s3": bucket, "bucket": "b"})()
        self.vector_metadata_reader = lambda keys: {key: {"summarySource": "curation", "summary": "A summary."} for key in keys}

    def _require_staff(self, principal):
        return None

    def _reference_scope(self):
        return None


@pytest.fixture(autouse=True)
def site(monkeypatch):
    monkeypatch.setattr("papyrus_content.story_reference_list.list_time_zone", lambda *a, **k: "UTC")
    monkeypatch.setattr("papyrus_content.editorial_context.hosted_publication", lambda client: {"key": "site", "corpusId": "knowledge-corpus-site"})
    monkeypatch.setattr("papyrus_content.editorial_context.find_section", lambda client, value: {"id": "security"} if value == "security" else None)
    monkeypatch.setattr("papyrus_content.topic_scope.read_scope", lambda *a, **k: [
        {"id": f"r{n}", "lineageId": f"l{n}", "versionNumber": 1, "sourcePublishedAt": "2026-04-0%d" % (n + 1)} for n in range(5)])
    monkeypatch.setattr("papyrus_content.mcp_topics._today", lambda zone: __import__("datetime").date(2026, 4, 30))


def test_topics_model_without_dry_run_records_a_run_and_returns_its_id_at_once():
    bucket = Bucket()
    answer = Tools(bucket).topics_model(PRINCIPAL, section="security", period="month")
    assert answer["runId"].startswith("topics-") and answer["status"] == "pending" and answer["stored"] is False and "papyrus topics fit --run" in answer["note"]
    assert Tools(bucket).topics_model(PRINCIPAL, section="security", period="month")["stored"] is True   # the same question is not recorded twice


def test_list_show_and_members_read_the_stored_analysis_by_run_or_by_the_same_scope_flags():
    bucket = Bucket()
    tools = Tools(bucket)
    started = tools.topics_model(PRINCIPAL, section="security", period="month")
    run = topic_runs.read_run(topic_runs.Store(bucket, "b"), started["runId"])
    assert tools.topics_list(PRINCIPAL, section="security", period="month")["topics"] == []   # nothing finished yet for those flags
    rows = [{"id": f"l{n}", "lineageId": f"l{n}", "versionNumber": 1, "sourcePublishedAt": "2026-04-0%d" % (n + 1), "title": f"t{n}", "url": f"u{n}"} for n in range(5)]
    report = {"topics": [{"topic_id": 0, "label": "Agents", "label_source": "llm", "keywords": [{"keyword": "agent", "score": 1}], "document_count": 5, "document_ids": [r["id"] for r in rows]}]}
    analysis = topic_analysis.build_analysis(report, rows, {r["id"]: [1.0, 0.0] for r in rows}, site="site", scope=run["scope"], first=run["period"]["from"], last=run["period"]["to"], period="month",
                                             requested_sample=2000, ready_in_scope=5, seed=run["seed"], sample_digest=run["sampleDigest"], now=__import__("datetime").datetime(2026, 4, 30))
    topic_runs.finish_run(topic_runs.Store(bucket, "b"), run, analysis, usage={"costUsd": 0.0})
    by_run = tools.topics_list(PRINCIPAL, run=run["runId"])
    by_flags = tools.topics_list(PRINCIPAL, section="security", period="month")
    assert by_run["topics"] == by_flags["topics"] and by_run["topics"][0]["label"] == "Agents" and "sampled" in by_run["counts"]
    assert tools.topics_show(PRINCIPAL, id="0", run=run["runId"])["topic"]["label"] == "Agents"
    page = tools.topics_members(PRINCIPAL, id="0", run=run["runId"], limit=2)
    assert len(page["members"]) == 2 and page["nextToken"] == "2"
    with pytest.raises(NotFound):
        tools.topics_show(PRINCIPAL, id="9", run=run["runId"])
    with pytest.raises(NotFound):
        tools.topics_list(PRINCIPAL, run="topics-nope")


def test_a_pending_run_is_read_as_pending_not_as_topics():
    bucket = Bucket()
    tools = Tools(bucket)
    started = tools.topics_model(PRINCIPAL, section="security", period="month")
    answer = tools.topics_list(PRINCIPAL, run=started["runId"])
    assert answer["status"] == "pending" and answer["topics"] == [] and "pending" in answer["note"]


def test_a_signed_in_command_line_records_a_run_through_the_site_and_the_hosted_tools_write_directly(monkeypatch):
    """PPY-39cc01: the editor's sign-in role may only read topics/, so its write goes through the data API's topicsWrite door; the tools function's own role writes directly."""
    from .topic_write_door import DoorStore

    bucket = Bucket()
    assert type(Tools(bucket)._topic_store(PRINCIPAL)) is topic_runs.Store   # hosted: the function's reader is wired
    cli = Tools(bucket)
    cli.search_store, cli.groups = None, None
    monkeypatch.setattr("papyrus_content.search_document.store.reader_for_cli", lambda: type("Reader", (), {"s3": bucket, "bucket": "b"})())
    monkeypatch.setattr("papyrus_content.user_auth_mode.user_auth_requested", lambda: True)
    assert isinstance(cli._topic_store(PRINCIPAL), DoorStore)
    monkeypatch.setattr("papyrus_content.user_auth_mode.user_auth_requested", lambda: False)
    assert type(cli._topic_store(PRINCIPAL)) is topic_runs.Store   # the operator's AWS credentials write directly
