"""`papyrus knowledge concepts search`: meaning decides the order, popularity never does; duplicates and a stale index are said plainly."""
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

from test_link_suggestions import site  # noqa: E402
from papyrus_content.concept_search import DUPLICATE_COSINE, search_concepts  # noqa: E402
from papyrus_content.link_suggestions import _lineage, related_concepts, suggest_links  # noqa: E402


def with_extra_nodes(client):
    """Adds a second 'Voice Cloning' (a duplicate under another id), a bookkeeping node and a generated one."""
    for key, name, kind, status in (("voice2", "Voice  Cloning", None, "accepted"), ("author", "Some Author", "personAuthor", "accepted"), ("gen", "Generated Thing", None, "generated")):
        client.tables["SemanticNode"][f"{key}-v1"] = {"id": f"{key}-v1", "lineageId": key, "nodeKey": f"editor_concept--{key}", "displayName": name, "aliases": [], "versionState": "current",
                                                      "status": status, "nodeKind": kind}
    client.sync_concept_labels()
    return client


class FakeIndex:
    """Embeds once; returns concept vectors by cosine with a tiny hand-made space; knows which concept cards exist."""

    VECTORS = {"voice": [1.0, 0.0, 0.0], "voice2": [0.99, 0.05, 0.0], "privacy": [0.0, 1.0, 0.0], "sound": [0.0, 0.0, 1.0], "hub": [0.5, 0.5, 0.5], "author": [0.0, 0.0, 0.9], "gen": [0.0, 0.0, 0.8]}

    def __init__(self, present=None, query=(0.0, 0.1, 1.0)):
        self.embedded: list[str] = []
        self.queries: list[dict] = []
        self.present = set(self.VECTORS) if present is None else set(present)
        self.query = list(query)

    def embed_text(self, text):
        self.embedded.append(text)
        return self.query

    def query_by_vector(self, vector, top_k, metadata_filter):
        self.queries.append(metadata_filter)
        out = []
        for lineage, data in self.VECTORS.items():
            if lineage in self.present:
                dot = sum(a * b for a, b in zip(vector, data))
                norm = (sum(a * a for a in vector) ** 0.5) * (sum(b * b for b in data) ** 0.5)
                out.append({"key": f"concept_card-{lineage}", "distance": 1 - dot / norm, "metadata": {"lineageId": lineage, "vectorKind": "concept_card"}})
        return sorted(out, key=lambda match: match["distance"])

    def get_vector(self, key):
        return self.VECTORS.get(key.removeprefix("concept_card-"))

    def existing_keys(self, keys):
        return [key for key in keys if key.removeprefix("concept_card-") in self.present]


