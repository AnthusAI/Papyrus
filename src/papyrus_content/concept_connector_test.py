"""Concept management over the connector: an editor's session creates a Concept, describes it, gives it a page and tags a Story, with no AWS (PPY-e8c509).

The hosted handlers run against a stand-in for the site that answers the site's own mutations (createEditorConcept, applyKnowledgeReview, storyCommand) and records them."""

from __future__ import annotations

import copy
import json

import pytest

from papyrus_content import concept_pages, section_concepts
from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.concept_tags import tag_with_concepts
from papyrus_content.knowledge_snapshot.actors import decode_review
from papyrus_content.signed_in_concepts_test import Site as BaseSite

AGENT = Principal("staff", "sub-1", is_agent=True)
EDITOR = Principal("staff", "sub-2")
READER = Principal("reader", "sub-3")
NOW = "2026-12-15T10:00:00Z"


class Site(BaseSite):
    """The signed-in stand-in with rows that change: concepts are created and reviewed as the site's mutations would, and the page publish is recorded."""

    def __init__(self) -> None:
        super().__init__()
        from papyrus_content import signed_in_concepts_test as base

        self.rows = {row["id"]: {**copy.deepcopy(row), "updatedAt": NOW, "versionNumber": 1} for row in base.NODES}
        self.published_pages: list[str] = []

    def _all(self):
        return list(self.rows.values())

    def get_record(self, model, record_id):
        return copy.deepcopy(self.rows.get(record_id)) if model == "SemanticNode" else None

    def list_by_index(self, index, key, **_):
        if index == "entityLabelsByName":
            return super().list_by_index(index, key)
        field = {"semanticNodesByLineage": "lineageId", "semanticNodesByNodeKey": "nodeKey"}[index]
        return [copy.deepcopy(row) for row in self._all() if row.get(field) == key]

    def list_records(self, model):
        return [copy.deepcopy(row) for row in self._all()]

    safe_list_records = list_records

    def graphql(self, query, variables=None):
        field = query.split("{", 1)[1].split("(", 1)[0].strip()
        variables = dict(variables or {})
        if field == "createEditorConcept":
            from papyrus_content.entity_labels.primary import primary_rows

            slug = section_concepts.concept_slug(variables["name"])
            row = {"id": f"semantic-node-editor_concept--{slug}-v1", "lineageId": f"semantic-node-editor_concept--{slug}", "versionState": "current", "versionNumber": 1,
                   "nodeKey": f"editor_concept--{slug}", "nodeKind": "editor_concept", "displayName": variables["displayName"], "status": "accepted", "aliases": [], "updatedAt": NOW}
            self.rows[row["id"]] = row
            self.labels += primary_rows(row, "en", tenant_id=None, now=NOW)
            self.calls.append((field, variables))
            return {field: {"ok": True, "lineageId": row["lineageId"], "nodeKey": row["nodeKey"], "displayName": row["displayName"], "nodeKind": "editor_concept"}}
        if field == "applyKnowledgeReview":
            patches = json.loads(variables["patches"])
            self.calls.append((field, variables))
            for patch in patches:
                expected = dict(patch["expected"])
                row = self.rows[expected["id"]]
                if expected.get("expectedUpdatedAt") not in (None, row.get("updatedAt")):
                    raise ValueError("stale_revision: The row changed.")
            for patch in patches:
                self.rows[patch["expected"]["id"]].update({key: value for key, value in patch["expected"].items() if key != "expectedUpdatedAt"})
            return {field: {"ok": True, "applied": len(patches), "origin": "cli"}}
        if field == "storyCommand":
            arguments = json.loads(variables["input"])
            self.calls.append((field, arguments))
            self.published_pages.append(arguments["arguments"]["concept"])
            return {field: json.dumps({"ok": True, "outcome": "published", "pageKey": "x"})}
        return super().graphql(query, variables)


