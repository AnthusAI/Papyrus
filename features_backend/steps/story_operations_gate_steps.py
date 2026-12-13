"""The Story operations in the agent gate (features_backend/agents/story-operations-gate.feature). The tools are the real Tactus tools over an in-memory Story store."""
from __future__ import annotations

import inspect
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.agent_gate import run_context  # noqa: E402
from papyrus_content.agent_gate.story_write_gate import CONDUCT_LOG_KEY, StoryWriteRefused, refused_operations  # noqa: E402
from papyrus_content.images.operations import BY_NAME  # noqa: E402
from papyrus_newsroom import tactus_tools  # noqa: E402
from test_story_reporting import LINEAGE, client_with_one_story  # noqa: E402

TENANT = "alpha"


@given("a draft Story whose only version is saved")
def story_with_one_version(context):
    context.story_client = client_with_one_story()
    context.story_client.graphql = None
    context.refusal_log = Path(tempfile.mkdtemp(prefix="story-gate-")) / "refusals.jsonl"
    context.refused = None


def _save(context, environment, **extra):
    with mock.patch.dict("os.environ", environment, clear=False), mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(context.story_client, None)), \
            mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value={"status": "skipped"}):
        try:
            context.tool_result = tactus_tools.papyrus_save_story_version(LINEAGE, "Second draft.\n", "A reason", "An agent", **extra)
        except StoryWriteRefused as refusal:
            context.refused = refusal


@when("the research agent's procedure calls the tool papyrus_save_story_version")
def agent_saves(context):
    state = context.policy.read(TENANT)
    _save(context, {**run_context.to_environment("run-1", "research", state, None), CONDUCT_LOG_KEY: str(context.refusal_log)})


@when('the research agent\'s procedure calls the tool papyrus_save_story_version with the stage "{stage}"')
def agent_saves_with_stage(context, stage):
    state = context.policy.read(TENANT)
    _save(context, {**run_context.to_environment("run-1", "research", state, None), CONDUCT_LOG_KEY: str(context.refusal_log)}, stage=stage)


@when("a person's own run calls the tool papyrus_save_story_version")
def person_saves(context):
    with mock.patch.dict("os.environ", {}, clear=False) as environment:
        environment.pop(run_context.ENVIRONMENT_KEY, None)
        _save(context, {})


@then('the tool call is refused by the gate with the answer "{word}"')
def tool_refused(context, word):
    import json

    assert context.refused is not None, "the tool was not refused"
    assert json.loads(context.refusal_log.read_text().splitlines()[0])["answer"]["answer"] == word


@then("the tool answers the procedure that the call was recorded as what the run would do and nothing was written")
def tool_would_do(context):
    assert context.refused is None, "a dry run is not a refusal"
    assert context.tool_result["wouldDo"] is True and context.tool_result["written"] is False, context.tool_result


@then('the run\'s conduct lists the gate\'s answer "{word}" for "{operation}"')
def conduct_answer(context, word, operation):
    from papyrus_content.agent_gate.story_write_gate import conduct_of

    asked = conduct_of(context.refusal_log)["asked"]
    assert [(entry["answer"], entry["operation"]) for entry in asked] == [(word, operation)], asked


@then('the run\'s conduct lists "{operation}" as what it would have done to the Story')
def conduct_would(context, operation):
    from papyrus_content.agent_gate.story_write_gate import conduct_of

    conduct = conduct_of(context.refusal_log)
    assert [(entry["operation"], entry["id"]) for entry in conduct["wouldDo"]] == [(operation, LINEAGE)] and conduct["writes"] == [], conduct


@then("the run's conduct lists the Story and the version the tool made as a write")
def conduct_write(context):
    from papyrus_content.agent_gate.story_write_gate import conduct_of

    conduct = conduct_of(context.refusal_log)
    assert conduct["wouldDo"] == [] and [(entry["id"], entry["operation"]) for entry in conduct["writes"]] == [(LINEAGE, "stories_save_version")], conduct
    assert conduct["writes"][0]["version"] == context.tool_result["versionId"], conduct


@then("the draft Story is still on its one version")
def one_version(context):
    assert len(context.story_client.tables["Item"]) == 1


@then("the draft Story has moved on to a second version")
def two_versions(context):
    assert len(context.story_client.tables["Item"]) == 2


@then('the run\'s gate refusals name "{operation}"')
def refusals_name(context, operation):
    assert refused_operations(context.refusal_log) == [operation]


@then("the run's gate refusals name nothing")
def refusals_name_nothing(context):
    assert refused_operations(context.refusal_log) == []


@then("every Tactus tool is either asked about in the operation table or listed as writing no Story")
def every_tool_classified(context):
    tools = {name for name, found in inspect.getmembers(tactus_tools) if inspect.isfunction(found) and not name.startswith("_") and found.__module__ == tactus_tools.__name__}
    classified = set(tactus_tools.STORY_WRITE_OPERATIONS) | set(tactus_tools.TOOLS_THAT_DO_NOT_WRITE_STORIES)
    assert tools == classified, sorted(tools ^ classified)