class SearchTests(unittest.TestCase):
    def test_meaning_decides_the_order_and_popularity_is_only_information(self):
        index = FakeIndex()
        result = search_concepts(with_extra_nodes(site()), index, "acoustic leakage", limit=5)
        names = [entry["name"] for entry in result["results"]]
        self.assertEqual(names[0], "Acoustic Side Channel")          # nearest to the query; "AI" is carried by the most stories and still comes later
        self.assertLess(names.index("Acoustic Side Channel"), names.index("AI"))
        self.assertTrue(all(entry["reason"] == "meaning" for entry in result["results"]))
        self.assertEqual(len(index.embedded), 1)                       # one embedding for the whole search
        self.assertEqual(index.queries, [{"vectorKind": {"$in": ["concept_card", "ontology_concept_profile"]}}])   # concept vectors only
        hub = next(entry for entry in result["results"] if entry["name"] == "AI")
        self.assertGreater(hub["stories"], 5)                          # shown, never used to rank

    def test_only_accepted_concepts_are_returned(self):
        names = [entry["name"] for entry in search_concepts(with_extra_nodes(site()), FakeIndex(), "acoustic leakage", limit=20)["results"]]
        self.assertNotIn("Some Author", names)       # bookkeeping kind
        self.assertNotIn("Generated Thing", names)   # generated, not accepted
        self.assertNotIn("Spam", names)              # rejected

    def test_a_typed_exact_name_always_comes_first_then_prefix(self):
        result = search_concepts(with_extra_nodes(site()), FakeIndex(query=(0.0, 0.0, 1.0)), "Privacy", limit=5)
        first = result["results"][0]
        self.assertEqual((first["name"], first["reason"]), ("Privacy", "name match (exact)"))
        self.assertIsNotNone(first["similarity"])
        prefix = search_concepts(with_extra_nodes(site()), FakeIndex(), "voice", limit=5)["results"]
        self.assertTrue(prefix[0]["reason"].startswith("name match"))

    def test_duplicates_are_flagged_by_name_and_by_vector(self):
        result = search_concepts(with_extra_nodes(site()), FakeIndex(query=(1.0, 0.0, 0.0)), "voice", limit=5)
        flagged = [entry for entry in result["results"] if entry.get("duplicates")]
        self.assertEqual({entry["lineageId"] for entry in flagged}, {"voice", "voice2"})
        self.assertIn("same name", {d["why"] for entry in flagged for d in entry["duplicates"]})
        self.assertEqual(result["duplicateCosine"], {"likely": 0.90, "possible": DUPLICATE_COSINE})
        close = search_concepts(site(), FakeIndex(query=(1.0, 0.0, 0.0)), "something", limit=5)
        self.assertFalse(any(entry.get("duplicates") for entry in close["results"]))

    def test_an_empty_index_is_reported_with_the_command(self):
        result = search_concepts(site(), FakeIndex(present=[]), "Privacy", limit=5)
        self.assertEqual(result["health"]["status"], "empty")
        self.assertIn("knowledge-vector-index --action sync", result["health"]["message"])
        self.assertEqual(result["results"][0]["name"], "Privacy")   # the name match still works

    def test_a_stale_index_is_reported_with_counts(self):
        result = search_concepts(site(), FakeIndex(present=["voice", "privacy"]), "anything", limit=5)
        self.assertEqual(result["health"]["status"], "stale")
        self.assertEqual((result["health"]["withVector"], result["health"]["acceptedConcepts"]), (2, 5))

    def test_list_is_alphabetical_accepted_only_and_needs_no_index(self):
        result = search_concepts(with_extra_nodes(site()), None, None, list_all=True, limit=100)
        names = [entry["name"] for entry in result["results"]]
        self.assertEqual(names, sorted(names, key=str.lower))
        self.assertNotIn("Spam", names)
        self.assertNotIn("Generated Thing", names)

    def test_no_index_matches_names_only_and_says_so(self):
        result = search_concepts(site(), None, "privacy")
        self.assertIn("only names were matched", result["indexNote"])
        self.assertEqual(result["results"][0]["name"], "Privacy")

    def test_nothing_is_written(self):
        client = site()
        search_concepts(client, FakeIndex(), "Privacy")
        self.assertEqual([call for call in client.calls if call[0] in ("create", "update", "delete", "upsert")], [])


class CommandAndToolTests(unittest.TestCase):
    """`knowledge concepts search` is the handler `knowledge_concept_search`: one answer for the hosted tool and the command line."""

    def search(self, *, index=None, **arguments):
        from papyrus_content.command_runner import Principal, StaffReads

        with mock.patch("papyrus_content.concept_search.default_provider", return_value=index):
            return StaffReads(with_extra_nodes(site())).knowledge_concept_search(Principal("staff", "editor"), **arguments)

    def test_a_query_and_a_list_share_one_result_shape(self):
        data = self.search(index=FakeIndex(), query="acoustic leakage", limit=3)
        self.assertEqual(len(data["results"]), 3)
        self.assertEqual(data["results"][0]["name"], "Acoustic Side Channel")
        self.assertEqual({"query", "mode", "acceptedConcepts", "results", "requests"} - set(data), set())
        listed = self.search(index=FakeIndex(), list=True, limit=100)
        self.assertEqual(listed["mode"], "list")
        self.assertEqual(listed["acceptedConcepts"], len(listed["results"]))

    def test_a_missing_query_is_an_error(self):
        from papyrus_content.command_runner import InvalidArgument

        with self.assertRaises(InvalidArgument):
            self.search(index=FakeIndex())

    def test_with_no_vector_index_the_answer_matches_names_and_says_so(self):
        data = self.search(index=None, query="privacy")
        self.assertEqual(data["results"][0]["name"], "Privacy")
        self.assertIn("only names were matched", data["indexNote"])


