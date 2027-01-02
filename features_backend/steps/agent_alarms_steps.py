"""The agents' alarms (features_backend/agents/agent-alarms.feature, PPY-45ef76).

The templates are synthesised by scripts/test-agent-alarms.ts, which asserts their shape and prints one summary line this reads; the unknown-run check runs over an in-memory
attention index; the runbook lines are the ones the operator catalog holds, read as data.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml
from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from papyrus_content import agent_alarms  # noqa: E402
from papyrus_content.run_attention import attention_key  # noqa: E402

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
SITE = "machines"


class AttentionIndex:
    """The site's sparse attention index: it answers the one key query and nothing else."""

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.queries: list[tuple[str, str]] = []

    def list_by_index(self, name, key, **_):
        self.queries.append((name, key))
        return [dict(row) for row in self.rows if row["attentionKey"] == key]

    def __getattr__(self, name):
        raise AssertionError(f"the health check called {name}; it may only read the attention index by its key")


def _synthesis(context):
    if getattr(context, "templates", None) is None:
        done = subprocess.run(["npx", "tsx", str(ROOT / "scripts" / "test-agent-alarms.ts")], cwd=ROOT, capture_output=True, text=True, timeout=300)
        assert done.returncode == 0, done.stderr[-2000:] + done.stdout[-2000:]
        line = next(line for line in done.stdout.splitlines() if line.startswith("agent-alarms "))
        context.templates = json.loads(line.removeprefix("agent-alarms "))
    return context.templates


def _alarms(context, construct):
    found = [alarm for alarm in _synthesis(context) if alarm["construct"] == construct]
    assert found, f"no {construct} in the synthesised stack"
    return found


@given("the agent stack's synthesised alarms")
def synthesised(context):
    context.templates = None
    _synthesis(context)


@then('the alarm "{construct}" watches "{metric}" in "{namespace}" and fires at {threshold:d} or more')
def watches(context, construct, metric, namespace, threshold):
    for alarm in _alarms(context, construct):
        assert (alarm["metric"], alarm["namespace"], alarm["threshold"]) == (metric, namespace, threshold), alarm


@then('every synthesised "{construct}" watches the iterator age at {seconds:d} seconds or more')
def feed_lag(context, construct, seconds):
    found = _alarms(context, construct)
    assert len(found) == 2, "the Item feed and the change feeds each have one"
    for alarm in found:
        assert (alarm["namespace"], alarm["metric"], alarm["statistic"], alarm["threshold"]) == ("AWS/Lambda", "IteratorAge", "Maximum", seconds * 1000), alarm


@then("no synthesised agent alarm has an action, so the operator listener is the only one who hears it")
def no_actions(context):
    assert [alarm for alarm in _synthesis(context) if alarm["actions"]] == []


@then('the operator catalog holds the runbook line of "{construct}" for the site\'s own alarm name')
def catalog_line(context, construct):
    catalog = yaml.safe_load((ROOT / "infra/monitoring/alarm-catalog.yaml").read_text())["alarms"]
    name = f"amplify-d1abc-main-branch-1a2b3c-agents0A1B2C3D-XYZ-agenthealth{construct}1234ABCD-Q1w2E3r4"
    entry = next((e for e in catalog if re.match(e["pattern"], name)), None)
    assert entry is not None and construct in entry["pattern"], f"no catalog entry for {construct}"
    assert re.match(entry["pattern"], name).group("site") == "d1abc"
    line = agent_alarms.BY_CONSTRUCT[construct]
    assert (entry["what"], entry["impact"], entry["next"]) == (line.what, line.impact, line.next), "the catalog says what the runbook list says"
    assert entry["what"] and entry["impact"] and entry["next"]


@then("every alarm in the runbook list is in the synthesised stack and every synthesised alarm is in the runbook list")
def list_and_stack(context):
    assert sorted({alarm["construct"] for alarm in _synthesis(context)}) == sorted(agent_alarms.BY_CONSTRUCT), (sorted({alarm["construct"] for alarm in _synthesis(context)}), sorted(agent_alarms.BY_CONSTRUCT))


@then("the runbook line of every agent alarm names a command or a place to look")
def lines_are_actionable(context):
    for alarm in agent_alarms.ALARMS:
        assert any(place in alarm.next for place in ("`", "Today", "newsroom", "log group", "dead-letter queue")), alarm.construct


