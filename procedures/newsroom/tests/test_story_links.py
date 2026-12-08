"""`papyrus stories link-story`: see_also links between stories, symmetric, create-only, listed by `stories show`."""
from __future__ import annotations

import inspect
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for entry in (HERE.parents[2] / "src", HERE.parents[2], HERE):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import story_commands  # noqa: E402
from papyrus_content.story_links import STORY_LINK_RELATION, links_of_story, story_link_relation_id  # noqa: E402
from story_reference_role_site import SignedInSite  # noqa: E402
from test_story_cli_live_test_edges import run  # noqa: E402


def story(lineage: str, title: str, kind: str, stage: str, slug: str) -> dict:
    return {"id": f"{lineage}-v1", "lineageId": lineage, "versionNumber": 1, "versionState": "current", "headline": title, "title": title,
            "stage": stage, "slug": slug, "type": kind, "section": "news"}


def site() -> SignedInSite:
    return SignedInSite({
        "Item": [story("item-big", "A big story", "article", "published", "big"), story("item-post-1", "First post", "post", "published", "post-1"),
                 story("item-post-2", "Second post", "post", "draft", "post-2"), story("item-page", "A page", "wiki_page", "published", "page")],
        "PublishedItem": [{"id": "published-item-big"}, {"id": "published-item-post-1"}],
    }, groups=["editor"], label="Grace Editor")


class LinkStoryTests(unittest.TestCase):
    def test_the_agent_tools_have_no_relation_field(self):
        from papyrus_content.story_signals_mcp import call_story_signal_tool, story_signal_tools

        schema = story_signal_tools()["papyrus_link_stories"][1]
        self.assertNotIn("relation", " ".join(schema["properties"]).lower())
        self.assertFalse(schema["additionalProperties"])
        client = site()
        with self.assertRaisesRegex(ValueError, "no relation to choose"):
            call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["post-1"], "relation": "x"}, client, actor="Grace Editor")
        done = call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["post-1", "post-2"], "note": "n"}, client, actor="Grace Editor")
        self.assertEqual([(row["title"], row["outcome"]) for row in done["links"]], [("First post", "write"), ("Second post", "write")])
        self.assertIn("not published yet", done["links"][1]["warning"])
        again = call_story_signal_tool("papyrus_link_stories", {"story": "post-1", "see_also_stories": ["big"]}, client, actor="Grace Editor")
        self.assertEqual(again["links"][0]["outcome"], "exists")
        with self.assertRaisesRegex(ValueError, "itself"):
            call_story_signal_tool("papyrus_link_stories", {"story": "big", "see_also_stories": ["big"]}, client, actor="Grace Editor")

    def test_the_tactus_tool_links_with_the_same_rules(self):
        from unittest import mock

        from papyrus_newsroom import tactus_tools

        client = site()
        with mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(client, None)):
            done = tactus_tools.papyrus_link_stories("big", ["post-1", "post-2"], "Ruling analyst", note="n")
            again = tactus_tools.papyrus_link_stories("post-1", "big", "Ruling analyst")
        self.assertEqual([row["outcome"] for row in done["links"]], ["write", "write"])
        self.assertEqual(again["links"][0]["outcome"], "exists")
        self.assertNotIn("relation", inspect.signature(tactus_tools.papyrus_link_stories).parameters)

if __name__ == "__main__":
    unittest.main()



# Helpers the step definitions import; they drive commands that moved to the site (story_operations) and are no longer run here.
def link(client, *flags, signed_in=True, label="Grace Editor"):
    return run(story_commands.stories_link_story, client, *flags, signed_in=signed_in, label=label)
