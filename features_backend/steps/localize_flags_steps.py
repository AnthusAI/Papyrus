"""features_backend/translation/localize-flags-closed.feature: the flags of held translations are closed by one migration."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import review_requests  # noqa: E402
from papyrus_content.localize import legacy_flags  # noqa: E402
from procedures.newsroom.tests.fake_client import FakeAuthoringClient  # noqa: E402

NOW = "2026-11-30T10:00:00Z"


class Store:
    def __init__(self):
        self.objects = {}

    def get(self, key):
        return self.objects.get(key)

    def put(self, key, body):
        self.objects[key] = body


def _flag(context, request_id, subject, raised_by="papyrus.story.localize"):
    review_requests.raise_review(context.client, subject={"type": "story", "id": subject}, mode="flag", reason="The translation is held: faithfulness: numbers",
                                 raised_by=raised_by, request_id=request_id)


@given("a site whose store has no migration marker")
def step_site(context):
    context.client, context.store, context.flags = FakeAuthoringClient(), Store(), []


@given('an older release held translations and left these flag review requests open: three on "{first}", one on "{second}" and one on "{third}"')
def step_flags(context, first, second, third):
    for number in range(3):
        _flag(context, f"localize-run{number}", first)
    _flag(context, "localize-import0", second, raised_by="papyrus.story.import-translation")
    _flag(context, "localize-run9", third)
    context.flags = ["localize-run0", "localize-run1", "localize-run2", "localize-import0", "localize-run9"]


@given("a budget flag and a flag raised by someone else are open too")
def step_others(context):
    _flag(context, "rr-budget-month-2026-11-01", "batch-1", raised_by="AI budget")
    _flag(context, "localize-lookalike", "story-d--es-419", raised_by="someone else")


@given('a person answered one of the flags on "{lineage}" with "{decision}"')
def step_answered(context, lineage, decision):
    review_requests.answer_review(context.client, "localize-run2", decision=decision, by="An Editor")


@when("the deploy runs the migration")
def step_migrate(context):
    context.result = legacy_flags.ensure_localize_flags_closed(context.client, context.store, now=lambda: NOW, echo=lambda line: None)


@when("a flag is raised afterwards and the deploy runs again")
def step_again(context):
    _flag(context, "localize-late", "story-late--es-419")
    context.second = legacy_flags.ensure_localize_flags_closed(context.client, context.store, now=lambda: NOW, echo=lambda line: None)


@when("the migration is previewed")
def step_preview(context):
    context.result = legacy_flags.close_all(context.client, dry_run=True, echo=lambda line: None)


def _state(context, request_id):
    return review_requests.get_review(context.client, request_id)["state"]


@then("the five flags of the translation procedure are withdrawn")
def step_withdrawn(context):
    assert [_state(context, flag) for flag in context.flags] == ["withdrawn"] * 5


@then("each says in its history that it was superseded because no translation is held any more")
def step_history(context):
    for flag in context.flags:
        history = json.dumps(review_requests.get_review(context.client, flag)["history"])
        assert "withdrawn" in history and "Superseded" in history and "no translation is held" in history, history


@then("the budget flag and the other person's flag are still open")
def step_untouched(context):
    assert _state(context, "rr-budget-month-2026-11-01") == "open" and _state(context, "localize-lookalike") == "open"


@then("the migration reports {count:d} closed")
def step_reports(context, count):
    assert context.result == {"localizeFlags": "closed", "count": count}, context.result


@then("that flag is still answered and {count:d} flags are withdrawn")
def step_answered_left(context, count):
    assert _state(context, "localize-run2") == "answered"
    assert len([flag for flag in context.flags if _state(context, flag) == "withdrawn"]) == count


@then('the second deploy reads the marker, closes nothing and reports "{words}"')
def step_marker(context, words):
    assert context.second == {"localizeFlags": words}, context.second


@then("the later flag is still open")
def step_late(context):
    assert _state(context, "localize-late") == "open"


@then("it names {count:d} flags and none is withdrawn")
def step_dry(context, count):
    assert len(context.result["closed"]) == count and context.result["localizeFlags"] == "found"
    assert all(_state(context, flag) == "open" for flag in context.flags)