@pytest.fixture
def site(monkeypatch):
    fake = Site()
    monkeypatch.setattr("papyrus_content.signed_in_concepts.on_signed_in_lane", lambda client: True)
    return fake


def run(site, principal, words, arguments):
    return run_command(principal, words, arguments, staff=StaffReads(site))


def test_an_agent_editor_session_creates_a_concept_with_names_and_words_over_the_connector(site):
    result = run(site, AGENT, "knowledge concepts create", {"name": "Post-quantum cryptography", "aliases": "PQC; quantum-safe cryptography", "description": "Encryption built to resist quantum computers."})
    concept = result["concept"]
    assert result["created"] is True and concept["nodeKey"] == "editor_concept--post-quantum-cryptography"
    assert concept["aliases"] == ["PQC", "quantum-safe cryptography"] and concept["description"] == "Encryption built to resist quantum computers."
    row = site.rows["semantic-node-editor_concept--post-quantum-cryptography-v1"]
    assert decode_review(row["changeReason"]).description_edited_by.actor == "ai"   # an agent's words are recorded as the agent's
    assert [name for name, _ in site.calls if name in ("createEditorConcept", "applyKnowledgeReview")] == ["createEditorConcept", "applyKnowledgeReview"]   # one create, one review write
    again = run(site, AGENT, "knowledge concepts create", {"name": "Post-quantum cryptography"})
    assert again["created"] is False and len([call for call in site.calls if call[0] == "createEditorConcept"]) == 1


def test_a_concept_cannot_take_an_alias_another_concept_holds(site):
    with pytest.raises(InvalidArgument, match="already names editor_concept--confinement-problem"):
        run(site, AGENT, "knowledge concepts create", {"name": "Quantum computing", "aliases": "boxing"})


def test_a_reader_and_a_session_with_no_rights_are_refused_and_nothing_is_written(site):
    for principal in (READER, Principal("staff", "")):
        with pytest.raises((ToolForbidden, InvalidArgument, ValueError)):
            run(site, principal, "knowledge concepts create", {"name": "Quantum computing"})
    assert [name for name, _ in site.calls] == []
    assert "semantic-node-editor_concept--quantum-computing-v1" not in site.rows


def test_set_page_yes_records_the_decision_and_publishes_the_page_and_no_does_not(site):
    run(site, AGENT, "knowledge concepts set-page", {"concept": "containment", "set": "yes"})
    assert site.published_pages == ["editor_concept--containment"]
    marks = decode_review(site.rows["semantic-node-editor_concept--containment-v1"]["changeReason"])
    assert marks.page_given_by is not None and marks.page_given_by.actor == "ai"
    run(site, EDITOR, "knowledge concepts set-page", {"concept": "confinement problem", "set": "no", "actor": "human"})
    assert site.published_pages == ["editor_concept--containment"]
    assert decode_review(site.rows["semantic-node-editor_concept--confinement-problem-v1"]["changeReason"]).page_taken_by.actor == "human"


def test_an_agent_describes_and_accepts_a_description_and_the_record_says_it_was_an_agent(site):
    run(site, AGENT, "knowledge concepts describe", {"concept": "containment", "text": "Keeping a system inside its limits."})
    assert decode_review(site.rows["semantic-node-editor_concept--containment-v1"]["changeReason"]).description_edited_by.actor == "ai"   # published as AI-edited
    run(site, AGENT, "knowledge concepts accept-description", {"concept": "containment"})   # an agent in an editor's session accepts too (Ryan 12-14)
    assert decode_review(site.rows["semantic-node-editor_concept--containment-v1"]["changeReason"]).description_edited_by.actor == "ai"
    run(site, EDITOR, "knowledge concepts accept-description", {"concept": "containment", "actor": "human"})
    assert decode_review(site.rows["semantic-node-editor_concept--containment-v1"]["changeReason"]).description_edited_by.actor == "human"


