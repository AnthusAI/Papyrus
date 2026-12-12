"""A concept's page lists the stories and References tagged with it: the tag rows are written by the real tagging functions into an
in-memory store, read back through the snapshot's own loaders and built into the snapshot files."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.knowledge_snapshot.commands import require_placed_pages, url_resolver  # noqa: E402
from papyrus_content.knowledge_snapshot.loaders import published_items  # noqa: E402
from papyrus_content.knowledge_snapshot.builder import build_files, entity_file  # noqa: E402
from papyrus_content.knowledge_snapshot.loaders import entity_node, links_and_relations, relations_of_nodes  # noqa: E402
from papyrus_content.knowledge_snapshot.model import KIND_REFERENCE_DOCUMENT, KnowledgeData, PublishedItem, SnapshotOptions  # noqa: E402
from papyrus_content.reference_links import LEGACY_CONCEPT_TAG_PREDICATE, link_concept, link_item_concept  # noqa: E402

SNAPSHOT_DAY = date(2026, 12, 7)
PUBLISHED_AT = "2026-12-04T15:00:00Z"
EDITOR = "Grace Editor"


class InMemoryRelationStore:
    def __init__(self) -> None:
        self.records_by_model_and_id: dict[tuple[str, str], dict] = {}

    def get_record(self, model: str, record_id: str):
        return self.records_by_model_and_id.get((model, record_id))

    def upsert(self, model: str, record: dict) -> str:
        outcome = "update" if (model, record["id"]) in self.records_by_model_and_id else "create"
        self.records_by_model_and_id[(model, record["id"])] = dict(record)
        return outcome

    def list_by_index(self, index: str, key: str):
        return []

    def relations(self):
        return [record for (model, _), record in self.records_by_model_and_id.items() if model == "SemanticRelation"]

    def list_semantic_relations_by_subject_state(self, state_key: str):
        return [row for row in self.relations() if row.get("subjectStateKey") == state_key]

    def list_semantic_relations_by_object_state(self, state_key: str):
        return [row for row in self.relations() if row.get("objectStateKey") == state_key]


def concept_tag_world(context):
    if not hasattr(context, "concept_tag_store"):
        context.concept_tag_store = InMemoryRelationStore()
        context.concept_tag_items = []
        context.concept_tag_story_rows = []
        context.concept_tag_expected_urls = {}
        context.concept_tag_nodes = {}
    return context.concept_tag_store


@given('an accepted editor concept "{name}" with the hashtag "{hashtag}"')
def step_accepted_editor_concept(context, name, hashtag):
    concept_tag_world(context)
    node_key = f"editor_concept--{hashtag}"
    context.concept_tag_nodes[name] = {
        "id": f"semantic-node-{node_key}-v1", "lineageId": f"semantic-node-{node_key}", "versionNumber": 1, "versionState": "current",
        "nodeKey": node_key, "nodeKind": "editor_concept", "displayName": name, "status": "accepted",
    }


def story_row(name: str, title: str, status: str) -> dict:
    return {
        "id": f"published-{name}", "sourceItemId": f"item-{name}-v3", "itemLineageId": f"item-{name}", "versionNumber": 3, "type": "article",
        "status": status, "slug": name_slug(title), "section": "articles", "title": title, "aliases": [], "publishedAt": PUBLISHED_AT,
        "metadata": json.dumps({"projection": {"frontMatter": {"title": title}, "pageTitle": title}}),
    }


def name_slug(title: str) -> str:
    return "-".join(title.lower().split())


class StubClient:
    def __init__(self, rows):
        self.rows = rows

    def list_published_item_summaries(self):
        return self.rows


class SitePlacingArticles:
    """The site's projector: an article's page is ``/articles/<slug>/``."""

    policy = None

    def item_page_paths(self, summary):
        return (f"{summary.section}/{summary.slug}/index.html",)


class SitePlacingNothing:
    policy = None

    def item_page_paths(self, summary):
        return ()


@given('a published story "{name}" titled "{title}" at "{url}"')
def step_published_story(context, name, title, url):
    concept_tag_world(context)
    context.concept_tag_story_rows.append(story_row(name, title, "published"))
    context.concept_tag_expected_urls[name] = url


@given('a draft story "{name}" titled "{title}"')
def step_draft_story(context, name, title):
    concept_tag_world(context)
    context.concept_tag_story_rows.append(story_row(name, title, "draft"))


def story_record(name: str) -> dict:
    return {"id": f"item-{name}-v3", "lineageId": f"item-{name}", "versionNumber": 3}


@given('the story "{name}" is tagged with "{concept}" by a signed-in editor')
def step_story_tagged(context, name, concept):
    link_item_concept(concept_tag_world(context), f"item-{name}", context.concept_tag_nodes[concept], "human", actor=EDITOR, story=story_record(name))


@given('the story "{name}" is tagged with "{concept}" under the older name "{predicate}"')
def step_story_tagged_with_legacy_name(context, name, concept, predicate):
    assert predicate == LEGACY_CONCEPT_TAG_PREDICATE
    link_item_concept(concept_tag_world(context), f"item-{name}", context.concept_tag_nodes[concept], "human", actor=EDITOR, story=story_record(name),
                      predicate=LEGACY_CONCEPT_TAG_PREDICATE)


@given('the story "{name}" has a tag for "{concept}" that a person rejected')
def step_story_tag_rejected(context, name, concept):
    store = concept_tag_world(context)
    link_item_concept(store, f"item-{name}", context.concept_tag_nodes[concept], "human", actor=EDITOR, story=story_record(name))
    for row in store.relations():
        node_lineage = row["objectLineageId"]
        row.update({"relationState": "rejected", "subjectStateKey": f"item#item-{name}#rejected", "objectStateKey": f"semanticNode#{node_lineage}#rejected"})


@given('a Reference document "{name}" titled "{title}" is tagged with "{concept}" by a signed-in editor')
def step_reference_tagged(context, name, title, concept):
    store = concept_tag_world(context)
    store.upsert("Reference", {"id": f"reference-{name}", "lineageId": f"reference-{name}", "versionNumber": 1, "versionState": "current"})
    context.concept_tag_items.append(PublishedItem(key=f"reference-{name}", item_id=f"reference-{name}", title=title, url=f"https://example.org/{name}",
                                                   published_at=PUBLISHED_AT, kind=KIND_REFERENCE_DOCUMENT))
    link_concept(store, f"reference-{name}", context.concept_tag_nodes[concept], "human", actor=EDITOR)


@when("the knowledge snapshot is built from the stored tags")
def step_build_snapshot(context):
    store = concept_tag_world(context)
    node_rows = list(context.concept_tag_nodes.values())
    links, relations = links_and_relations(relations_of_nodes(store, node_rows))
    stories = published_items(StubClient(context.concept_tag_story_rows).list_published_item_summaries(), url_resolver(SitePlacingArticles()))
    for name, expected in context.concept_tag_expected_urls.items():  # the projector places each story where the feature says its page is
        assert next(item.url for item in stories if item.key == f"item-{name}") == expected, [(item.key, item.url) for item in stories]
    data = KnowledgeData(items=(*stories, *context.concept_tag_items), nodes=tuple(entity_node(row) for row in node_rows), links=tuple(links), relations=tuple(relations))
    context.snapshot_files = build_files(data, SnapshotOptions(as_of=SNAPSHOT_DAY))


@then('the snapshot has an entity file "{key}" with {count:d} item')
def step_entity_file_with_items(context, key, count):
    file = context.snapshot_files.get(entity_file(key))
    assert file is not None, f"no entity file for {key}; files: {sorted(context.snapshot_files)}"
    assert file["itemCount"] == count, file
    context.snapshot_entity = file


@then('its related coverage lists "{title}" at "{url}"')
def step_related_coverage(context, title, url):
    related = [(item.get("title"), item.get("url")) for item in context.snapshot_entity["relatedItems"]]
    assert (title, url) in related, related


@then('the snapshot has no entity file "{key}"')
def step_no_entity_file(context, key):
    assert entity_file(key) not in context.snapshot_files, sorted(context.snapshot_files)


@then('its related coverage does not list "{title}"')
def step_related_coverage_excludes(context, title):
    titles = [item.get("title") for item in context.snapshot_entity["relatedItems"]]
    assert title not in titles, titles


@given("the site's projector places no page for any published story")
def step_projector_places_nothing(context):
    concept_tag_world(context)
    context.concept_tag_projector = SitePlacingNothing()


@when("the published stories are loaded for the snapshot")
def step_load_published_stories(context):
    context.concept_tag_refusal = None
    try:
        require_placed_pages(published_items(StubClient(context.concept_tag_story_rows).list_published_item_summaries(), url_resolver(context.concept_tag_projector)))
    except ValueError as error:
        context.concept_tag_refusal = str(error)


@then("the load is refused with a message about the site's static directory")
def step_load_refused(context):
    assert context.concept_tag_refusal and "--static-dir" in context.concept_tag_refusal, context.concept_tag_refusal
