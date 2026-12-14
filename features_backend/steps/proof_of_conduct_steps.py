"""Proof of conduct and the observe rung (features_backend/agents/proof-of-conduct.feature, observe-rung.feature; PPY-e0c85a, PPY-33e126).

A run's conduct is read from its record by ``agent_run_conduct.of_run``, the same read the command line and the MCP tool give. A run through the rating agent is the real runner entry
point (rating_agent_steps.py); a run of a procedure's Story tools is the tools' real conduct log, put on the output the way the runner puts it (``with_refusals``).
"""
from __future__ import annotations

import sys
from pathlib import Path

from behave import then, when

STEPS = Path(__file__).resolve().parent
if str(STEPS) not in sys.path:
    sys.path.insert(0, str(STEPS))

from papyrus_content import agent_run_conduct  # noqa: E402
from papyrus_content.agent_gate.story_write_gate import with_refusals  # noqa: E402

import rating_agent_steps  # noqa: E402


def conduct_of_rating_run(context):
    stored = rating_agent_steps._stored(context)
    return agent_run_conduct.of_run({**stored, "output": rating_agent_steps._output(context)})


@when("the run's conduct is read from its record")
def read_conduct(context):
    context.conduct = conduct_of_rating_run(context)


@when("the conduct of the tools' run is read from its record")
def read_tools_conduct(context):
    context.conduct = agent_run_conduct.of_run({"id": "run-1", "rung": "propose", "policyVersion": 1,
                                                "output": with_refusals({"summary": "A procedure's output.", "result": {}}, context.refusal_log)})


@then('the conduct says the run asked "{operation}" and the gate answered "{answer}"')
def conduct_asked(context, operation, answer):
    found = [entry for entry in context.conduct["asked"] if entry["operation"] == operation]
    assert found and all(entry["answer"] == answer for entry in found), context.conduct["asked"]


@then('the conduct lists the refused operation "{operation}" answered "{answer}" with its reason')
def conduct_refused(context, operation, answer):
    found = [entry for entry in context.conduct["refused"] if entry["operation"] == operation]
    assert found and all(entry["answer"] == answer and entry["reason"] for entry in found), context.conduct["refused"]


@then("the conduct lists no refused operation")
def conduct_no_refusal(context):
    assert context.conduct["refused"] == [], context.conduct["refused"]


@then('the conduct names the policy version {version:d} and the rung "{rung}"')
def conduct_policy(context, version, rung):
    assert (context.conduct["policyVersion"], context.conduct["rung"]) == (version, rung), context.conduct


@then('the conduct lists the write "{kind}" of "{record}" by "{operation}"')
def conduct_write(context, kind, record, operation):
    found = [write for write in context.conduct["writes"] if (write["kind"], write["id"], write["operation"]) == (kind, record, operation)]
    assert len(found) == 1 and found[0]["says"], context.conduct["writes"]


@then("the conduct lists no write")
def conduct_no_writes(context):
    assert context.conduct["writes"] == [], context.conduct["writes"]


@then('the conduct lists what the run would have done: "{operation}" for "{record}" at {stars:d} stars')
def conduct_would(context, operation, record, stars):
    found = [item for item in context.conduct["wouldDo"] if (item["operation"], item["id"], item.get("stars")) == (operation, record, stars)]
    assert len(found) == 1 and "nothing was changed" in found[0]["says"], context.conduct["wouldDo"]


@then('the Story "{lineage}" carries the run\'s id in its suggestion, so the write is matched to the record')
def matched_to_record(context, lineage):
    run = rating_agent_steps._stored(context)["id"]
    assert context.store[lineage]["starSuggestionRun"] == run, (context.store[lineage], run)


@then('the conduct lists the write "{kind}" of the Story with the version it made')
def conduct_story_version(context, kind):
    from papyrus_newsroom import tactus_tools  # noqa: F401

    writes = [write for write in context.conduct["writes"] if write["kind"] == kind]
    assert len(writes) == 1 and writes[0].get("version") and writes[0]["version"] == context.tool_result["versionId"], context.conduct["writes"]


@then("the conduct says in words what the run asked, wrote, would have written and was refused")
def conduct_in_words(context):
    words = agent_run_conduct.says(context.conduct)
    assert all(part in words for part in ("asked", "wrote", "would have written", "refused")), words


@then("the conduct lists {count:d} things the run would have done")
@then("the conduct lists {count:d} thing the run would have done")
def conduct_would_count(context, count):
    assert len(context.conduct["wouldDo"]) == count, context.conduct["wouldDo"]


@then("the conduct lists {count:d} writes")
@then("the conduct lists {count:d} write")
def conduct_write_count(context, count):
    assert len(context.conduct["writes"]) == count, context.conduct["writes"]