@then('a failed run whose error is "{error_text}" prints the metric "{metric}" for its site')
def failed_run_prints_credit_metric(context, error_text, metric):
    from papyrus_content import procedure_runner

    printed_lines = _printed_by(lambda: procedure_runner.print_model_credit_refusal(error_text, {"publicationId": SITE}, "run-out-of-credit"))
    assert len(printed_lines) == 1, printed_lines
    printed = json.loads(printed_lines[0])
    assert printed[metric] == 1 and printed["Site"] == SITE and (printed.get("modelCreditRefused") or printed["modelKeyRefused"])["runId"] == "run-out-of-credit", printed
    assert [named["Name"] for named in printed["_aws"]["CloudWatchMetrics"][0]["Metrics"]] == [metric]


@then('a failed run whose error is "{error_text}" prints no credit metric')
def failed_run_prints_no_credit_metric(context, error_text):
    from papyrus_content import procedure_runner

    assert _printed_by(lambda: procedure_runner.print_model_credit_refusal(error_text, {"publicationId": SITE}, "run-other-failure")) == []


def _printed_by(action):
    import contextlib
    import io

    captured_output = io.StringIO()
    with contextlib.redirect_stdout(captured_output):
        action()
    return [line for line in captured_output.getvalue().splitlines() if line]


# --- the unknown-run check ------------------------------------------------------------------------------------------------------------------------


@given("a site whose attention index is empty")
def empty_index(context):
    context.index = AttentionIndex()


@given('the attention index holds a run "{run}" that is {outcome} and has needed attention for {minutes:d} minutes')
def holds(context, run, outcome, minutes):
    from datetime import timedelta

    context.index.rows.append({"id": run, "outcome": outcome, "attentionKey": attention_key(),
                               "dueAt": (NOW - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")})


@when("the agents' health check runs")
def health_check(context):
    context.result = agent_alarms.check(context.index, NOW)
    context.line = json.loads(agent_alarms.unknown_run_line(SITE, context.result))


@then("the oldest unknown run has waited {minutes:d} minutes")
def oldest(context, minutes):
    assert context.result["oldestMinutes"] == minutes, context.result


@then("the health metric line reports {minutes:d} minutes for the site")
def metric_line(context, minutes):
    directive = context.line["_aws"]["CloudWatchMetrics"][0]
    assert directive["Namespace"] == "Papyrus/Agents" and directive["Dimensions"] == [["Site"]] and directive["Metrics"] == [{"Name": "UnknownRunMinutes", "Unit": "None"}], directive
    assert context.line["Site"] == SITE and context.line["UnknownRunMinutes"] == minutes, context.line


@then("that is at or above the unknown-run alarm's threshold of {threshold:d} minutes")
def at_or_above(context, threshold):
    assert agent_alarms.UNKNOWN_RUN_THRESHOLD_MINUTES == threshold
    assert context.result["oldestMinutes"] >= threshold


@then("that is below the unknown-run alarm's threshold, so the run's second delivery may still settle it")
def below(context):
    assert context.result["oldestMinutes"] < agent_alarms.UNKNOWN_RUN_THRESHOLD_MINUTES, context.result


@then('the health metric line names the run "{run}" and no text')
def names_run(context, run):
    assert [entry["id"] for entry in context.line["agentHealth"]["runs"]] == [run]
    assert set(context.line["agentHealth"]["runs"][0]) == {"id", "since"}


@then("the index was read once, by its key")
def read_once(context):
    assert context.index.queries == [("procedureRunsByAttention", attention_key())], context.index.queries


@then("a run that reads a model key stored {age:d} days ago prints an age of {printed_age:d} days with {days_left:d} days left")
def run_prints_model_key_age(context, age, printed_age, days_left):
    from datetime import datetime, timedelta, timezone

    from papyrus_content import procedure_runner

    printed_lines = _printed_by(lambda: procedure_runner.print_model_key_age(datetime.now(timezone.utc) - timedelta(days=age, minutes=5), {"publicationId": SITE}))
    assert len(printed_lines) == 1, printed_lines
    printed = json.loads(printed_lines[0])
    assert printed["ModelKeyAgeDays"] == printed_age and printed["modelKeyAge"] == {"days": printed_age, "daysLeft": days_left} and printed["Site"] == SITE, printed
