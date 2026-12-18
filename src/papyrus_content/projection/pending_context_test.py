from types import SimpleNamespace

from papyrus_content.public_id_claims import CLAIM_MODEL
from papyrus_content.publishing import published_item_id_for

from .model import ItemSummary, ProjectedItem
from .pending_context import MAX_DEPENDENCIES, MAX_SECONDARY_ROWS_PER_KEY, pending_article_context


def test_pending_context_only_reads_immediate_targets_even_when_some_are_missing():
    target = ItemSummary("primary-v5", "article", None, "primary", "articles/primary/index.html", 5, "Primary", None, {}, (), None, lineage_id="primary")
    origin = "https://publication.example"
    text = "[@missing] [Known](/articles/abcdef03/) [Missing](/articles/abcdef02/) [Foreign](https://unrelated.example/articles/abcdef01/)"
    expected = {
        ("semanticRelationsBySubjectState", "item#primary#current"): [
            {"predicate": "see_also", "objectKind": "item", "objectLineageId": "related"},
            {"predicate": "uses_evidence", "objectKind": "reference", "objectId": "missing-reference"},
            {"predicate": "uses_evidence", "objectKind": "reference", "objectId": "ref"},
        ],
        ("semanticRelationsByObjectState", "item#primary#current"): [
            {"predicate": "see_also", "subjectKind": "item", "subjectLineageId": "missing-peer"},
        ],
        ("semanticRelationsByObjectState", "reference#ref-lineage#current"): [
            {"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": "related", "metadata": '{"role":"based_on"}'},
        ],
    }
    keyed = []

    class Client:
        tenant_id = "site"
        index_many = True  # relation capability marker; only the bounded path may use the index

        def index_first_pages(self, name, keys, *, limit, fields):
            assert limit == (MAX_SECONDARY_ROWS_PER_KEY if keys[0].startswith("reference#") else MAX_DEPENDENCIES)
            assert fields and "frontMatter" not in fields
            return {key: expected.pop((name, key)) for key in keys}

        def get_many(self, model, ids):
            keyed.append((model, ids))
            if model == CLAIM_MODEL:
                return {"site#abcdef03": {"itemLineageId": "related"}}
            if model == "Reference":
                return {"ref": {"id": "ref", "lineageId": "ref-lineage", "sourceUri": "https://source.example/report", "title": "A source", "curationStatus": "accepted"}}
            if model == "PublishedItem":
                return {published_item_id_for("related"): {"type": "article", "status": "published", "tenantId": "site", "itemLineageId": "related"}}
            raise AssertionError((model, ids))

    related = ItemSummary("related-v1", "article", None, "related", "articles/related/index.html", 1, "Related", None, {}, (), None, lineage_id="related")
    source = SimpleNamespace(extra_types=(), _summary=lambda row: related, load_item=lambda item: None, load_spime=lambda summary: None)
    site = pending_article_context(source, Client(), ProjectedItem(target, text), origin)
    assert not expected  # no traversing from related Story (nor looking for missing IDs in lists)
    assert keyed == [
        ("Reference", ["missing-reference", "ref"]),
        (CLAIM_MODEL, ["site#abcdef03", "site#abcdef02"]),
        ("PublishedItem", [published_item_id_for("related"), published_item_id_for("missing-peer")]),
    ]
    assert tuple(item.item_id for item in site.items) == ("primary-v5", "related-v1")
    assert site.relations.related == {"primary-v5": ("related-v1",)}
    assert site.relations.based_on == {"source.example/report": ("related-v1",)}
    assert site.relations.references["primary-v5"][0]["referenceId"] == "ref"


def test_citation_only_uses_current_accepted_exact_reference_and_only_visible_public_peer():
    from dataclasses import replace

    from papyrus_content.ids import reference_lineage_id_for
    from papyrus_content.reference_intake_validation import source_url_intake_digest

    endpoint = "https://graphql.example/graphql"
    url = "https://source.example/opinion"
    corpus = "knowledge-corpus-site"
    lineage = reference_lineage_id_for(corpus, f"url-{source_url_intake_digest(endpoint, corpus, url)}")
    entry = {"URL": url}
    target = ItemSummary("main-v5", "article", None, "main", "articles/main/index.html", 5, "Main", None, {"citations": {"cause": entry}}, (), None, lineage_id="main")
    peer = replace(target, item_id="live-v7", lineage_id="peer", output_path="articles/peer/index.html")
    index_log = []

    class Client:
        tenant_id = None
        index_many = True

        def index_first_pages(self, index, keys, *, limit, fields):
            index_log.append((index, keys))
            assert limit == (MAX_DEPENDENCIES if keys[0] == "item#main#current" else MAX_SECONDARY_ROWS_PER_KEY)
            assert fields and "frontMatter" not in fields
            if index == "knowledgeCorporaByRoleAndName":
                return {"canonical": [{"id": corpus, "role": "canonical"}]}
            if index == "referencesByLineageAndVersion":
                assert keys == [lineage]
                base = {"lineageId": lineage, "corpusId": corpus, "sourceUri": url}
                return {lineage: [
                    {**base, "id": "wrong-corpus", "corpusId": "other", "versionState": "current", "curationStatus": "accepted"},
                    {**base, "id": "old", "versionState": "superseded", "curationStatus": "accepted"},
                    {**base, "id": "ref", "versionState": "current", "curationStatus": "accepted"},
                ]}
            if keys == [f"reference#{lineage}#current"]:
                return {keys[0]: [
                    {"predicate": "uses_evidence", "subjectKind": "item", "subjectLineageId": subject, "metadata": '{"role":"based_on"}'}
                    for subject in ("newer-draft", "foreign", "peer")
                ]}
            assert keys == ["item#main#current"]
            return {}

        def get_many(self, model, ids):
            assert model == "PublishedItem"  # no ordinary Items (draft reads), no URL or Reference table scan
            assert ids == [published_item_id_for(key) for key in ("newer-draft", "foreign", "peer")]
            return {
                published_item_id_for("foreign"): {"itemLineageId": "foreign", "type": "article", "status": "published", "tenantId": "other"},
                published_item_id_for("peer"): {"itemLineageId": "peer", "type": "article", "status": "published"},
            }

    source = SimpleNamespace(extra_types=(), _summary=lambda row: peer, load_item=lambda item: None, load_spime=lambda summary: None)
    site = pending_article_context(source, Client(), ProjectedItem(target, "Read the decision.[@cause]"), "https://publication.example", endpoint)
    assert site.relations.based_on == {"source.example/opinion": ("live-v7",)}
    assert site.relations.references == {}  # a citation-only source is not added as a relation
    assert len(index_log) == 5


def test_batched_graphql_first_pages_never_follow_continuations(monkeypatch):
    from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient

    client = PapyrusGraphQLAuthoringClient("https://graphql.example/graphql", site_tenant=False)
    calls = []

    def batch(query, variables):
        calls.append(variables)
        assert "items { id }" in query
        return {alias.replace("k", "r"): {"items": [{"id": key}], "nextToken": "more"} for alias, key in variables.items()}

    monkeypatch.setattr(client, "graphql", batch)

    def unexpected(*_args, **_kwargs):
        raise AssertionError("a bounded preview followed a pagination token")

    monkeypatch.setattr(client, "_index_pages_after", unexpected)
    keys = [f"item#story-{n}#current" for n in range(32)]
    rows = client.index_first_pages("semanticRelationsBySubjectState", keys, limit=32, fields="id")
    assert list(rows) == keys
    assert len(calls) == 2
