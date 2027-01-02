"""The agent-facing text about the local gate (AGENTS.md, docs/ci-local-gate.md, docs/agent-briefs.md)."""
from pathlib import Path

from behave import when, then

ROOT = Path(__file__).resolve().parents[2]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


@when('an agent reads AGENTS.md')
def agents(context):
    context.agents = read("AGENTS.md")


@when('an agent reads docs/ci-local-gate.md')
def runbook(context):
    context.runbook = read("docs/ci-local-gate.md")


@when('an agent reads docs/agent-briefs.md')
def briefs(context):
    context.briefs = read("docs/agent-briefs.md")


@when('an agent reads AGENTS.md and the runbook')
def both(context):
    context.agents, context.runbook = read("AGENTS.md"), read("docs/ci-local-gate.md")


@then('it finds ts and python, who posts them, the command that shows the queue and the link to the runbook')
def finds(context):
    for text in ("`ts` and `python`", "`scripts/ci-worker`", "`scripts/ci-queue status`", "docs/ci-local-gate.md"):
        assert text in context.agents, text


@then('it finds how to start the worker, what happens when the machine sleeps, the break-glass steps and the fork rule')
def runbook_sections(context):
    for heading in ("## Start the worker on the current machine", "## What happens when the machine sleeps or goes away", "## Break-glass", "## Fork pull requests"):
        assert heading in context.runbook, heading


@then('it says never to post ts or python statuses by hand')
def brief_text(context):
    assert "never post `ts` or `python` statuses by hand" in context.briefs


@then('both say tests.yml is dispatch only and must not be re-enabled')
def dispatch_only(context):
    for text in (context.agents, context.runbook):
        assert "`workflow_dispatch` only" in text and "must not be re-enabled" in text
