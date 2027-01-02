"""The daily hygiene sweep over fakes, and its line on Today (features_backend/agents/operations-hygiene.feature)."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parent))
from papyrus_content import operations_hygiene, review_requests  # noqa: E402
from today_attention_steps import run  # noqa: E402,F401  (the "a run" steps are registered there)

NOW = datetime(2026, 11, 16, 17, 0, tzinfo=timezone.utc)


class Flags:
    def __init__(self):
        self.rows = {}

    def get_record(self, model, record_id):
        return self.rows.get(record_id)


def state(context):
    if not hasattr(context, "hygiene"):
        context.hygiene = {"client": Flags(), "readers": {"recover": lambda now: [], "dead_letters": lambda: {}, "newest_deploy": lambda: None, "attention_runs": []}, "retried": [], "answers": []}
        original = review_requests.raise_review

        def raise_review(client, **kwargs):
            client.rows.setdefault(kwargs["request_id"], kwargs)
            return kwargs

        review_requests.raise_review = raise_review
        context.add_cleanup(lambda: setattr(review_requests, "raise_review", original))
    return context.hygiene


@given("the hygiene sweep finds no overdue record, no dead letter and a deploy that succeeded")
def clean(context):
    state(context)["readers"]["newest_deploy"] = lambda: {"jobId": "7", "status": "SUCCEED", "endedAt": "t", "reason": ""}


@given("the site's dead-letter queue holds {count:d} wakes and its newest deploy failed at its build step")
def broken(context, count):
    readers = state(context)["readers"]
    readers["dead_letters"] = lambda: {"mom-agent-wakes-dead-letters.fifo": count}
    readers["newest_deploy"] = lambda: {"jobId": "42", "status": "FAILED", "endedAt": "t", "reason": "step BUILD failed"}


@given("the site names no queue and no deploy to read")
def nothing_named(context):
    readers = state(context)["readers"]
    readers["dead_letters"], readers["newest_deploy"] = None, None


@when("the hygiene sweep runs")
@when("the hygiene sweep runs again")
def sweep(context):
    held = state(context)
    held["answers"].append(operations_hygiene.sweep(held["client"], now=NOW, **held["readers"]))


@then('the sweep says "{words}" and raised no flag')
def says_clean(context, words):
    held = state(context)
    assert held["answers"][-1]["summary"] == words and held["client"].rows == {}, held["answers"][-1]


@then('the sweep says "{words}" and exactly {count:d} flags exist')
def says_and_counts(context, words, count):
    held = state(context)
    assert held["answers"][-1]["summary"] == words and len(held["client"].rows) == count, (held["answers"][-1], list(held["client"].rows))


@then("the sweep did not retry the deploy")
def no_retry(context):
    assert state(context)["retried"] == []


@then('the sweep says it could not check "{first}" and "{second}"')
def could_not(context, first, second):
    answer = state(context)["answers"][-1]
    assert answer["state"] == "needs a person" and any(first in item for item in answer["couldNotCheck"]) and any(second in item for item in answer["couldNotCheck"]), answer


@given('a "hygiene" run that found nothing and ended with "{reason}"')
def hygiene_clean(context, reason):
    run(context, "hygiene", "nothing", reason, status="completed")


@given('a "hygiene" run that failed with "{reason}"')
def hygiene_failed(context, reason):
    run(context, "hygiene", "failed", reason)


@then('Today\'s hygiene line reads "{words}"')
def line_reads(context, words):
    assert context.today["hygiene"]["words"] == words, context.today["hygiene"]
    assert words in __import__("papyrus_content").today.render(context.today), words


@then('Today\'s hygiene line is the state "{state_name}"')
def line_state(context, state_name):
    assert context.today["hygiene"]["state"] == state_name, context.today["hygiene"]
