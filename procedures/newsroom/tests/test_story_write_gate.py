from __future__ import annotations

import inspect
import json
import pathlib
import sys
import unittest
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
SRC_ROOT = REPO_ROOT / "src"
TESTS_ROOT = pathlib.Path(__file__).resolve().parent
for path in (SRC_ROOT, TESTS_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from papyrus_content.agent_gate import run_context  # noqa: E402
from papyrus_content.agent_gate.story_write_gate import CONDUCT_LOG_KEY, StoryWriteRefused, conduct_of, refused_operations, with_refusals  # noqa: E402
from papyrus_content.agent_policy.resolve import PolicyState  # noqa: E402
from papyrus_content.images.operations import BY_NAME  # noqa: E402
from papyrus_newsroom import tactus_tools  # noqa: E402
from test_story_reporting import LINEAGE, client_with_one_story  # noqa: E402
from test_tactus_tools import public_tool_names  # noqa: E402


def agent_environment(rung: str, log: pathlib.Path, responsibility: str = "research") -> dict[str, str]:
    state = PolicyState(1, {"schemaVersion": 1, "site": {}, "agents": {responsibility: {"rung": rung}}})
    return {**run_context.to_environment("run-1", responsibility, state, None), CONDUCT_LOG_KEY: str(log)}


class EveryStoryWritingToolAsksTheGateTests(unittest.TestCase):
    def test_every_public_tool_is_either_in_the_operation_table_or_said_not_to_write_stories(self):
        tools = set(public_tool_names(tactus_tools))
        classified = set(tactus_tools.STORY_WRITE_OPERATIONS) | set(tactus_tools.TOOLS_THAT_DO_NOT_WRITE_STORIES)
        self.assertEqual(sorted(tools - classified), [], "a tool that is in neither list may write a Story with no gate")
        self.assertEqual(sorted(classified - tools), [], "a name in the lists is not a tool")
        self.assertEqual(set(tactus_tools.STORY_WRITE_OPERATIONS) & set(tactus_tools.TOOLS_THAT_DO_NOT_WRITE_STORIES), set())

    def test_every_operation_a_story_writing_tool_asks_for_is_in_the_operation_table(self):
        for tool, operation in tactus_tools.STORY_WRITE_OPERATIONS.items():
            self.assertIn(operation, BY_NAME, f"{tool} asks the gate for {operation}, which the operation table does not hold")
        self.assertIn(tactus_tools.STORY_STAGE_OPERATION, BY_NAME)

    def test_each_story_tool_asks_the_gate_before_it_does_anything_else(self):
        # The gate is asked before anything else, so any value that binds will do: each required parameter gets a placeholder, derived from the tool's own signature.
        arguments = {
            tool: {
                name: "x"
                for name, parameter in inspect.signature(getattr(tactus_tools, tool)).parameters.items()
                if parameter.default is inspect.Parameter.empty
            }
            for tool in tactus_tools.STORY_WRITE_OPERATIONS
        }
        self.assertEqual(set(arguments), set(tactus_tools.STORY_WRITE_OPERATIONS))
        import tempfile

        for tool, kwargs in arguments.items():
            with self.subTest(tool=tool), tempfile.TemporaryDirectory() as directory:
                log = pathlib.Path(directory) / "refusals.jsonl"
                environment = agent_environment("off", log)
                with mock.patch.dict("os.environ", environment, clear=False), mock.patch("papyrus_content.graphql_authoring.create_authoring_client", side_effect=AssertionError("touched a record")):
                    with self.assertRaises(StoryWriteRefused):
                        getattr(tactus_tools, tool)(**kwargs)
                self.assertEqual(refused_operations(log), [tactus_tools.STORY_WRITE_OPERATIONS[tool]])


class AnAgentIsHeldToItsRungTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.log = pathlib.Path(self.directory.name) / "refusals.jsonl"
        self.client = client_with_one_story()
        self.client.graphql = None

    def save(self, rung: str, **extra):
        environment = agent_environment(rung, self.log)
        with mock.patch.dict("os.environ", environment, clear=False), mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(self.client, None)), \
                mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value={"status": "skipped"}):
            return tactus_tools.papyrus_save_story_version(LINEAGE, "Second draft.\n", "a reason", "Agent", **extra)

    def test_at_propose_a_save_is_refused_nothing_is_written_and_the_refusal_is_logged(self):
        with self.assertRaises(StoryWriteRefused) as raised:
            self.save("propose")
        self.assertIn("stories_save_version", str(raised.exception))
        self.assertEqual(len(self.client.tables["Item"]), 1)
        self.assertEqual(refused_operations(self.log), ["stories_save_version"])
        self.assertEqual(json.loads(self.log.read_text().splitlines()[0])["answer"]["answer"], "human_required")

    def test_at_observe_a_save_is_the_dry_run_nothing_is_written_nothing_is_refused_and_it_is_recorded_as_what_the_run_would_do(self):
        answered = self.save("observe")
        self.assertEqual(answered["wouldDo"], True)
        self.assertEqual(answered["written"], False)
        self.assertEqual(len(self.client.tables["Item"]), 1)
        self.assertEqual(refused_operations(self.log), [])
        conduct = conduct_of(self.log)
        self.assertEqual([entry["answer"] for entry in conduct["asked"]], ["would_do"])
        self.assertEqual([(entry["kind"], entry["id"], entry["operation"]) for entry in conduct["wouldDo"]], [("would_do", LINEAGE, "stories_save_version")])
        self.assertEqual(conduct["writes"], [])
        self.assertNotIn("Second draft", self.log.read_text(), "the log names the Story and never its words")

    def test_at_off_the_answer_is_blocked(self):
        with self.assertRaises(StoryWriteRefused):
            self.save("off")
        self.assertEqual(json.loads(self.log.read_text().splitlines()[0])["answer"]["answer"], "blocked")

    def test_at_draft_the_version_is_saved(self):
        saved = self.save("draft")
        self.assertEqual(saved["versionNumber"], 2)
        self.assertEqual(len(self.client.tables["Item"]), 2)
        self.assertEqual(refused_operations(self.log), [])
        conduct = conduct_of(self.log)
        self.assertEqual([entry["answer"] for entry in conduct["asked"]], ["allowed"])
        self.assertEqual([(entry["kind"], entry["id"], entry["version"]) for entry in conduct["writes"]], [("story_write", LINEAGE, saved["versionId"])])
        self.assertEqual(conduct["wouldDo"], [])

    def test_a_stage_given_to_a_save_asks_for_the_stage_move_and_never_publishes(self):
        with self.assertRaises(StoryWriteRefused) as raised:
            self.save("draft", stage="published")
        self.assertIn("never by a tool's stage", str(raised.exception))
        self.assertEqual(len(self.client.tables["Item"]), 1)

    def test_a_persons_own_run_has_no_context_and_is_never_limited(self):
        with mock.patch.dict("os.environ", {}, clear=False) as environment:
            environment.pop(run_context.ENVIRONMENT_KEY, None)
            with mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(self.client, None)), \
                    mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value={"status": "skipped"}):
                saved = tactus_tools.papyrus_save_story_version(LINEAGE, "Second draft.\n", "a reason", "Person")
        self.assertEqual(saved["versionNumber"], 2)

    def test_a_context_the_runner_cannot_have_written_is_an_error_never_a_pass(self):
        with mock.patch.dict("os.environ", {run_context.ENVIRONMENT_KEY: "not json"}, clear=False):
            with self.assertRaises(ValueError):
                tactus_tools.papyrus_save_story_version(LINEAGE, "x", "r", "a")

    def test_an_agent_run_with_no_conduct_log_cannot_record_the_answer_so_the_write_is_refused(self):
        environment = agent_environment("draft", self.log)
        del environment[CONDUCT_LOG_KEY]
        with mock.patch.dict("os.environ", environment, clear=False):
            with self.assertRaises(StoryWriteRefused) as raised:
                tactus_tools.papyrus_save_story_version(LINEAGE, "x", "r", "a")
        self.assertIn("could not be recorded", str(raised.exception))

    def test_the_runner_settles_each_refused_operation_as_one_the_run_named(self):
        refusal = {"answer": {"answer": "human_required", "operation": "stories_save_version"}}
        self.log.write_text(json.dumps(refusal) + "\n" + json.dumps(refusal) + "\n")
        output = with_refusals({"story": "s", "gate_operations": ["image_apply"]}, self.log)
        self.assertEqual(output["gate_operations"], ["image_apply", "stories_save_version"])


if __name__ == "__main__":
    unittest.main()