# --- the page, the tag and the checklist, from stored data --------------------------------------------------------------------------------------------

from procedures.newsroom.tests.fake_client import FakeAuthoringClient  # noqa: E402


def concept_node(slug, name, status="accepted", reason=None, kind="editor_concept"):
    return {"id": f"node-{slug}", "lineageId": f"semantic-node-{kind}--{slug}", "versionNumber": 1, "versionState": "current", "nodeKey": f"{kind}--{slug}", "nodeKind": kind,
            "displayName": name, "aliases": [], "status": status, "changeReason": reason, "updatedAt": NOW}


def story_site(*nodes):
    return FakeAuthoringClient({
        "Item": [{"id": "item-big-v1", "lineageId": "item-big", "versionNumber": 1, "versionState": "current", "headline": "Big", "title": "Big", "stage": "published",
                  "slug": "big", "type": "article", "section": "news"}],
        "PublishedItem": [], "SemanticNode": list(nodes), "SemanticRelation": [],
    })


def publisher(site):
    """What the site's publish does to the stored data: the page is live, with its entityKey in the front matter."""
    calls = []

    def publish(arguments, actor, approver):
        calls.append(arguments["id"])
        item = site.get_record("Item", arguments["id"])
        site.tables["PublishedItem"][arguments["id"]] = {"id": f"published-{arguments['id']}", "sourceItemId": arguments["id"], "type": "wiki_page", "typeStatus": "wiki_page#published",
                                                          "metadata": item["metadata"]}
        return {"ok": True, "changed": True, "versionNumber": 1}

    publish.calls = calls
    return publish


def decided_no():
    from papyrus_content.knowledge_snapshot.actors import Actor, ReviewMarks

    return ReviewMarks().replace(page_taken_by=Actor("human", "Ryan", "2026-12-15")).encode()


def test_a_tag_of_a_concept_with_no_page_publishes_its_page_and_the_tag_then_shows():
    site = story_site(concept_node("quantum-computing", "Quantum computing"))
    publish = publisher(site)
    result = tag_with_concepts(site, "story", "big", ["quantum-computing"], actor="agent:1", provenance="derived",
                               publish_page=lambda node: concept_pages.publish_concept_page(site, node, actor="agent:1", publish=publish))
    row = result["concepts"][0]
    assert row["outcome"] == "write" and row["pagePublished"] is True and row["publicPage"] is True and "warning" not in row
    assert publish.calls == ["item-wiki-quantum-computing"]
    page = site.tables["Item"]["item-wiki-quantum-computing"]
    assert "entityKey: quantum-computing" in page["metadata"] and "actor: ai" in page["metadata"]   # the page carries the stamp its words earn
    assert [r["shows"] for r in concept_pages.story_tag_report(site, "item-big")] == [True]


def test_an_explicit_no_page_keeps_the_choice_and_the_answer_says_the_tag_will_not_show():
    site = story_site(concept_node("bitcoin", "Bitcoin", reason=decided_no()))
    publish = publisher(site)
    result = tag_with_concepts(site, "story", "big", ["bitcoin"], actor="agent:1", provenance="derived",
                               publish_page=lambda node: concept_pages.publish_concept_page(site, node, actor="agent:1", publish=publish))
    row = result["concepts"][0]
    assert publish.calls == [] and row["publicPage"] is False
    assert "will not show on the live Story page" in row["warning"] and "set-page editor_concept--bitcoin --set yes" in row["warning"]


def test_tagging_again_gives_an_existing_page_less_tag_its_page():
    site = story_site(concept_node("quantum-computing", "Quantum computing"))
    publish = publisher(site)
    page = lambda node: concept_pages.publish_concept_page(site, node, actor="agent:1", publish=lambda *a: {"ok": True})   # noqa: E731 - the first tag finds the page unpublished
    tag_with_concepts(site, "story", "big", ["quantum-computing"], actor="agent:1", provenance="derived", publish_page=page)
    assert [r["shows"] for r in concept_pages.story_tag_report(site, "item-big")] == [False]
    again = tag_with_concepts(site, "story", "big", ["quantum-computing"], actor="agent:1", provenance="derived",
                              publish_page=lambda node: concept_pages.publish_concept_page(site, node, actor="agent:1", publish=publish))
    assert again["concepts"][0]["outcome"] == "exists" and again["concepts"][0]["pagePublished"] is True


