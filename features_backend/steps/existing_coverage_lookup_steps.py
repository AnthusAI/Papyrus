"""Steps for features_backend/stories/existing-coverage-lookup.feature (PPY-1ef7bb). In memory: the real search-document stream consumer and reader, the real command
runner and command line, a stored cluster context in a fake bucket. No network, no AWS, no model."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ranked_discovery_support import BUCKET, SearchSite  # noqa: E402

from papyrus_content import topic_context, topic_runs  # noqa: E402
from papyrus_content.command_runner import ToolError  # noqa: E402
from papyrus_content.topic_dry_run import vector_key  # noqa: E402

CONSOLE = "https://news.example.test/newsroom"
STUFF_LEAD = ("Stuff, the New Zealand publisher, built a system that treated an updated police release as a fresh story, the failure the Reuters Institute described for AI "
              "newsrooms such as the one in Tucson")
RELATIONS, VERSIONS = "semanticRelationsByObjectState", "itemVersionsLightByLineage"
CLUSTER_VECTOR = [1.0, 0.0]


class CoverageClient:
    """The site's API as far as the lookup needs it, on top of the search document's client: link rows, Story versions and Reference records."""

    tenant_id = None
    endpoint = "https://site.example/graphql"

    def __init__(self):
        self.relations: dict[str, list[dict]] = {}
        self.versions: dict[str, list[dict]] = {}
        self.references: dict[str, dict] = {}

    def primary_language(self) -> str:
        return "en"

    def get_record(self, model, record_id):
        return self.references.get(record_id) if model == "Reference" else None

    def index_many(self, index, keys, *, limit=100):
        source = self.relations if index == RELATIONS else self.versions
        return {key: source.get(key, []) for key in keys}

    def list_by_index(self, index, key, **options):
        return []


class World(SearchSite):
    def __init__(self):
        super().__init__()
        self.client = CoverageClient()
        self.vectors: dict[str, list[float]] = {}
        self.built()
        self.reference_title = "Reuters Institute report"
        self.lead_embedder = None
        self.embedded: list[str] = []

    def staff(self, groups=("editor",)):
        staff = super().staff(groups)
        staff.lead_embedder = self.lead_embedder
        staff.vector_data_reader = lambda keys: [{"key": key, "data": {"float32": self.vectors[key]}} for key in keys if key in self.vectors]
        return staff

    def add_published(self, lineage, title, dek, body, stars=None, **fields):
        self.add_story(lineage, title=title, deck=dek, bodyMarkus=body, stage="published", status="published", publishedAt="2026-11-20T10:00:00Z", starRating=stars, **fields)
        self.client.versions[lineage] = [{"versionNumber": 1, "status": "published", "stage": "published", "headline": title, "starRating": stars}]

    def link(self, reference, story, role="cited"):
        self.client.relations.setdefault(f"reference#{reference}#current", []).append(
            {"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": story, "metadata": json.dumps({"role": role})})

    def add_corpus_reference(self, lineage="reuters-report", title="Reuters Institute report", text="How AI newsrooms handle automation and corrections."):
        row = self.add_reference(lineage, text, title=title, curationStatus="accepted", cardSummary=text)
        self.client.references[lineage] = {**row, "lineageId": lineage}
        return row

    def store_context(self, topics):
        store = topic_runs.Store(self.s3, BUCKET)
        store.put(topic_runs.PREFIX + "context/topics-1.json", {"version": topic_context.CONTEXT_VERSION, "runId": "topics-1", "analysisCreatedAt": "2026-12-01T00:00:00Z",
                                                                 "createdAt": "2026-12-02T00:00:00Z", "topics": topics, "outcome": "ok"})
        store.put(topic_context.latest_context_key(None), {"runId": "topics-1"})


def _world(context) -> World:
    if getattr(context, "coverage_world", None) is None:
        context.coverage_world = World()
        patch = mock.patch.dict("os.environ", {"PAPYRUS_CONSOLE_URL": CONSOLE})
        patch.start()
        context.add_cleanup(patch.stop)
    return context.coverage_world


def _call(context, groups=("editor",), **arguments):
    context.answer, context.error = None, None
    try:
        context.answer = _world(context).call("stories coverage", groups=groups, **arguments)
    except ToolError as error:
        context.error = error


def _hit(context, title):
    return next((hit for hit in context.answer["hits"] if hit["title"] == title), None)


@given('a newsroom that published "Vibe Journalism" about the Tucson newsroom case and the Reuters Institute reporting, and is drafting a Story on automated news desks')
def _(context):
    world = _world(context)
    world.add_published("vibe", "Vibe Journalism", "A Tucson newsroom let a model draft the news, and the Reuters Institute found readers could not tell.",
                        "The Tucson newsroom published model-written articles. The Reuters Institute reported that audiences distrust automated reporting. "
                        "Police releases were rewritten by the system without a person checking them.", stars=4, section="analysis")
    world.add_story("desk-draft", title="Automated news desks and their corrections", deck="How automated desks republish an updated release as a new story.",
                    bodyMarkus="An automated system republishes each police release it receives.", stage="reporting", status="draft")
    world.client.versions["desk-draft"] = [{"versionNumber": 1, "status": "draft", "stage": "reporting", "headline": "Automated news desks and their corrections"}]
    world.add_corpus_reference()
    world.link("reuters-report", "vibe")


@given("an unrelated published Story about vegetable gardens")
def _(context):
    _world(context).add_published("garden", "Growing tomatoes", "Raised beds, compost and watering through a dry summer.", "Plant seedlings in spring and mulch the soil.", stars=3)


@given("a newsroom whose search document is not built")
def _(context):
    world = _world(context)
    world.s3.objects.clear()   # the shards and the built marker are gone: the document was never built
    world.add_corpus_reference()


@given('a newsroom with a stored cluster context in which a cluster holds "Vibe Journalism" and an older Story "Robots at the metro desk" that shares no word with the lead')
def _(context):
    world = _world(context)
    world.add_published("vibe", "Vibe Journalism", "A Tucson newsroom let a model draft the news.", "The Tucson newsroom published model-written articles.", stars=4)
    world.add_published("robots", "Robots at the metro desk", "Years ago a city paper tried machines on the night shift.", "Typesetters watched the presses hum.", stars=2, section="history")
    world.add_corpus_reference()
    world.store_context([{"topicId": 3, "label": "Automation in newsrooms", "centre": CLUSTER_VECTOR, "extent": 0.9, "accepted": 12, "measured": 12, "pending": 0,
                          "stories": [{"storyLineageId": "vibe", "title": "Vibe Journalism", "stars": 4}, {"storyLineageId": "robots", "title": "Robots at the metro desk", "stars": 2}]}])


@given('a Reference "Reuters Institute report" in the corpus with a stored summary vector inside that cluster')
def _(context):
    world = _world(context)
    world.vectors[vector_key("reuters-report")] = [0.98, 0.02]
    if not any(row["lineageId"] == "reuters-report" for row in world.reader.entries("references")):
        world.add_corpus_reference()


@when('an agent checks coverage for the lead "{text}"')
def _(context, text):
    _call(context, text=text)


@when('an agent checks coverage for the Reference "{lineage}"')
def _(context, lineage):
    _call(context, reference=lineage)


@when('an agent checks coverage for the address of the Reference "{title}"')
def _(context, title):
    _call(context, url="https://example.org/reuters-report/")   # a trailing slash does not make it another page


@when('an agent checks coverage for the address "{url}"')
def _(context, url):
    _call(context, url=url)


@when("an agent checks coverage with no lead")
def _(context):
    _call(context)


@when('a reader checks coverage for the lead "{text}"')
def _(context, text):
    from papyrus_content.command_runner import ToolForbidden

    try:
        _call(context, groups=("reader",), text=text)
    except ToolForbidden as error:
        context.error = error


@when('an editor runs "papyrus stories coverage" with the Stuff lead on the command line')
def _(context):
    context.status, context.out, context.err = _world(context).cli("stories", "coverage", STUFF_LEAD)


@then('the first listed Story is the published "{title}" with its dek and a link')
def _(context, title):
    assert context.error is None, context.error
    first = context.answer["hits"][0]
    assert first["title"] == title and first["published"] is True, first
    assert "Tucson" in first["covers"], first
    assert first["console"].startswith(CONSOLE + "/stories/"), first


@then("its evidence names the keywords it shares and the Reuters Institute Reference both rest on")
def _(context):
    evidence = {item["source"]: item for item in context.answer["hits"][0]["evidence"]}
    assert {"tucson", "reuters"} <= set(evidence["keyword"]["matched"]), evidence
    assert evidence["references"]["referenceLineageId"] == "reuters-report" and evidence["references"]["referenceTitle"] == "Reuters Institute report", evidence


@then("the draft about automated news desks is listed and marked as a draft")
def _(context):
    draft = _hit(context, "Automated news desks and their corrections")
    assert draft is not None and draft["published"] is False and draft["stage"] == "reporting", context.answer["hits"]


@then("the Story about vegetable gardens is not listed")
def _(context):
    assert _hit(context, "Growing tomatoes") is None, context.answer["hits"]


@then("the topic clusters were NOT CHECKED because no cluster context is stored, and nothing was embedded")
def _(context):
    topics = context.answer["sources"]["topics"]
    assert topics["checked"] is False and "papyrus topics context" in topics["error"], topics
    assert "topics" in context.answer["notChecked"] and "NOT CHECKED: topics" in context.answer["summary"], context.answer["summary"]


@then("the topic clusters were checked and the Reference was placed inside the cluster")
def _(context):
    assert context.error is None, context.error
    topics = context.answer["sources"]["topics"]
    assert topics["checked"] is True and topics["run"] == "topics-1", topics
    assert topics["placements"] == [{"via": "Reference reuters-report", "referenceLineageId": "reuters-report", "topicId": 3, "label": "Automation in newsrooms",
                                     "similarity": topics["placements"][0]["similarity"], "inside": True}], topics


@then('"{title}" is listed with the topic cluster as its only evidence')
def _(context, title):
    hit = _hit(context, title)
    assert hit is not None, context.answer["hits"]
    assert [item["source"] for item in hit["evidence"]] == ["topics"] and hit["evidence"][0]["label"] == "Automation in newsrooms", hit
    assert hit["stars"] == 2 and hit["section"] == "history", hit   # an older Story of another Section, any wording


@then("the check is refused as not found and says to give the page's text as the lead instead")
def _(context):
    assert context.error is not None and context.error.code == "not_found" and "text as the lead" in str(context.error), (context.answer, context.error)


@then("the keyword source is NOT CHECKED with the search-document error")
def _(context):
    assert context.error is None, context.error
    keyword = context.answer["sources"]["keyword"]
    assert keyword["checked"] is False and "Search is not built" in keyword["error"], keyword


@then("the summary says NOT CHECKED and tells the agent not to record no prior coverage")
def _(context):
    summary = context.answer["summary"]
    assert "NOT CHECKED: keyword" in summary and "do not record no prior coverage" in summary, summary
    assert "every source was checked" not in summary, summary


@then("no source claims to have found nothing")
def _(context):
    for name, state in context.answer["sources"].items():
        assert state["checked"] is False and "found" not in state, (name, state)   # a failed source has no count to read as zero
    assert context.answer["hits"] == [] and context.answer["total"] == 0


@then("the topic clusters were NOT CHECKED and the error names papyrus topics context")
def _(context):
    topics = context.answer["sources"]["topics"]
    assert topics["checked"] is False and "papyrus topics context" in topics["error"], topics
    assert "do not record no prior coverage" in context.answer["summary"], context.answer["summary"]


@then("the check is refused as an invalid argument asking for exactly one lead")
def _(context):
    assert context.error is not None and context.error.code == "invalid_argument" and "exactly one lead" in str(context.error), (context.answer, context.error)


@then("the printed lines list the hit with its evidence and a NOT CHECKED source line for the topic clusters")
def _(context):
    assert context.status == 0, context.err
    lines = [line.split("\t") for line in context.out.splitlines()]
    assert any(columns[0] == "hit" and "Vibe Journalism" in columns for columns in lines), context.out
    assert any(columns[:2] == ["evidence", columns[1]] and columns[1].startswith("keywords") for columns in lines), context.out
    assert any(columns[:3] == ["source", "topics", "NOT CHECKED"] for columns in lines), context.out
    assert any(columns[:3] == ["source", "keyword", "checked"] for columns in lines), context.out


@then("the check is refused, saying finding Stories is for editors and admins")
def _(context):
    assert context.error is not None and "editors and admins" in str(context.error), (context.answer, context.error)


@given("the lead's embedding is made by the site's embedding model")
def _(context):
    from papyrus_content.lead_embedding import LeadEmbedding

    world = _world(context)

    def embed(text):
        world.embedded.append(text)
        return LeadEmbedding(list(CLUSTER_VECTOR), "text-embedding-3-small", 1_000_000, 0.02)

    world.lead_embedder = embed


@given('the lead\'s embedding fails with "{message}"')
def _(context, message):
    from papyrus_content.lead_embedding import EmbeddingUnavailable

    def fail(text):
        raise EmbeddingUnavailable(message)

    _world(context).lead_embedder = fail


@given("the lead's embedding is made by a model with a different dimension")
def _(context):
    from papyrus_content.lead_embedding import LeadEmbedding

    _world(context).lead_embedder = lambda text: LeadEmbedding([0.1, 0.2, 0.3], "another-model", 5, 0.0)


@then("the lead was embedded once with the summary vectors' model and its text")
def _(context):
    assert context.error is None, context.error
    assert _world(context).embedded == ["Algorithms drafting overnight bulletins for a regional broadcaster"], _world(context).embedded
    assert context.answer["sources"]["topics"]["embedding"]["model"] == "text-embedding-3-small"


@then("the topic clusters were checked and the lead's text was placed inside the cluster")
def _(context):
    topics = context.answer["sources"]["topics"]
    assert topics["checked"] is True and topics["withoutVector"] == [], topics
    assert [(p["via"], p["topicId"], p["inside"]) for p in topics["placements"]] == [("the lead's text", 3, True)], topics


@then("the topic source reports the embedding's model, tokens and cost")
def _(context):
    assert context.answer["sources"]["topics"]["embedding"] == {"model": "text-embedding-3-small", "tokens": 1_000_000, "costUsd": 0.02}


@then("the lead was not embedded")
def _(context):
    assert _world(context).embedded == []
    assert "embedding" not in context.answer["sources"]["topics"]


@then('the topic clusters were NOT CHECKED and the error says "{message}"')
def _(context, message):
    assert context.error is None, context.error
    topics = context.answer["sources"]["topics"]
    assert topics["checked"] is False and message in topics["error"], topics
    assert "topics" in context.answer["notChecked"] and "do not record no prior coverage" in context.answer["summary"]


@then('"{title}" is left out of the list')
def _(context, title):
    assert _hit(context, title) is None, context.answer["hits"]
