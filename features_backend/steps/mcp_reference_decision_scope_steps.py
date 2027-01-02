import subprocess
from pathlib import Path

from behave import given, then

ROOT = Path(__file__).resolve().parents[2]
MARKERS = {
    "a tenant-scoped backend without the declaration refused the decision": "a tenant-scoped backend without the declaration refuses",
    "a Reference stamped for another tenant was refused and left unchanged": "a Reference stamped for another tenant is refused",
    "the decision committed conditioned on the backend's tenant": "a declared tenant-scoped backend decides its own Reference under its tenant",
    "a star rating from an agent was guarded like a decision and accepted a pending Reference": "a star rating from an agent is guarded like a decision and accepts a pending Reference",
    "a star rating was scoped to the backend's tenant": "a star rating is scoped to the backend's tenant",
    "the command line session was refused on the agent Reference decision and rating routes and the hosted agent client was not": "the CLI session cannot use the agent Reference routes",
    "a version written before the decision refused it and left the row unchanged": "a version written before the decision refuses it and leaves the row unchanged",
    "a version written after the decision was reported as stale": "a version written after the decision is reported as stale",
}


@given("the Reference decision handler is run against fixture backends")
def run_handler(context):
    # scripts/test-reference-review-api.ts runs the real category-action handler against a fixture table and prints one "agent-guard:" line
    # for each behaviour it has asserted; it exits non-zero when any assertion fails.
    done = subprocess.run(["npx", "tsx", "scripts/test-reference-review-api.ts"], cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    context.guard_lines = [line.removeprefix("agent-guard: ") for line in done.stdout.splitlines() if line.startswith("agent-guard: ")]


def _then(sentence):
    @then(sentence)
    def check(context):
        assert MARKERS[sentence] in context.guard_lines, context.guard_lines
    return check


for _sentence in MARKERS:
    _then(_sentence)
