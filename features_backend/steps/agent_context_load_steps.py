"""Every agent's run starts from the standard context pack and the site's instructions (features_backend/agents/agent-context-load.feature).

The loader, the pack, the guideline store, the instructions kind and the runner are the real code; the newsroom's data is the in-memory store of the context pack specs
(newsroom_context_pack_steps.py) and the run's records are those of the runner's own tests.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

STEPS = Path(__file__).resolve().parent
for entry in (STEPS, STEPS.parents[1] / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import newsroom_context_pack_steps as pack_steps  # noqa: E402
import test_procedure_runner as runner_tests  # noqa: E402
from papyrus_content import agent_context, model_attachments, newsroom_context_pack as pack_module, procedure_runner as pr  # noqa: E402
from papyrus_content.agent_definitions.definition import core_definition  # noqa: E402
from papyrus_content.agent_policy import PolicyState, RunDecision  # noqa: E402
from papyrus_content.agent_policy.run_gate import registered_definition  # noqa: E402
from papyrus_content.guidelines import GuidelineError  # noqa: E402

SECTION = pack_steps.SECTION_ID
TEXT = "Name the Story before the link"
CHANNEL = {"schemaVersion": 1, "rules": ["CHANNEL-RULE keep it plain"]}
FIELD_VALUES = {"mustNever": ["Announce an unrated Story"], "removes": ["Never: announce an unrated Story"], "replaces": ["Never: announce an unrated Story"], "base": []}


def definition_for(agent):
    data = core_definition(agent)
    return {"id": agent, "version": 1, "digest": "sha256:" + "ab" * 32, "data": data}


def load(context, agent, **kwargs):
    registered = definition_for(agent)
    with mock.patch.object(pack_module, "graphql_endpoint", return_value=pack_steps.ENDPOINT):
        return agent_context.load(context.store, registered["data"], version=registered["version"], digest=registered["digest"], **kwargs)


@given('the site has saved its writing guidelines, its channel rules and the instructions "{text}" for the agent "{agent}"')
def saved(context, text, agent):
    pack_steps.save_guidelines(context, "writing", pack_steps.SITE_WRITING)
    pack_steps.save_guidelines(context, "announcement", CHANNEL)
    pack_steps.save_guidelines(context, "agent-additions", {"schemaVersion": 1, "additions": {agent: [text]}})


@when('the core agents "{first}" and "{second}" load their context for the section "{section}"')
def two_agents(context, first, second, section):
    context.loaded = {agent: load(context, agent, section_id=SECTION) for agent in (first, second)}


@when('the core agent "{agent}" loads its context for the section "{section}"')
def one_agent(context, agent, section):
    context.agent = agent
    context.context = load(context, agent, section_id=SECTION)


@when('the core agent "{agent}" loads its context for a wake about the Story "{story}"')
def for_story(context, agent, story):
    registered = definition_for(agent)
    with mock.patch.object(pack_module, "graphql_endpoint", return_value=pack_steps.ENDPOINT):
        context.agent = agent
        context.context = agent_context.load_for_run(context.store, {"trigger": {"story": story}}, RunDecision(True, "x", "observe", 1, definition=registered))


@when('the core agent "{agent}" loads its context for a wake that names no Story')
def for_no_story(context, agent):
    registered = definition_for(agent)
    with mock.patch.object(pack_module, "graphql_endpoint", return_value=pack_steps.ENDPOINT):
        context.agent = agent
        context.context = agent_context.load_for_run(context.store, {"trigger": {}}, RunDecision(True, "x", "observe", 1, definition=registered))


@then("both were given the same pack, with the same hash")
def same_pack(context):
    first, second = context.loaded.values()
    assert first.pack["contextHash"] == second.pack["contextHash"], (first.pack["contextHash"], second.pack["contextHash"])
    assert first.pack["system"] == second.pack["system"] and first.user == second.user
    assert first.base != second.base, "the two agents' rules are their own"


@then("the pack's layers are the writing guidelines, the image style, the channel rules, the section's concepts and what the section and the publication recently published and had accepted")
def layers(context):
    for loaded in context.loaded.values():
        assert [layer["name"] for layer in loaded.pack["layers"]] == ["writing_guidelines", "visual_style", "channel_guidelines", "section_concepts", "concept_references", "desk_published",
                                                                      "desk_references", "publication_published", "publication_references"], loaded.pack["layers"]


@then('the context is for the section "{section}"')
def for_section(context, section):
    assert context.context.section.endswith("law-policy") and context.context.record()["section"] == context.context.section


@then("the context is for the publication and holds no section layers")
def for_publication(context):
    held = {layer["name"]: layer for layer in context.context.pack["layers"]}
    assert context.context.section is None
    for name in ("section_concepts", "concept_references", "desk_published", "desk_references"):
        assert not held[name]["entries"], name
    assert held["writing_guidelines"]["entries"], "the publication's guidelines still apply"


def named(context, layer):
    return [item for item in context.context.record()["loaded"] if item.get("layer") == layer]


@then("the context names the writing guidelines at version {number:d} with their content hash")
def names_writing(context, number):
    found = named(context, "writing_guidelines")
    assert found and all(item["versionNumber"] == number and item["contentHash"].startswith("sha256:") and item["slug"] for item in found), found


@then("the context names the channel rules at version {number:d} with their content hash")
def names_channel(context, number):
    found = named(context, "channel_guidelines")
    assert len(found) == 1 and found[0]["versionNumber"] == number and found[0]["contentHash"].startswith("sha256:"), found


@then("the context names the site's instructions for agents at version {number:d} with their content hash")
def names_instructions(context, number):
    found = [item for item in context.context.record()["loaded"] if item.get("source") == "site"]
    assert len(found) == 1 and found[0]["versionNumber"] == number and found[0]["contentHash"].startswith("sha256:") and found[0]["count"] == 1, found


@then('the context names the definition of "{agent}" with its version and digest')
def names_definition(context, agent):
    found = [item for item in context.context.record()["loaded"] if item.get("source") == "definition"]
    assert found == [{"kind": "instructions", "source": "definition", "id": agent, "version": 1, "digest": "sha256:" + "ab" * 32}], found


@then("the record of the context holds no guideline or instruction text")
def no_text(context):
    text = json.dumps(context.context.record())
    for marker in (TEXT, "CHANNEL-RULE", "VOICE-HOUSE", "RULE-NO-HYPE", "PROSE-WRITE-PLAINLY", "PUBLICATION-POLICY"):
        assert marker not in text, marker


@then("the agent's rules are the definition's must-never lines, then its instructions")
def rules(context):
    data = core_definition(context.agent)
    expected = [f"- Never: {rule}" for rule in data["template"]["mustNever"]] + [f"- {item}" for item in data.get("instructions") or []]
    assert context.context.base == expected and expected


@then('the system text shows the rules before the site\'s instruction "{text}"')
def order(context, text):
    system = context.context.system
    last_rule = context.context.base[-1]
    assert system.index(context.context.base[0]) < system.index(last_rule) < system.index(f"- {text}"), system[-1200:]
    assert system.index("Your rules.") < system.index("The site's instructions for you, added after those rules:")


@then("the site's instruction is not among the rules")
def not_a_rule(context):
    assert TEXT not in " ".join(context.context.base) and context.context.additions == [TEXT]


@then("the context names no instruction text from the site")
def no_site_text(context):
    assert context.context.additions == [] and "The site's instructions for you" not in context.context.system


@when('the site saves agent instructions that carry the field "{field}"')
def save_with_field(context, field):
    context.refusal = None
    try:
        pack_steps.save_guidelines(context, "agent-additions", {"schemaVersion": 1, "additions": {"announce": [TEXT]}, field: FIELD_VALUES[field]})
    except GuidelineError as error:
        context.refusal = error


@when('the site saves agent instructions for the agent "{agent}" with the text "{text}"')
def save_for_agent(context, agent, text):
    context.refusal = None
    try:
        pack_steps.save_guidelines(context, "agent-additions", {"schemaVersion": 1, "additions": {agent: [text]}})
    except GuidelineError as error:
        context.refusal = error


@when('the site saves agent instructions for the agent "{agent}" with no text')
def save_no_text(context, agent):
    context.refusal = None
    try:
        pack_steps.save_guidelines(context, "agent-additions", {"schemaVersion": 1, "additions": {agent: []}})
    except GuidelineError as error:
        context.refusal = error


@then('the instructions save is refused with the code "{code}"')
def refused_code(context, code):
    assert context.refusal is not None, "the save went through"
    assert any(problem["code"] == code for problem in context.refusal.details["problems"]), (context.refusal.code, context.refusal.details)


@then("the instructions save is refused naming the agent")
def refused_naming(context):
    assert context.refusal is not None and context.refusal.code == "invalid_input" and any(problem["path"] == "additions" for problem in context.refusal.details["problems"]), context.refusal


@then("the site's instructions for agents stay at version {number:d}")
def still_version(context, number):
    from papyrus_content.guidelines.agent_additions import site_additions

    found = site_additions(context.store, "announce", pack_module.guidelines_store(context.store))
    assert found["reference"]["versionNumber"] == number and found["instructions"] == [TEXT]


# --- the runner -----------------------------------------------------------------------------------------------------------------------

class Gate:
    def __init__(self, definition):
        self.definition = definition

    def decide(self, request):
        return RunDecision(True, "announce", "observe", 3, state=PolicyState(3, {"schemaVersion": 1, "site": {}, "agents": {"announce": {"rung": "observe"}}}), definition=self.definition)


def take(context, definition):
    original = model_attachments.download_attachment_buffer
    model_attachments.download_attachment_buffer = lambda client, entry, **_: entry["body"]
    context.add_cleanup(setattr, model_attachments, "download_attachment_buffer", original)
    context.client = runner_tests.NewsroomClient()
    context.executed, context.file_text = [], None
    context.run_error = None

    def execute(workdir, source_path, inputs, *, timeout_seconds, environment):
        context.executed.append(inputs)
        path = environment.get(agent_context.CONTEXT_FILE_KEY)
        context.file_text = Path(path).read_text(encoding="utf-8") if path else None
        return {"success": True, "output": {"title": "x"}, "seconds": 1}

    request = {**runner_tests.REQUEST, "trigger": {"kind": "event", "automationId": "announce", "story": "story-1"}}
    try:
        with tempfile.TemporaryDirectory() as root, mock.patch.object(pack_module, "graphql_endpoint", return_value=pack_steps.ENDPOINT):
            context.result = pr.run_procedure_request(request, policy=Gate(definition), client=context.client, execute=execute, seconds_available=900, environment={}, workroot=Path(root),
                                                      load_context=lambda req, decision: agent_context.load_for_run(context.store, req, decision))
    except pr.ProcedureNotRunnable as error:
        context.run_error, context.result = error, None


@when('an agent\'s run for the core agent "{agent}" is taken by the runner')
def run_agent(context, agent):
    take(context, definition_for(agent))


@when("an agent's run is taken by the runner for an automation with no registered definition")
def run_no_definition(context):
    take(context, registered_definition({"definition": None}))


@then("the agent run is completed")
def completed(context):
    assert context.run_error is None and context.result["runStatus"] == "completed", (context.run_error, context.result)


@then("the agent run record's output names the context it read")
def record_names(context):
    stored = context.client.stored_body(context.result["runId"])["output"]
    held = stored["context"]
    assert stored["title"] == "x" and held["agent"] == "announce" and held["section"].endswith("law-policy") and held["hash"].startswith("sha256:"), stored
    assert any(item.get("layer") == "writing_guidelines" and item["versionNumber"] == 1 for item in held["loaded"]), held["loaded"]
    assert any(item.get("source") == "site" and item["versionNumber"] == 1 for item in held["loaded"]), held["loaded"]
    assert TEXT not in json.dumps(stored)


@then("the agent procedure was given the context in a file it can read")
def file_given(context):
    given_context = json.loads(context.file_text)
    assert TEXT in given_context["system"] and given_context["record"]["hash"].startswith("sha256:"), given_context["system"][-300:]


@then('the agent run is failed with the reason "{reason}"')
def failed_reason(context, reason):
    updates = context.client.updates
    assert context.run_error is not None and updates and updates[-1]["runStatus"] == "failed" and updates[-1]["outcomeReason"] == reason, (context.run_error, updates)


@then("the agent procedure was not run")
def not_run(context):
    assert context.executed == []
