"""`papyrus stories related link`: see_also links between stories, symmetric, create-only, listed by `stories show`."""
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
    def test_add_and_retract_keep_separate_verified_story_operation_ids(self):
        from papyrus_content.reference_links import retract_relation
        from papyrus_content.story_links import link_stories
        from papyrus_content.story_provenance import editing_as

        from fake_client import FakeAuthoringClient
        left = story("item-big", "Big", "article", "published", "big")
        right = story("item-post-1", "Post", "post", "published", "post-1")
        client = FakeAuthoringClient({"Item": [left, right]})
        originator = {"actorKind": "person", "actorSub": "editor"}
        with editing_as(originator):
            added = link_stories(client, left, right, actor="editor")
        linked = dict(client.get_record("SemanticRelation", added["relationId"]))
        assert linked["provenance"] == originator and linked["operationId"]
        with editing_as({"actorKind": "person", "actorSub": "another-editor"}):
            retract_relation(client, linked, actor="another-editor")
        removed = client.get_record("SemanticRelation", linked["id"])
        assert removed["provenance"]["actorSub"] == "another-editor"
        assert removed["operationId"] != linked["operationId"]

    def test_linking_stories_has_no_relation_to_choose(self):
        from papyrus_content.story_link_operations import link_stories

        client = site()
        with self.assertRaisesRegex(ValueError, "no relation to choose"):
            link_stories(client, {"story": "big", "see_also_stories": ["post-1"], "relation": "x"}, actor="Grace Editor")
        done = link_stories(client, {"story": "big", "see_also_stories": ["post-1", "post-2"], "note": "n"}, actor="Grace Editor")
        self.assertEqual([(row["title"], row["outcome"]) for row in done["links"]], [("First post", "write"), ("Second post", "write")])
        self.assertIn("not published yet", done["links"][1]["warning"])
        again = link_stories(client, {"story": "post-1", "see_also_stories": ["big"]}, actor="Grace Editor")
        self.assertEqual(again["links"][0]["outcome"], "exists")
        with self.assertRaisesRegex(ValueError, "itself"):
            link_stories(client, {"story": "big", "see_also_stories": ["big"]}, actor="Grace Editor")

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

    def link(self, client, story_lineage, other, note=None):
        from papyrus_content.story_links import link_story_set, resolve_link_targets

        story_row, others = resolve_link_targets(client, story_lineage, [other])
        return link_story_set(client, story_row, others, actor="Grace Editor", note=note)

    def operator_rows(self, client, lineage, as_json=False):
        from papyrus_content.story_commands import operator_story_show, story_show_rows

        result = operator_story_show(client, lineage)
        return result if as_json else [line.split("\t") for line in story_show_rows(result)]

    def test_the_operator_show_lists_related_stories_from_both_ends(self):
        client = site()
        self.link(client, "item-big", "item-post-2", note="goes deeper")
        for lineage, other in (("item-big", "Second post"), ("item-post-2", "A big story")):
            related = [line for line in self.operator_rows(client, lineage) if line[:3] == ["stories", "show", "related"]]
            self.assertEqual(len(related), 1)
            self.assertEqual(related[0][4], other)
        self.assertEqual(related[0][-1], "goes deeper")
        self.assertEqual(len(links_of_story(client, "item-big")), 1)

    def test_a_hand_written_link_under_another_name_is_listed_not_shown(self):
        client = site()
        self.link(client, "item-big", "item-post-1")
        good = next(iter(client.tables["SemanticRelation"].values()))
        for relation_id, predicate in (("hand-1", "relatedto"), ("hand-2", "supersedes")):
            client.tables["SemanticRelation"][relation_id] = {**good, "id": relation_id, "predicate": predicate, "objectLineageId": "item-post-2",
                                                              "objectStateKey": "item#item-post-2#current"}
        rows = self.operator_rows(client, "item-big")
        self.assertEqual(len([line for line in rows if line[:3] == ["stories", "show", "related"]]), 1)
        odd = {line[4]: line[6] for line in rows if line[:3] == ["stories", "show", "unofficial-relation"]}
        self.assertEqual(odd["relatedto"], "unknown name")
        self.assertIn("supersedes", odd)
        result = self.operator_rows(client, "item-post-2", as_json=True)
        self.assertEqual(result["related"], [])
        self.assertEqual(sorted(entry["predicate"] for entry in result["unofficialRelations"]), ["relatedto", "supersedes"])

    def test_the_operator_show_lists_every_linked_reference_with_its_role(self):
        from papyrus_content.story_reporting import link_reference_to_story

        client = site()
        for identifier in ("ref-a", "ref-b"):
            client.tables.setdefault("Reference", {})[identifier] = {"id": identifier, "lineageId": f"lin-{identifier}", "versionNumber": 1, "versionState": "current",
                                                                   "curationStatus": "accepted", "title": f"Title {identifier}", "sourceUri": f"https://www.example.org/{identifier}"}
        link_reference_to_story(client, "item-big", "ref-a", role="cited", actor="Grace Editor", note="primary filing", citation_key="smith2026")
        link_reference_to_story(client, "item-big", "ref-b", actor="Grace Editor")
        lines = sorted(line for line in self.operator_rows(client, "item-big") if line[:3] == ["stories", "show", "reference"])
        self.assertEqual(lines, [["stories", "show", "reference", "lin-ref-a", "cited", "smith2026", "Title ref-a", "host example.org", "status accepted", "primary filing"],
                                 ["stories", "show", "reference", "lin-ref-b", "no role", "", "Title ref-b", "host example.org", "status accepted", ""]])
        result = self.operator_rows(client, "item-big", as_json=True)
        self.assertEqual(sorted(entry["referenceId"] for entry in result["references"]), ["ref-a", "ref-b"])
        self.assertEqual(result["related"], [])


if __name__ == "__main__":
    unittest.main()


# Helpers the step definitions import; they drive commands that moved to the site (story_operations) and are no longer run here.
def link(client, *flags, signed_in=True, label="Grace Editor"):
    return run(story_commands.stories_link_story, client, *flags, signed_in=signed_in, label=label)