def test_the_concepts_step_is_done_only_when_a_tag_shows_on_the_live_page():
    from papyrus_content.story_checklist import ChecklistError, _concepts_rules

    site = story_site(concept_node("quantum-computing", "Quantum computing"), concept_node("google", "Google", kind="organization"))
    with pytest.raises(ChecklistError, match="no Concept tag"):
        _concepts_rules(site, "item-big", "concepts", "done", None)
    tag_with_concepts(site, "story", "big", ["quantum-computing", "organization--google"], actor="agent:1", provenance="derived")
    with pytest.raises(ChecklistError) as caught:
        _concepts_rules(site, "item-big", "concepts", "done", None)
    assert "Quantum computing has no published page" in str(caught.value) and "set-page editor_concept--quantum-computing --set yes" in str(caught.value)
    assert _concepts_rules(site, "item-big", "concepts", "skipped", None) is None   # a skip with a reason is not this rule's
    site.tables["PublishedItem"]["p1"] = {"id": "p1", "type": "wiki_page", "typeStatus": "wiki_page#published", "metadata": json.dumps({"frontMatterYaml": "entityKey: quantum-computing\n"})}
    assert "Quantum computing" in _concepts_rules(site, "item-big", "concepts", "done", None)


def test_a_story_page_shows_a_tag_of_any_kind_of_concept_once_its_page_is_published():
    from papyrus_content.projection.site_relations import read_site_relations
    from procedures.newsroom.tests.test_surfable_site import relation

    google = concept_node("google", "Google", kind="organization")
    client = FakeAuthoringClient({"SemanticNode": [google], "SemanticRelation": [relation("L1", "tagged_with", "semanticNode", google["lineageId"], google["id"])]})
    assert read_site_relations(client, [("item-1", "L1", "2026-12-01")], ["organization--google"]).concepts == {"item-1": ("organization--google",)}
    assert read_site_relations(client, [("item-1", "L1", "2026-12-01")], []).concepts == {}   # no published page: no tag, and the digest changes when the page appears


def test_the_public_page_flag_and_what_the_story_page_shows_never_drift_apart():
    """The flag on a tag (``publicPage``) and the projector's rule read the same key: a flag that says there is a page for a concept the projector would not link is a drift."""
    from papyrus_content.concept_tags import has_public_page
    from papyrus_content.projection.site_relations import read_site_relations
    from procedures.newsroom.tests.test_surfable_site import relation

    for kind, slug, page_key in (("editor_concept", "alpha", "alpha"), ("organization", "google", "organization--google"), ("topic", "openness", "topic--openness")):
        node = concept_node(slug, slug, kind=kind)
        client = FakeAuthoringClient({"SemanticNode": [node], "SemanticRelation": [relation("L1", "tagged_with", "semanticNode", node["lineageId"], node["id"])]})
        for pages in ({page_key}, set()):
            flag = has_public_page(node, pages)
            shown = bool(read_site_relations(client, [("item-1", "L1", "2026-12-01")], pages).concepts)
            assert flag == shown, (kind, pages)
            assert concept_pages.tag_report(node, pages)["shows"] == shown


# --- any kind of Concept: the site's own operation makes it, with the operator command's checks ----------------------------------------------------------