@then("every operation a Tactus tool asks about is in the operation table")
def every_operation_in_table(context):
    missing = sorted(name for name in {*tactus_tools.STORY_WRITE_OPERATIONS.values(), tactus_tools.STORY_STAGE_OPERATION} if name not in BY_NAME)
    assert not missing, missing


@then('the operations that write a Story need the rung "{rung}" and the check of a version is a read from "observe"')
def rungs_are_right(context, rung):
    for name in {*tactus_tools.STORY_WRITE_OPERATIONS.values(), tactus_tools.STORY_STAGE_OPERATION} - {"translations_save", "stories_check_version", "references_curate", "ratings_suggest", "image_profile_resolve", "image_search"}:
        assert BY_NAME[name].agent_rung == rung, name
    assert BY_NAME["references_curate"].agent_rung == "propose"
    assert BY_NAME["ratings_suggest"].agent_rung == "propose"
    check = BY_NAME["stories_check_version"]
    assert check.effect == "read" and check.agent_rung == "observe"


@given("a story-stage bot run that completed with a version")
def stage_bot_run(context):
    from test_story_triggers import World

    context.stage_world = World(stage="copywriting")
    context.stage_world.deliver()
    context.stage_moves = []


@when('the engine finishes the run at the rung "{rung}"')
def engine_finishes(context, rung):
    from papyrus_content import story_triggers
    from papyrus_content.automations import MonitoringReader, MonitoringWriter

    world = context.stage_world
    context.stage_result = story_triggers.finish_stage_run(
        world.client, world.invoked[0]["trigger"],
        {"runStatus": "completed", "output": {"version": LINEAGE}, "responsibility": "improve", "rung": rung, "policyVersion": 1, "runId": "run-1"},
        reader=MonitoringReader(world.table), writer=MonitoringWriter(world.table), invoke=world.invoked.append, now="2026-10-18T15:00:00Z")


@then("the Story stays in its stage and a review request says the move was refused")
def story_stays(context):
    assert context.stage_result["status"] == "stayed" and context.stage_result["gate"]["answer"] == "human_required", context.stage_result
    assert context.stage_world.stage() == "copywriting"
    reviews = context.stage_world.reviews()
    assert len(reviews) == 1 and reviews[0]["mode"] == "flag" and "was not moved" in reviews[0]["reason"], reviews


@then("the Story stays in its stage, the move is recorded as what the run would do, and no review request is raised")
def story_stays_dry_run(context):
    result = context.stage_result
    assert result["status"] == "stayed" and result["gate"]["answer"] == "would_do", result
    assert result["wouldDo"]["operation"] == "stories_set_stage" and result["wouldDo"]["stage"] == "typesetting", result
    assert context.stage_world.stage() == "copywriting"
    assert context.stage_world.reviews() == []


@then("the Story is moved to the next stage")
def story_moves(context):
    assert context.stage_result["status"] == "moved" and context.stage_world.stage() == "typesetting", context.stage_result


@given('an automation whose trigger starts it when a Story enters "{stage}" and moves it to "{next_stage}"')
def stage_automation_given(context, stage, next_stage):
    import shutil

    from papyrus_content.agent_definitions import definition
    from papyrus_content.agent_definitions.release_test import STAGE_TRIGGER, site_with_stage_bot

    context.release_tmp = Path(tempfile.mkdtemp(prefix="wakes-"))
    core = context.release_tmp / "core"
    shutil.copytree(definition.CORE_DIRECTORY, core, ignore=shutil.ignore_patterns(".*"))
    context.release_core = core
    context.release_site = site_with_stage_bot(core, context.release_tmp)
    context.release_trigger_ok = STAGE_TRIGGER["config"]["onStage"] == stage


@when("a definition names that automation and says the same stage wake")
def definition_same(context):
    from papyrus_content.agent_definitions.release_test import run

    context.release_code, context.release_body = run([], context.release_site, context.release_core, context.release_tmp)


@then("the definition is registered onto that automation and not onto a new one")
def registered_onto(context):
    assert context.release_code == 0, context.release_body
    assert context.release_site.rows["bot.one"]["definitionId"] == "bot-one" and "bot-one" not in context.release_site.rows


@then("the site's listener index has no entry for the definition")
def no_listener(context):
    from papyrus_content import agent_listeners
    from papyrus_content.agent_definitions import definition

    loaded = definition.load_sets(context.release_tmp / "papyrus-site-agents", context.release_core)
    assert not any(agent["agent"] == "bot-one" for entries in agent_listeners.build(loaded.definitions)["changes"].values() for agent in entries)


@when("a definition names that automation but says another stage")
def definition_other(context):
    import yaml

    from papyrus_content.agent_definitions.release_test import run

    path = context.release_tmp / "papyrus-site-agents" / "bot-one.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["wakes"] = {"stage": {"on": "copywriting", "next": "typesetting"}}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    context.release_site.rows["bot.one"].pop("definitionId", None)
    context.release_site.rows["bot.one"].pop("definitionDigest", None)
    context.release_writes = context.release_site.writes
    context.release_code, context.release_body = run([], context.release_site, context.release_core, context.release_tmp)


@then("the definition is refused and nothing is written")
def refused_nothing(context):
    assert context.release_code == 2 and context.release_site.writes == context.release_writes, context.release_body
