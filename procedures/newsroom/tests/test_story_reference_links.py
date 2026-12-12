"""`papyrus stories related link --reference`: a story points a reader to an accepted Reference with the directional `see_also` edge."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for entry in (HERE.parents[2] / "src", HERE.parents[2], HERE):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import story_commands  # noqa: E402
from papyrus_content.concept_tags import audit_story_links  # noqa: E402
from papyrus_content.reference_links import ITEM_REFERENCE_LINK_KIND, link_item_reference_see_also  # noqa: E402
from papyrus_content.relation_types import load_relation_type_lookup  # noqa: E402
from papyrus_content.story_links import references_of_story, related_references  # noqa: E402
from story_reference_role_site import SignedInSite  # noqa: E402
from test_story_cli_live_test_edges import run  # noqa: E402
from test_story_links import story  # noqa: E402


def reference(identifier: str, status: str = "accepted", **extra) -> dict:
    return {"id": identifier, "lineageId": f"lin-{identifier}", "versionNumber": 1, "versionState": "current", "curationStatus": status, "title": f"Title {identifier}",
            "sourceUri": f"https://www.example.org/{identifier}", **extra}


def site() -> SignedInSite:
    return SignedInSite({
        "Item": [story("item-big", "A big story", "article", "published", "big"), story("item-post-1", "First post", "post", "published", "post-1")],
        "PublishedItem": [{"id": "published-item-big"}],
        "Reference": [reference("ref-a"), reference("ref-b"), reference("ref-pending", "pending"), reference("ref-rejected", "rejected")],
    }, groups=["editor"], label="Grace Editor")


def rows(client) -> list[dict]:
    return list(client.tables.get("SemanticRelation", {}).values())


class LinkStoryToReferenceTests(unittest.TestCase):
    def test_the_writer_refuses_a_reference_that_is_not_accepted(self):
        client = site()
        with self.assertRaisesRegex(ValueError, "only accepted References"):
            link_item_reference_see_also(client, "item-big", "ref-pending", "human", actor="x")
        self.assertEqual(rows(client), [])

    def test_the_tools_take_see_also_references(self):
        from unittest import mock

        from papyrus_content.story_link_operations import link_stories
        from papyrus_newsroom import tactus_tools

        client = site()
        done = link_stories(client, {"story": "big", "see_also_references": ["ref-a"]}, actor="Grace Editor")
        self.assertEqual([(row["title"], row["outcome"]) for row in done["referenceLinks"]], [("Title ref-a", "write")])
        self.assertEqual(json.loads(rows(client)[0]["metadata"])["provenance"], "derived")
        with self.assertRaisesRegex(ValueError, "pending"):
            link_stories(client, {"story": "big", "see_also_references": ["ref-b", "ref-pending"]}, actor="Grace Editor")
        self.assertEqual(len(rows(client)), 1)
        with self.assertRaisesRegex(ValueError, "Give see_also_stories or see_also_references"):
            link_stories(client, {"story": "big"}, actor="Grace Editor")
        with mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(client, None)):
            again = tactus_tools.papyrus_link_stories("big", [], "Ruling analyst", see_also_references=["ref-a", "ref-b"])
        self.assertEqual([row["outcome"] for row in again["referenceLinks"]], ["exists", "write"])

if __name__ == "__main__":
    unittest.main()



# Helpers the step definitions import; they drive commands that moved to the site (story_operations) and are no longer run here.
def link(client, *flags):
    return run(story_commands.stories_link_story, client, *flags, signed_in=True, label="Grace Editor")
