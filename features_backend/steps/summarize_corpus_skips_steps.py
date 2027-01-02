"""Summarising a corpus skips a Reference without text (features_backend/references/summarize-corpus-skips.feature)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_newsroom import cli, reference_curation_signals as signals  # noqa: E402


def held(context) -> SimpleNamespace:
    if not hasattr(context, "summarise"):
        context.summarise = SimpleNamespace(rows=[], texts={}, broken=set(), held=set(), indexes=[], result=None, exit_code=None)
    return context.summarise


def accepted(identifier: str) -> dict:
    return {"id": identifier, "lineageId": identifier, "curationStatus": "accepted", "versionState": "current", "createdAt": f"2026-12-0{identifier[-1]}"}


@given('an accepted corpus of three References where the second has no source text')
def _three_one_without_text(context):
    state = held(context)
    state.rows = [accepted("r1"), accepted("r2"), accepted("r3")]
    state.texts = {"r1": "one", "r3": "three"}


@given('an accepted corpus of two References where the model fails on the second')
def _two_one_fails(context):
    state = held(context)
    state.rows = [accepted("r1"), accepted("r2")]
    state.texts = {"r1": "one", "r2": "two"}
    state.broken = {"r2"}


@given('an accepted corpus of three References where the first already holds a summary')
def _three_one_held(context):
    state = held(context)
    state.rows = [accepted("r1"), accepted("r2"), accepted("r3")]
    state.texts = {"r2": "two", "r3": "three"}
    state.held = {"r1"}


@when("the corpus is summarised")
def _summarise(context):
    state = held(context)

    class Client:
        def list_by_index(self, name, key, **_):
            state.indexes.append((name, key))
            return state.rows

    def resolve(reference, **_):
        if reference["id"] not in state.texts:
            raise signals.SourceTextUnavailable(f"Could not resolve source text for reference {reference['id']}.")
        return state.texts[reference["id"]]

    def generate(source, **kwargs):
        if kwargs["reference"]["id"] in state.broken:
            raise TimeoutError("the model did not answer")
        return {"summary_text": f"summary of {source}"}

    patches = [
        mock.patch("papyrus_content.graphql_authoring.create_authoring_client", lambda *a, **k: (Client(), {})),
        mock.patch.object(signals, "_semantic_client", lambda: object()),
        mock.patch.object(signals, "load_publication_doctrine_context", lambda *a, **k: {"warnings": []}),
        mock.patch.object(signals, "doctrine_summary_metadata", lambda context: {}),
        mock.patch.object(signals, "_load_reference_metadata_payload", lambda reference, client=None: {"summary": "kept"} if reference["id"] in state.held else {}),
        mock.patch.object(signals, "_normalize_outcome_summary_candidate", lambda value: value or ""),
        mock.patch.object(signals, "_run_identifier_prepass", lambda **_: {"status": "ok"}),
        mock.patch.object(signals, "_reference_summary", lambda reference: {"id": reference["id"]}),
        mock.patch.object(signals, "_resolve_source_text", resolve),
        mock.patch.object(signals, "generate_summary", generate),
        mock.patch.object(signals, "build_reference_summary_plan", lambda **kwargs: {"kind": "reference.summary.plan", "action": "create", "reference": {"id": kwargs["reference"]["id"]}, "records": [{"x": 1}]}),
        mock.patch.object(signals, "_apply_plan_if_requested", lambda plan, **_: plan),
    ]
    for patch in patches:
        patch.start()
    try:
        state.result = signals.reference_summarize_batch(corpus_key="ai-ml-research", budgets=[100], max_parallel=2)
        with mock.patch.object(cli, "reference_summarize_batch", lambda **_: state.result), mock.patch("papyrus_content.env.load_dotenv", lambda: None), \
                mock.patch("sys.stdout"):
            state.exit_code = cli.main(["references", "summarize-batch", "--corpus-key", "ai-ml-research", "--dry-run"])
    finally:
        for patch in patches:
            patch.stop()


def _actions(state) -> dict:
    return {item["reference"]["id"]: item for item in state.result["items"]}


@then("the first and third are summarised")
def _first_third(context):
    actions = _actions(held(context))
    assert actions["r1"]["action"] == "create" and actions["r3"]["action"] == "create", actions


@then("the first is summarised")
def _first(context):
    assert _actions(held(context))["r1"]["action"] == "create"


@then('the second is reported as skipped with the reason "no_source_text"')
def _second_skipped(context):
    item = _actions(held(context))["r2"]
    assert item["action"] == "skipped" and item["reason"] == "no_source_text", item


@then("the answer counts one skip by reason and no failure")
def _counts(context):
    result = held(context).result
    assert result["skippedByReason"] == {"no_source_text": 1} and result["failed"] == 0 and not result["partialFailure"], result


@then("the second is reported as failed with the error")
def _second_failed(context):
    item = _actions(held(context))["r2"]
    assert item["action"] == "failed" and "the model did not answer" in item["failureReason"], item


@then("the command exits zero")
def _zero(context):
    assert held(context).exit_code == 0


@then("the command exits non-zero")
def _nonzero(context):
    assert held(context).exit_code not in (0, None)


@then("only the curation-status index of the accepted partition is read")
def _index_only(context):
    assert held(context).indexes == [("referencesByCurationStatusKey", "knowledge-corpus-ai-ml-research#accepted")], held(context).indexes


@then("the first is not summarised again")
def _first_not_again(context):
    actions = _actions(held(context))
    assert "r1" not in actions and held(context).result["skippedExisting"] == 1, actions