def add_copyright_concept(client):
    client.tables["SemanticNode"]["copyright-v1"] = {"id": "copyright-v1", "lineageId": "copyright", "nodeKey": "semantic-node-editor_concept--ai-and-copyright",
                                                    "displayName": "AI and copyright", "aliases": ["Intellectual property"], "versionState": "current", "status": "accepted",
                                                    "nodeKind": None, "versionNumber": 1, "updatedAt": "2026-12-14T00:00:00Z"}
    client.sync_concept_labels()
    return client


class WordAndAliasTests(unittest.TestCase):
    """A word or a piece of a name or alias finds an accepted concept, in any case, with no concept-table list."""

    def found(self, text, client=None):
        client = client or add_copyright_concept(site())
        result = search_concepts(client, None, text, limit=10)
        return [entry["name"] for entry in result["results"]], result, client

    def test_a_word_inside_a_name_finds_it(self):
        names, result, _ = self.found("copyright")
        self.assertEqual(names, ["AI and copyright"])
        self.assertEqual(result["results"][0]["reason"], "name match (word)")

    def test_a_word_of_an_alias_finds_it_and_case_does_not_matter(self):
        self.assertEqual(self.found("PROPERTY")[0], ["AI and copyright"])
        self.assertEqual(self.found("Copyright")[0], self.found("COPYRIGHT")[0])

    def test_a_piece_of_a_word_finds_it_below_the_word_matches(self):
        names, result, _ = self.found("right")
        self.assertEqual((names, result["results"][0]["reason"]), (["AI and copyright"], "name match (contains)"))

    def test_exact_then_prefix_then_word_then_piece_in_that_order(self):
        client = add_copyright_concept(site())
        for key, name in (("a", "Copyright"), ("b", "Copyright law"), ("c", "Music copyright"), ("d", "Copyrighted")):
            add_nodes(client, (key, name))
        result = search_concepts(client, None, "copyright", limit=10)
        self.assertEqual([(e["name"], e["reason"]) for e in result["results"]],
                         [("Copyright", "name match (exact)"), ("Copyright law", "name match (prefix)"), ("Copyrighted", "name match (prefix)"),
                          ("AI and copyright", "name match (word)"), ("Music copyright", "name match (word)")])

    def test_a_rejected_concept_is_never_found(self):
        self.assertEqual(self.found("spam")[0], [])

    def test_the_search_reads_an_index_and_lists_no_table(self):
        _, result, client = self.found("copyright")
        self.assertNotIn(("list", "SemanticNode", None), client.calls)
        self.assertIn(("list_by_index", "semanticNodesByVersionState", "current"), client.calls)
        self.assertEqual(result["acceptedConcepts"], 6)


class ShowTests(unittest.TestCase):
    def show(self, identifier):
        from papyrus_content.command_runner import Principal, StaffReads

        client = add_copyright_concept(site())
        return StaffReads(client).knowledge_concept_show(Principal("staff", "editor"), id=identifier), client

    def test_every_id_the_other_commands_print_shows_the_concept(self):
        for identifier in ("semantic-node-editor_concept--ai-and-copyright", "copyright", "copyright-v1"):
            data, client = self.show(identifier)
            self.assertEqual(data["concept"]["displayName"], "AI and copyright")
            self.assertNotIn(("list", "SemanticNode", None), client.calls)

    def test_an_unknown_id_is_not_found(self):
        from papyrus_content.command_runner import NotFound

        with self.assertRaises(NotFound):
            self.show("no-such-concept")


def add_nodes(client, *pairs):
    for key, name in pairs:
        client.tables["SemanticNode"][f"{key}-v1"] = {"id": f"{key}-v1", "lineageId": key, "nodeKey": f"editor_concept--{key}", "displayName": name, "aliases": [], "versionState": "current",
                                                      "status": "accepted", "nodeKind": None}
    client.sync_concept_labels()


