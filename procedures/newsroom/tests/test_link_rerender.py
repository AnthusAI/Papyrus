"""The link commands and agent tools re-render the story pages a new link changes, with no purge; a failure is a warning, never a failed command."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for entry in (HERE.parents[2] / "src", HERE.parents[2], HERE):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import concept_tags_commands, story_commands, story_rerender  # noqa: E402
from papyrus_content.story_signals_mcp import call_story_signal_tool, story_signal_descriptions  # noqa: E402
from story_reference_role_site import SignedInSite  # noqa: E402
import test_concept_tags as _concept_tests  # noqa: E402
from test_concept_tags import Site as ConceptSite  # noqa: E402
from test_story_cli_live_test_edges import run  # noqa: E402
from test_story_links import site as link_site  # noqa: E402



class Recorder:
    """Stands in for the page-refresh request: records each story asked for and answers ok, fails, or times out for the stories named."""

    def __init__(self, fail=(), raises=()):
        self.asked, self.fail, self.raises = [], set(fail), set(raises)

    def __call__(self, client, lineage, **_kw):
        self.asked.append(lineage)
        if lineage in self.raises:   # the request to start the re-render got no answer: the command reports it as unknown
            return {"ok": None, "operation": "site_rerender_pages", "status": "unknown", "error": "The read operation timed out", "check": "papyrus system pages rerender --story item-big --no-invalidate --status"}
        if lineage in self.fail:
            return {"ok": False, "operation": "site_rerender_pages", "rendered": {"ok": False, "errors": ["render failed"]}}
        return {"ok": True, "operation": "site_rerender_pages", "invalidate": False, "rendered": {"ok": True}}


class WithRecorder(unittest.TestCase):
    def setUp(self):
        self.recorder = Recorder()
        patcher = mock.patch.object(story_rerender, "request_story_rerender", self.recorder)
        patcher.start()
        self.addCleanup(patcher.stop)


class LinkStoryRerenderTests(WithRecorder):
    pass
class CapTests(unittest.TestCase):
    def test_over_the_cap_the_rest_are_listed_as_exact_commands(self):
        client = SignedInSite({"PublishedItem": [{"id": f"published-s{n}"} for n in range(25)]}, groups=["editor"], label="Grace Editor")
        recorder = Recorder()
        done = story_rerender.rerender_after_write(client, [f"s{n}" for n in range(25)], request=recorder)
        self.assertEqual(len(recorder.asked), 20)
        self.assertEqual(done["notRun"], [f"s{n}" for n in range(20, 25)])
        self.assertIn("papyrus system pages rerender --story s24 --no-invalidate", done["warnings"][0])

    def test_duplicates_are_asked_once(self):
        client = SignedInSite({"PublishedItem": [{"id": "published-a"}]}, groups=["editor"], label="Grace Editor")
        recorder = Recorder()
        story_rerender.rerender_after_write(client, ["a", "a"], request=recorder)
        self.assertEqual(recorder.asked, ["a"])

    def test_the_request_is_a_no_invalidate_story_rerender(self):
        calls = []
        with mock.patch("papyrus_content.page_refresh.cli.run_operator", side_effect=lambda name, args: calls.append((name, args)) or {"ok": True}), \
                mock.patch("papyrus_content.user_auth_mode.user_auth_requested", return_value=False):
            story_rerender.request_story_rerender(object(), "item-big")
        name, args = calls[0]
        self.assertEqual((name, args["scope"], args["storyLineageId"], args["invalidate"]), ("site_rerender_pages", "story", "item-big", False))


class ToolTests(WithRecorder):
    def test_link_stories_tool_returns_rerendered(self):
        done = call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["post-1"]}, link_site(), actor="Grace Editor")
        self.assertEqual([row["lineageId"] for row in done["rerendered"]], ["item-big", "item-post-1"])
        self.assertNotIn("rerenderWarnings", done)

    def test_link_stories_tool_dry_run_and_repeat_rerender_nothing(self):
        client = link_site()
        dry = call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["post-1"], "dryRun": True}, client, actor="Grace Editor")
        self.assertEqual(dry["rerendered"], [])
        call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["post-1"]}, client, actor="Grace Editor")
        again = call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["post-1"]}, client, actor="Grace Editor")
        self.assertEqual(again["rerendered"], [])

    def test_link_stories_tool_failure_is_in_rerender_warnings(self):
        self.recorder.fail = {"item-big"}
        done = call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["post-1"]}, link_site(), actor="Grace Editor")
        self.assertEqual(done["rerendered"][0]["status"], "failed")
        self.assertIn("--story item-big --no-invalidate", done["rerenderWarnings"][0])

    def test_link_concepts_tool_rerenders_a_story_but_not_a_reference(self):
        site = ConceptSite()
        done = call_story_signal_tool("papyrus_link_concepts", {"target_kind": "story", "target": "big", "concepts": ["#voice-cloning"]}, site, actor="Grace Editor")
        self.assertEqual([row["lineageId"] for row in done["rerendered"]], ["item-big"])
        refs = call_story_signal_tool("papyrus_link_concepts", {"target_kind": "reference", "target": "reference-a", "concepts": ["#voice-cloning"]}, site, actor="Grace Editor")
        self.assertNotIn("rerendered", refs)
        again = call_story_signal_tool("papyrus_link_concepts", {"target_kind": "story", "target": "big", "concepts": ["#voice-cloning"]}, site, actor="Grace Editor")
        self.assertEqual(again["rerendered"], [])

    def test_tool_descriptions_mention_the_rerender(self):
        for name in ("papyrus_link_stories", "papyrus_link_concepts"):
            self.assertIn("no purge", story_signal_descriptions()[name])


class AfterMergeTests(WithRecorder):
    """The suggest-links ready commands parse in the grammar and run as printed, with the re-render in place."""

    def test_suggest_links_ready_commands_run_as_printed(self):
        import test_link_suggestions as suggestions
        from papyrus_content.command_grammar import Run, parse_command, tokenize
        from papyrus_content.link_suggestions import suggest_links
        from papyrus_content.story_operations import Caller, Services, run_story_operation

        client = suggestions.site()
        client.endpoint = "https://fake.example/graphql"
        asked = []
        services = Services(clock=lambda: "2026-12-07T10:00:00Z", rerender=lambda _client, lineages: asked.append(list(lineages)))
        found = suggest_links(client, "s0")["candidates"]
        for command, operation in ((found["articles"][0]["command"], "link_story"), (found["references"][0]["command"], "link_reference")):
            parsed = parse_command(tokenize(command))
            self.assertIsInstance(parsed, Run)
            self.assertEqual(parsed.verb.command.command, operation.replace("_", "-"))
            answer = run_story_operation(operation, dict(parsed.arguments), client, Caller("Ada Example via cli", None, "cli-session"), services)
            self.assertTrue(answer["ok"], answer)
        self.assertTrue(any("s0" in lineages for lineages in asked))

class TimeoutEnvTests(unittest.TestCase):
    def test_the_operator_lane_waits_as_long_as_the_timeout_variable_says(self):
        import os

        from papyrus_content.page_refresh.cli import run_operator

        seen = []

        def fake_client(_name, config=None):
            seen.append(config.read_timeout)
            return mock.Mock(invoke=mock.Mock(return_value={"Payload": b'{"ok": true}'}))

        for value, expected in ((None, 120), ("300", 300)):
            env = {k: v for k, v in os.environ.items() if k != "PAPYRUS_GRAPHQL_TIMEOUT_SECONDS"}
            if value:
                env["PAPYRUS_GRAPHQL_TIMEOUT_SECONDS"] = value
            with mock.patch.dict(os.environ, env, clear=True), mock.patch("boto3.client", fake_client), \
                    mock.patch("papyrus_content.projection_trigger.content_actions_function", return_value="fn"):
                run_operator("site_rerender_pages", {"scope": "story"})
            self.assertEqual(seen[-1], expected)


if __name__ == "__main__":
    unittest.main()



# Helpers the step definitions import; they drive commands that moved to the site (story_operations) and are no longer run here.
def link(client, *flags):
    return run(story_commands.stories_link_story, client, *flags, signed_in=True, label="Grace Editor")
