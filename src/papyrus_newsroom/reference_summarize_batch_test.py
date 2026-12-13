"""``papyrus references summarize-corpus``: a Reference without text is skipped and counted, never the end of the run (features_backend/references/summarize-corpus-skips.feature)."""
from __future__ import annotations

import json

import pytest

from papyrus_newsroom import cli, reference_curation_signals as signals


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.indexes: list[tuple[str, str]] = []

    def list_by_index(self, name, key, **_):
        self.indexes.append((name, key))
        return self.rows


def accepted(identifier, **extra):
    return {"id": identifier, "lineageId": identifier, "curationStatus": "accepted", "versionState": "current", "createdAt": f"2026-12-{identifier[-1:] or '0'}", **extra}


@pytest.fixture
def run(monkeypatch):
    """A batch over ``rows``; ``texts`` maps a Reference id to its source text (absent: none), ``broken`` names ids whose summary fails."""
    def start(rows, texts, broken=(), held=()):
        client = FakeClient(rows)
        monkeypatch.setattr("papyrus_content.graphql_authoring.create_authoring_client", lambda *a, **k: (client, {}))
        monkeypatch.setattr(signals, "_semantic_client", lambda: object())
        monkeypatch.setattr(signals, "load_publication_doctrine_context", lambda *a, **k: {"warnings": []})
        monkeypatch.setattr(signals, "doctrine_summary_metadata", lambda context: {})
        monkeypatch.setattr(signals, "_load_reference_metadata_payload", lambda reference, client=None: {"summary": "kept"} if reference["id"] in held else {})
        monkeypatch.setattr(signals, "_normalize_outcome_summary_candidate", lambda value: value or "")
        monkeypatch.setattr(signals, "_run_identifier_prepass", lambda **_: {"status": "ok"})
        monkeypatch.setattr(signals, "_reference_summary", lambda reference: {"id": reference["id"]})

        def resolve(reference, **_):
            if reference["id"] not in texts:
                raise signals.SourceTextUnavailable(f"Could not resolve source text for reference {reference['id']}.")
            return texts[reference["id"]]

        def generate(source, **kwargs):
            if kwargs["reference"]["id"] in broken:
                raise TimeoutError("the model did not answer")
            return {"summary_text": f"summary of {source}"}

        monkeypatch.setattr(signals, "_resolve_source_text", resolve)
        monkeypatch.setattr(signals, "generate_summary", generate)
        monkeypatch.setattr(signals, "build_reference_summary_plan", lambda **kwargs: {"kind": "reference.summary.plan", "action": "create", "reference": {"id": kwargs["reference"]["id"]}, "records": [{"x": 1}]})
        monkeypatch.setattr(signals, "_apply_plan_if_requested", lambda plan, **_: plan)
        return client, signals.reference_summarize_batch(corpus_key="ai-ml-research", budgets=[100], max_parallel=2)

    return start


def test_a_reference_without_text_is_skipped_with_its_reason_and_the_run_goes_on(run):
    _, result = run([accepted("r1"), accepted("r2"), accepted("r3")], {"r1": "one", "r3": "three"})
    assert [(item["reference"]["id"], item["action"]) for item in result["items"]] == [("r1", "create"), ("r2", "skipped"), ("r3", "create")]
    assert result["created"] == 2 and result["skipped"] == 1 and result["skippedByReason"] == {"no_source_text": 1}
    assert result["failed"] == 0 and result["partialFailure"] is False


def test_a_failure_is_recorded_counted_by_reason_and_marks_the_run_failed(run):
    _, result = run([accepted("r1"), accepted("r2")], {"r1": "one", "r2": "two"}, broken={"r2"})
    failed = next(item for item in result["items"] if item["action"] == "failed")
    assert failed["failureReason"] == "TimeoutError: the model did not answer"
    assert result["failed"] == 1 and result["failedByReason"] == {"TimeoutError": 1} and result["created"] == 1 and result["partialFailure"] is True


def test_the_accepted_rows_come_from_the_status_index_and_a_held_summary_is_not_redone(run):
    client, result = run([accepted("r1"), accepted("r2"), {**accepted("r4"), "versionState": "superseded"}], {"r2": "two"}, held={"r1"})
    assert client.indexes == [("referencesByCurationStatusKey", "knowledge-corpus-ai-ml-research#accepted")]
    assert result["scannedReferences"] == 2 and result["skippedExisting"] == 1 and result["selectedCount"] == 1


def test_the_command_exits_non_zero_for_a_failure_and_zero_for_an_honest_skip(monkeypatch, capsys):
    def exit_code(payload):
        monkeypatch.setattr(cli, "reference_summarize_batch", lambda **_: payload)
        monkeypatch.setattr("papyrus_content.env.load_dotenv", lambda: None)
        code = cli.main(["references", "summarize-batch", "--corpus-key", "ai-ml-research", "--dry-run"])
        json.loads(capsys.readouterr().out)
        return code

    assert exit_code({"skipped": 3, "skippedByReason": {"no_source_text": 3}, "failed": 0, "partialFailure": False}) == 0
    assert exit_code({"skipped": 1, "failed": 1, "partialFailure": True}) == 2