class WikiPageTests(unittest.TestCase):
    def wiki_row(self, slug, indexed):
        row = {"id": f"published-wiki-{slug}", "sourceItemId": f"wiki-{slug}", "itemLineageId": f"wiki-{slug}", "type": "wiki_page", "status": "published", "slug": slug, "section": "wiki",
               "title": slug, "publishedAt": "2026-11-07T00:00:00Z", "metadata": json.dumps({"frontMatterYaml": f"title: {slug}\nentityKey: {slug}\nkind: editor-concept\n"})}
        if indexed:
            row["typeStatus"] = "wiki_page#published"
        return row

    def check(self, indexed):
        client = site()
        client.tables["PublishedItem"]["published-wiki-privacy"] = self.wiki_row("privacy", indexed)   # entityKey is the bare slug; the node key is editor_concept--privacy
        result = search_concepts(client, FakeIndex(), "Privacy", limit=5)
        pages = {entry["name"]: entry["publicPage"] for entry in result["results"]}
        self.assertTrue(pages["Privacy"])
        self.assertFalse(any(value for name, value in pages.items() if name != "Privacy"))
        self.assertTrue(related_concepts(client, "privacy")["concept"]["publicPage"])
        suggested = suggest_links(client, "s0")
        self.assertEqual({c["name"]: c["publicPage"] for c in suggested["concepts"]}["Privacy"], True)

    def test_a_page_found_by_the_published_index_counts(self):
        self.check(indexed=True)

    def test_a_page_found_only_in_the_published_summaries_counts(self):
        self.check(indexed=False)   # the live index returned no rows although the pages are published


class DuplicateTierTests(unittest.TestCase):
    def run_pair(self, left, right, cosine):
        client = site()
        add_nodes(client, ("left", left), ("right", right))
        index = FakeIndex(present=["left", "right"], query=(1.0, 0.0, 0.0))
        index.VECTORS = {"left": [1.0, 0.0, 0.0], "right": [cosine, (1 - cosine * cosine) ** 0.5, 0.0]}
        result = search_concepts(client, index, "zzz", limit=5)
        return {entry["lineageId"]: entry.get("duplicates") for entry in result["results"]}.get("left") or []

    def test_the_known_pairs(self):
        self.assertEqual(self.run_pair("Contextual integrity", "contextual integrity", 0.66)[0]["why"], "same name")
        self.assertEqual(self.run_pair("Re-identification", "Reidentification", 0.5)[0]["why"], "same name")
        self.assertEqual(self.run_pair("Training data", "Data training", 0.5)[0]["why"], "same name")
        possible = self.run_pair("Prompt injection", "Prompt injection attacks", 0.66)
        self.assertTrue(possible[0]["why"].startswith("possible duplicate (a suggestion)"), possible)

    def test_likely_needs_a_close_card_and_possible_needs_a_shared_word(self):
        self.assertTrue(self.run_pair("Sandbox", "Isolation boundary", 0.95)[0]["why"].startswith("likely duplicate"))
        self.assertEqual(self.run_pair("Sandbox", "Isolation boundary", 0.66), [])     # alike, but no shared word of 4+ letters
        self.assertEqual(self.run_pair("Prompt injection", "Prompt design", 0.5), [])   # shared word, cards too far apart


class MissingKeyTests(unittest.TestCase):
    def test_a_401_says_what_is_needed_and_the_command_fails_with_it(self):
        class Broken(FakeIndex):
            def embed_text(self, text):
                raise RuntimeError("HTTP Error 401: Unauthorized")

        result = search_concepts(site(), Broken(), "no such name")
        self.assertTrue(result["embeddingKeyProblem"])
        for phrase in ("OPENAI_API_KEY", "signed-in editor lane has no embedding key", "references search", "follow-up"):
            self.assertIn(phrase, result["indexNote"])
        from papyrus_content.command_runner import Principal, StaffReads

        with mock.patch("papyrus_content.concept_search.default_provider", return_value=Broken()):
            answer = StaffReads(site()).knowledge_concept_search(Principal("staff", "editor"), query="no such name")
        self.assertIn("OPENAI_API_KEY", answer["indexNote"])


if __name__ == "__main__":
    unittest.main()