def test_an_agent_creates_a_person_over_the_connector_through_the_sites_operation(site):
    answers = []

    def command(field_site, query, variables=None):
        return None

    original = site.graphql

    def graphql(query, variables=None):
        if "storyCommand" in query:
            arguments = json.loads(variables["input"])
            answers.append(arguments)
            return {"storyCommand": json.dumps({"ok": True, "concept": {"nodeKey": "person--arthur-samuel", "name": "Arthur Samuel", "kind": "person", "aliases": ["A. L. Samuel"], "description": None},
                                                "created": True, "ambiguous": []})}
        return original(query, variables)

    site.graphql = graphql
    result = run(site, AGENT, "knowledge concepts create", {"name": "Arthur Samuel", "kind": "person", "aliases": "A. L. Samuel"})
    assert result["concept"]["nodeKey"] == "person--arthur-samuel" and result["created"] is True
    sent = answers[0]
    assert sent["operation"] == "concept_create" and sent["arguments"]["kind"] == "person" and sent["arguments"]["actorKind"] == "ai"
    assert not [name for name, _ in site.calls if name == "createEditorConcept"]   # no editor Concept was made for a person


def test_a_kind_alone_sends_no_empty_arguments_the_operation_would_refuse(site):
    """``--kind`` with no aliases or description failed with "aliases is a non-empty text": the operation refuses an empty text, so an argument not given is left out."""
    from papyrus_content.story_operations import OPERATIONS, _validate

    answers = []
    original = site.graphql

    def graphql(query, variables=None):
        if "storyCommand" in query:
            answers.append(json.loads(variables["input"]))
            return {"storyCommand": json.dumps({"ok": True, "concept": {"nodeKey": "person--ada", "name": "Ada", "kind": "person", "aliases": [], "description": None}, "created": True, "ambiguous": []})}
        return original(query, variables)

    site.graphql = graphql
    run(site, AGENT, "knowledge concepts create", {"name": "Ada", "kind": "person"})
    sent = answers[0]["arguments"]
    assert all(isinstance(value, str) and value.strip() for value in sent.values()), sent
    assert "aliases" not in sent and "description" not in sent
    _validate(OPERATIONS["concept_create"], sent)   # the site's own check accepts what the connector sent


def test_the_sites_operation_creates_any_kind_with_the_operator_checks():
    from papyrus_content.story_operations import Caller, Refused, Services, _concept_create

    caller, services = Caller("agent:1", None, "cli"), Services()
    site = story_site(concept_node("elon-musk", "Elon Musk", kind="person"))
    made = _concept_create(site, {"name": "Arthur Samuel", "kind": "person", "aliases": "A. L. Samuel", "description": "Coined machine learning.", "actorKind": "ai"}, caller, services)
    assert made["created"] is True and made["concept"]["nodeKey"] == "person--arthur-samuel" and made["concept"]["aliases"] == ["A. L. Samuel"]
    assert made["concept"]["description"] == "Coined machine learning."
    again = _concept_create(site, {"name": "Arthur Samuel", "kind": "person", "actorKind": "ai"}, caller, services)
    assert again["created"] is False   # found, not made twice
    with pytest.raises(Refused, match="already has one of these names|Elon Musk"):
        _concept_create(site, {"name": "Someone Else", "kind": "person", "aliases": "Elon Musk", "actorKind": "ai"}, caller, services)


def test_distinct_from_reaches_the_sites_operation_from_the_connector(site):
    sent = []
    original = site.graphql

    def graphql(query, variables=None):
        if "storyCommand" in query:
            sent.append(json.loads(variables["input"])["arguments"])
            return {"storyCommand": json.dumps({"ok": True, "concept": {"nodeKey": "person--musk", "name": "Musk", "kind": "person", "aliases": [], "description": None}, "created": True, "ambiguous": []})}
        return original(query, variables)

    site.graphql = graphql
    run(site, AGENT, "knowledge concepts create", {"name": "Musk", "kind": "person", "distinctFrom": ["person--elon-musk", "person--ted-musk"]})
    assert sent[0]["distinctFrom"] == "person--elon-musk; person--ted-musk"
