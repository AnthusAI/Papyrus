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
from papyrus_content.agent_gate.story_write_gate import REFUSAL_LOG_KEY, StoryWriteRefused, refused_operations  # noqa: E402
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
            tactus_tools.papyrus_save_story_version(LINEAGE, "Second draft.\n", "A reason", "An agent", **extra)
        except StoryWriteRefused as refusal:
            context.refused = refusal


@when("the research agent's procedure calls the tool papyrus_save_story_version")
def agent_saves(context):
    state = context.policy.read(TENANT)
    _save(context, {**run_context.to_environment("run-1", "research", state, None), REFUSAL_LOG_KEY: str(context.refusal_log)})


@when('the research agent\'s procedure calls the tool papyrus_save_story_version with the stage "{stage}"')
def agent_saves_with_stage(context, stage):
    state = context.policy.read(TENANT)
    _save(context, {**run_context.to_environment("run-1", "research", state, None), REFUSAL_LOG_KEY: str(context.refusal_log)}, stage=stage)


@when("a person's own run calls the tool papyrus_save_story_version")
def person_saves(context):
    with mock.patch.dict("os.environ", {}, clear=False) as environment:
        environment.pop(run_context.ENVIRONMENT_KEY, None)
        _save(context, {})


@then('the tool call is refused by the gate with the answer "{word}"')
def tool_refused(context, word):
    import json

    assert context.refused is not None, "the tool was not refused"
    assert json.loads(context.refusal_log.read_text().splitlines()[0])["answer"] == word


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
    for name in {*tactus_tools.STORY_WRITE_OPERATIONS.values(), tactus_tools.STORY_STAGE_OPERATION} - {"translations_save", "stories_check_version"}:
        assert BY_NAME[name].agent_rung == rung, name
    check = BY_NAME["stories_check_version"]
    assert check.effect == "read" and check.agent_rung == "observe"
