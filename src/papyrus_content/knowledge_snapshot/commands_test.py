from __future__ import annotations

import copy
import json
from collections import Counter
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from papyrus_content.projection.writers import LocalDirectoryWriter

from . import commands
from . import review_drivers_test as drivers
from .builder import CLUSTERS_FILE, INDEX_FILE
from .cluster_records import cluster_proposal_id, decode_metadata
from .actors import decode_review
from .loaders import description_state
from .weeks import week_label, week_number


class FakeClient:
    def __init__(self, published_rows):
        self.published_rows = published_rows
        self.rows: dict[str, dict[str, dict]] = {}
        self.writes: list[tuple[str, str, str]] = []
        self.requests: Counter = Counter()  # reads by kind, so a test can say what a run did not ask for

    def list_published_item_summaries(self):
        self.requests["list"] += 1
        return copy.deepcopy(self.published_rows)

    def list_records(self, model):
        self.requests["list"] += 1
        return copy.deepcopy(list(self.rows.get(model, {}).values()))

    def get_record(self, model, record_id):
        self.requests["get"] += 1
        row = self.rows.get(model, {}).get(record_id)
        return copy.deepcopy(row)

    consumer = False  # True: a change of a SemanticNode reaches the stream consumer (the name rows and match keys a create looks Concepts up by)

    def primary_language(self):
        return "en"

    def enable_stream_consumer(self):
        """Run the SemanticNode stream consumer (name rows, match keys) on every change of a Concept, as the site does."""
        self.consumer = True
        self.rows.setdefault("EditorialCheckSettings", {})["settings"] = {"id": "settings", "settings": json.dumps({"languages": {"primary": "en", "enabled": ["en"]}})}

    def _consume(self, old, new):
        if self.consumer:
            from ..entity_labels.stream import handle_changes

            handle_changes([{"event": "MODIFY" if old else "INSERT", "old": old, "new": copy.deepcopy(new)}], self, now="2026-11-10T00:00:00Z")

    def create_record(self, model, payload):
        self.writes.append(("create", model, payload["id"]))
        self.rows.setdefault(model, {})[payload["id"]] = copy.deepcopy(payload)
        if model == "SemanticNode":
            self._consume(None, self.rows[model][payload["id"]])

    def delete_record(self, model, record_id):
        self.writes.append(("delete", model, record_id))
        del self.rows[model][record_id]

    def create_record_if_absent(self, model, payload):
        """The conditional create a new Story's public id claim makes (public_id_claims.claim_new_story)."""
        if payload["id"] in self.rows.get(model, {}):
            return False
        self.create_record(model, payload)
        return True

    def update_record(self, model, payload):
        self.writes.append(("update", model, payload["id"]))
        old = copy.deepcopy(self.rows[model][payload["id"]])
        self.rows[model][payload["id"]].update(copy.deepcopy(payload))
        if model == "SemanticNode":
            self._consume(old, self.rows[model][payload["id"]])

    def upsert(self, model, payload):
        if payload["id"] in self.rows.get(model, {}):
            self.update_record(model, payload)
        else:
            self.create_record(model, payload)

    def _relations_by(self, field, state):
        return copy.deepcopy([row for row in self.rows.get("SemanticRelation", {}).values() if row.get(field) == state])

    def list_semantic_relations_by_object_state(self, state):
        self.requests["index"] += 1
        return self._relations_by("objectStateKey", state)

    def list_semantic_relations_by_subject_state(self, state):
        self.requests["index"] += 1
        return self._relations_by("subjectStateKey", state)

    INDEXES = {
        "itemsByLineageAndVersion": ("Item", "lineageId"),
        "referencesByLineageAndVersion": ("Reference", "lineageId"),
        "referenceAttachmentsByReferenceLineageAndSortKey": ("ReferenceAttachment", "referenceLineageId"),
        "entityLabelsByEntity": ("EntityLabel", "entityKey"),
        "entityLabelsByName": ("EntityLabel", "nameKey"),
        "conceptMatchKeysByKey": ("ConceptMatchKey", "matchKey"),
        "conceptMatchKeysByEntity": ("ConceptMatchKey", "entityId"),
        "semanticNodesByLineage": ("SemanticNode", "lineageId"),
        "semanticNodesByNodeKey": ("SemanticNode", "nodeKey"),
    }

    def list_by_index(self, index_name, key, **_kwargs):
        self.requests["index"] += 1
        model, field = self.INDEXES[index_name]
        return copy.deepcopy([row for row in self.rows.get(model, {}).values() if row.get(field) == key])

    def list_reference_attachments_by_lineage(self, reference_lineage_id):
        return self.list_by_index("referenceAttachmentsByReferenceLineageAndSortKey", reference_lineage_id)


def published_row(name: str, published_at: str, entities=(), tags=()):
    front_matter = {"title": name, "entities": [{"kind": kind, "name": entity} for kind, entity in entities], "tags": list(tags)}
    return {
        "id": f"published-lineage-{name}",
        "sourceItemId": f"item-{name}",
        "itemLineageId": f"lineage-{name}",
        "versionNumber": 1,
        "type": "article",
        "status": "published",
        "slug": name,
        "section": "posts",
        "title": name.title(),
        "aliases": [],
        "publishedAt": published_at,
        "metadata": json.dumps({"projection": {"frontMatter": front_matter, "pageTitle": name.title()}}),
    }


class Projector:
    policy = None

    def item_page_paths(self, summary):
        return (f"{summary.section}/{summary.slug}/index.html",)


@pytest.fixture
def client(monkeypatch):
    rows = [
        published_row("alpha", "2026-10-13T08:00:00Z", entities=[("task", "Voice cloning"), ("maker", "Some Lab")], tags=["decision-models"]),
        published_row("beta", "2026-10-06T08:00:00Z", entities=[("task", "voice  CLONING")]),
        published_row("gamma", "2026-09-01T08:00:00Z", entities=[("task", "Code completion")]),
        published_row("draft-like", "2026-10-13T08:00:00Z"),
    ]
    fake = FakeClient(rows)
    monkeypatch.setattr(commands, "create_authoring_client", lambda *args, **kwargs: (fake, {}))
    return fake


def run(function, *flags) -> None:
    function(list(flags))


def today_utc() -> str:
    return commands.today()


def tern_marks(row) -> dict:
    marks = decode_review(row["changeReason"])
    return {"acceptedBy": marks.accepted_by.to_dict() if marks.accepted_by else None}


def test_publish_run_dry_run_writes_nothing_then_apply_is_idempotent(client, capsys):
    run(commands.knowledge_publish_run)
    out = capsys.readouterr().out
    assert "dry-run" in out and "nodesCreated\t3" in out and "linksFrontMatter\t4" in out
    assert client.writes == []

    run(commands.knowledge_publish_run, "--apply")
    capsys.readouterr()
    assert len([write for write in client.writes if write[1] == "SemanticNode"]) == 3
    assert len([write for write in client.writes if write[1] == "SemanticRelation"]) == 4
    nodes = {row["nodeKey"]: row for row in client.rows["SemanticNode"].values()}
    assert sorted(nodes) == ["maker--some-lab", "task--code-completion", "task--voice-cloning"]
    assert all(row["status"] == "accepted" for row in nodes.values())

    before = len(client.writes)
    run(commands.knowledge_publish_run, "--apply", "--json")
    plan = json.loads(capsys.readouterr().out)
    assert set(plan["changes"]) <= {"SemanticNode:noop", "SemanticRelation:noop"}
    assert len(client.writes) == before


def test_front_matter_links_are_confirmed_and_resolve_by_case_and_space(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    relations = list(client.rows["SemanticRelation"].values())
    voice = next(row for row in client.rows["SemanticNode"].values() if row["nodeKey"] == "task--voice-cloning")
    to_voice = [row for row in relations if row["objectId"] == voice["id"]]
    assert {row["subjectLineageId"] for row in to_voice} == {"lineage-alpha", "lineage-beta"}
    for row in to_voice:
        assert (row["predicate"], row["subjectKind"], row["objectKind"]) == ("mentions", "item", "semanticNode")
        assert json.loads(row["metadata"]) == {"confirmed": True, "kind": "knowledge.item_mention", "linkSource": "front_matter"}


def test_removing_an_entity_from_front_matter_supersedes_its_link(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    capsys.readouterr()
    client.published_rows[1] = published_row("beta", "2026-10-06T08:00:00Z")
    run(commands.knowledge_publish_run, "--apply")
    states = {row["subjectLineageId"]: row["relationState"] for row in client.rows["SemanticRelation"].values() if row["objectId"].endswith("voice-cloning-v1")}
    assert states == {"lineage-alpha": "current", "lineage-beta": "superseded"}


def test_a_generated_node_named_in_front_matter_becomes_accepted_and_a_rejected_one_is_left_alone(client, capsys):
    generated = {"id": "semantic-node-graph-1", "lineageId": "semantic-node-graph-1", "versionNumber": 1, "versionState": "current", "nodeKey": "x:y:z", "nodeKind": "task", "displayName": "Code Completion", "aliases": [], "status": "generated"}
    rejected = {**generated, "id": "semantic-node-graph-2", "lineageId": "semantic-node-graph-2", "displayName": "Some Lab", "nodeKind": "maker", "status": "rejected"}
    client.rows["SemanticNode"] = {row["id"]: row for row in (generated, rejected)}
    run(commands.knowledge_publish_run, "--apply")
    out = capsys.readouterr().out
    assert client.rows["SemanticNode"]["semantic-node-graph-1"]["status"] == "accepted"
    assert client.rows["SemanticNode"]["semantic-node-graph-2"]["status"] == "rejected"
    assert "rejected entity" in out
    assert not any(row["objectId"] == "semantic-node-graph-2" for row in client.rows["SemanticRelation"].values())


def write_run_directory(directory: Path, *, run_id="run-2026-10-19") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    weeks = [week_label(week_number(date(2026, 10, 19)) - offset) for offset in range(7, -1, -1)]
    identity_cluster = {"successor_uids": [], "topic_id": 0, "predecessor_uids": []}
    (directory / "identity.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "analysis_id": "topic-identity",
                "run_id": run_id,
                "previous_run_id": None,
                "generated_at": "2026-10-19T06:00:00Z",
                "threshold": 0.5,
                "trends_snapshot_id": "trends-1",
                "series_iso_weeks": weeks,
                "document_count": 3,
                "outlier_document_count": 0,
                "cluster_count": 2,
                "event_counts": {"new": 1, "continued": 1},
                "clusters": [
                    {**identity_cluster, "uid": "tc-1", "event": "new", "label": "0_voice_clone", "member_item_count": 2, "member_item_ids": ["item-alpha", "item-beta"],
                     "top_terms": ["voice", "clone", "audio", "tts"], "first_seen": "2026-10-19", "earliest_published_at": "2026-10-06T08:00:00Z", "weekly_series": [0, 0, 0, 0, 0, 0, 1, 1]},
                    {**identity_cluster, "uid": "tc-2", "topic_id": 1, "event": "continued", "label": "1_code", "member_item_count": 1, "member_item_ids": ["item-gamma"],
                     "top_terms": ["code"], "first_seen": "2026-08-01", "earliest_published_at": "2026-09-01T08:00:00Z", "weekly_series": [1, 1, 1, 1, 1, 1, 1, 1]},
                ],
                "gone": [],
            }
        ),
        encoding="utf-8",
    )
    (directory / "trends.json").write_text(
        json.dumps(
            {
                "analysis_id": "topic-governance",
                "snapshot_id": "trends-1",
                "weekly_bins": {
                    "bin": "weekly", "weeks": 8, "as_of": "2026-10-19", "iso_weeks": weeks, "week_starts": [], "undated_items": 0,
                    "discovered_topics": [
                        {"topic_id": 0, "label": "voice", "counts": [0, 0, 0, 0, 0, 0, 1, 1]},
                        {"topic_id": 1, "label": "code", "counts": [2, 2, 2, 2, 2, 2, 2, 2]},
                    ],
                    "canonical_topics": [],
                },
            }
        ),
        encoding="utf-8",
    )
    (directory / "entities.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "vocabulary": {"publication": "shipped", "version": 1, "hash": "abc"},
                "backend": {"id": "jev", "model": "jev-1.13.0"},
                "summary": {},
                "items": [
                    {
                        "item_id": "item-alpha",
                        "entities": [
                            {"id": "e1", "kind": "model", "text": "Tern 3", "state": "proposed", "entity_key": None, "span": {"start": 4, "end": 10}, "score": 0.9},
                            {"id": "e2", "kind": "model", "text": "tern  3", "state": "proposed", "entity_key": None, "span": {"start": 40, "end": 47}, "score": 0.8},
                            {"id": "e3", "kind": "maker", "text": "Some Lab", "state": "resolved", "entity_key": "maker--some-lab", "span": {"start": 0, "end": 8}, "score": 1.0},
                        ],
                        "relations": [{"id": "r1", "type": "made_by", "subject": "e1", "object": "e3", "state": "proposed", "span": {"start": 0, "end": 20}, "score": 0.7}],
                    },
                    {
                        "item_id": "item-beta",
                        "entities": [{"id": "e1", "kind": "model", "text": "Tern 3", "state": "resolved", "entity_key": "model--tern-3", "span": {"start": 1, "end": 7}, "score": 1.0}],
                        "relations": [],
                    },
                    {"item_id": "item-unknown", "entities": [{"id": "e1", "kind": "model", "text": "Ghost", "state": "proposed", "entity_key": None, "span": None, "score": 0.5}], "relations": []},
                ],
            }
        ),
        encoding="utf-8",
    )
    return directory


def run_flags(directory: Path) -> tuple[str, ...]:
    return ("--identity", str(directory / "identity.json"), "--trends", str(directory / "trends.json"), "--entities", str(directory / "entities.json"))


def test_publish_run_imports_clusters_and_extractor_entities_and_is_idempotent(client, tmp_path, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), "--corpus-key", "shipped", "--category-set", "set-1", "--apply")
    out = capsys.readouterr().out
    assert "clustersNew\t2" in out and "extractorItemsNotPublished\t1" in out
    proposals = client.rows["SteeringProposal"]
    proposal = proposals[cluster_proposal_id("tc-1")]
    assert (proposal["proposalKind"], proposal["status"], proposal["graphEntityId"], proposal["categorySetId"]) == ("topic_cluster", "proposed", "tc-1", "set-1")
    assert proposal["evidenceItemIds"] == ["item-alpha", "item-beta"]
    metadata = decode_metadata(proposal["summary"])
    assert metadata["event"] == "new" and metadata["topTerms"] == ["voice", "clone", "audio", "tts"] and sum(metadata["weeklySeries"].values()) == 2
    generated = [row for row in client.rows["SemanticNode"].values() if row["status"] == "generated"]
    assert [row["nodeKey"] for row in generated] == ["model--tern-3"]
    extractor_links = [row for row in client.rows["SemanticRelation"].values() if json.loads(row["metadata"])["linkSource"] == "extractor"]
    assert sorted(row["subjectLineageId"] for row in extractor_links) == ["lineage-alpha", "lineage-beta"]
    assert all(json.loads(row["metadata"])["confirmed"] is False for row in extractor_links)
    some_lab_links = [row for row in client.rows["SemanticRelation"].values() if row["subjectLineageId"] == "lineage-alpha" and row["objectId"].endswith("some-lab-v1")]
    assert len(some_lab_links) == 1 and json.loads(some_lab_links[0]["metadata"])["confirmed"] is True

    before = len(client.writes)
    run(commands.knowledge_publish_run, *run_flags(run_dir), "--corpus-key", "shipped", "--category-set", "set-1", "--apply", "--json")
    plan = json.loads(capsys.readouterr().out)
    assert {key.split(":")[1] for key in plan["changes"]} == {"noop"}
    assert len(client.writes) == before


def test_a_continued_cluster_keeps_its_status_and_name(client, tmp_path, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    flags = (*run_flags(run_dir), "--corpus-key", "shipped", "--category-set", "set-1", "--apply")
    run(commands.knowledge_publish_run, *flags)
    pid = cluster_proposal_id("tc-1")
    client.rows["SteeringProposal"][pid].update({"status": "accepted", "displayName": "Voice cloning", "reviewedBy": "ai", "reviewedAt": "2026-10-20T00:00:00Z"})
    write_run_directory(tmp_path / "run", run_id="run-2026-10-26")
    run(commands.knowledge_publish_run, *flags)
    proposal = client.rows["SteeringProposal"][pid]
    assert (proposal["status"], proposal["displayName"], proposal["reviewedBy"]) == ("accepted", "Voice cloning", "ai")
    assert decode_metadata(proposal["summary"])["runId"] == "run-2026-10-26"


def test_clusters_need_a_corpus(client, tmp_path):
    run_dir = write_run_directory(tmp_path / "run")
    with pytest.raises(ValueError, match="corpus"):
        run(commands.knowledge_publish_run, *run_flags(run_dir))


def snapshot_context(out: Path):
    return SimpleNamespace(writer=LocalDirectoryWriter(out), projector=Projector(), invalidate=None)


def test_entity_review_then_snapshot_end_to_end(client, tmp_path, monkeypatch, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), "--corpus-key", "shipped", "--category-set", "set-1", "--apply")
    capsys.readouterr()
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    out = tmp_path / "site"

    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    index = json.loads((out / INDEX_FILE).read_text())
    assert sorted(entity["key"] for entity in index["entities"]) == ["maker--some-lab", "task--code-completion", "task--voice-cloning"]
    assert "model--tern-3" not in {entity["key"] for entity in index["entities"]}

    run(drivers.knowledge_entities_list, "--status", "generated", "--counts")
    listing = capsys.readouterr().out
    assert "model--tern-3" in listing and "0 confirmed\t2 unconfirmed" in listing

    run(drivers.knowledge_entities_accept, "--actor", "ai", "--key", "model--tern-3")
    run(commands.knowledge_entities_rename, "--actor", "ai", "--key", "model--tern-3", "--name", "Tern-3")
    run(commands.knowledge_entities_describe, "--key", "task--voice-cloning", "--text", "Copying a voice from a short sample.", "--actor", "human", "--actor-name", "Ada")
    tern = next(row for row in client.rows["SemanticNode"].values() if row["nodeKey"] == "model--tern-3")
    assert (tern["status"], tern["displayName"], tern["aliases"]) == ("accepted", "Tern-3", ["Tern 3"])
    voice = next(row for row in client.rows["SemanticNode"].values() if row["nodeKey"] == "task--voice-cloning")
    assert description_state(voice)[0] == "reviewed"
    assert tern_marks(tern)["acceptedBy"] == {"actor": "ai", "name": None, "on": today_utc()}

    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19", "--json")
    index = json.loads((out / INDEX_FILE).read_text())
    keys = {entity["key"]: entity for entity in index["entities"]}
    assert keys["model--tern-3"]["itemCount"] == 2 and keys["model--tern-3"]["name"] == "Tern-3"
    assert index["conceptOfTheWeek"]["key"] == "task--voice-cloning"
    entity = json.loads((out / "_data/knowledge/entities/task--voice-cloning.json").read_text())
    assert entity["relatedItems"][0]["url"] == "/posts/alpha/"
    assert entity["description"] == {"state": "reviewed", "editedBy": {"actor": "human", "name": "Ada", "on": today_utc()}}
    assert keys["model--tern-3"]["acceptedBy"] == {"actor": "ai", "name": None, "on": today_utc()}
    first = {path.name: path.read_bytes() for path in (out / "_data/knowledge").rglob("*.json")}
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    assert {path.name: path.read_bytes() for path in (out / "_data/knowledge").rglob("*.json")} == first
    assert "0 written" in capsys.readouterr().out.splitlines()[-1]


def test_reject_removes_an_entity_from_the_snapshot_and_orphan_files_are_deleted(client, tmp_path, monkeypatch, capsys):
    run(commands.knowledge_publish_run, "--apply")
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    out = tmp_path / "site"
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    assert (out / "_data/knowledge/entities/maker--some-lab.json").exists()
    run(drivers.knowledge_entities_reject, "--actor", "ai", "--key", "maker--some-lab")
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    assert not (out / "_data/knowledge/entities/maker--some-lab.json").exists()


def test_snapshot_clusters_use_the_category_name(client, tmp_path, monkeypatch, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), "--corpus-key", "shipped", "--category-set", "set-1", "--apply")
    pid = cluster_proposal_id("tc-1")
    key = client.rows["SteeringProposal"][pid]["categoryKey"]
    client.rows["SteeringProposal"][pid]["status"] = "accepted"
    client.rows["Category"] = {
        "cat-1": {"id": "cat-1", "versionState": "current", "status": "accepted", "categorySetId": "set-1", "categoryKey": key, "displayName": "Voice cloning", "parentCategoryKey": None}
    }
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    out = tmp_path / "site"
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19", "--beats-category-set", "set-1")
    clusters = json.loads((out / CLUSTERS_FILE).read_text())
    assert [(row["uid"], row["name"], row["state"]) for row in clusters["clusters"]] == [("tc-1", "Voice cloning", "new")]
    assert clusters["runId"] == "run-2026-10-19"
    beats = json.loads((out / INDEX_FILE).read_text())["beats"]
    assert [(beat["key"], beat["itemCount"]) for beat in beats] == [(key, 2)]


def test_beats_from_a_scoring_style_config(client, tmp_path, monkeypatch):
    run(commands.knowledge_publish_run, "--apply")
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    config = tmp_path / "scoring.json"
    config.write_text(json.dumps({"topics": {"decision-models": {"label": "Decision models", "path": "/topics/decision-models/"}}}))
    out = tmp_path / "site"
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19", "--beats-config", str(config))
    beats = json.loads((out / INDEX_FILE).read_text())["beats"]
    assert beats == [{"key": "decision-models", "name": "Decision models", "href": "/topics/decision-models/", "itemCount": 1, "series8": [0, 0, 0, 0, 0, 0, 1, 0], "topEntities": ["maker--some-lab", "task--voice-cloning"]}]


def test_offline_records_snapshot(tmp_path):
    records = {
        "items": [{"key": "l1", "itemId": "i1", "title": "One", "url": "/one/", "publishedAt": "2026-10-13T00:00:00Z"}],
        "nodes": [{"id": "n1", "lineageId": "n1", "versionState": "current", "nodeKey": "task--demo", "nodeKind": "task", "displayName": "Demo", "status": "accepted"}],
        "relations": [
            {"id": "r1", "predicate": "mentions", "subjectKind": "item", "objectKind": "semanticNode", "subjectLineageId": "l1", "objectLineageId": "n1", "metadata": json.dumps({"confirmed": True})}
        ],
    }
    file = tmp_path / "records.json"
    file.write_text(json.dumps(records))
    run(commands.knowledge_snapshot, "--records", str(file), "--out", str(tmp_path / "out"), "--as-of", "2026-10-19")
    index = json.loads((tmp_path / "out" / INDEX_FILE).read_text())
    assert [entity["key"] for entity in index["entities"]] == ["task--demo"]


def test_snapshot_needs_a_destination_and_a_valid_cluster_mode(client):
    with pytest.raises(ValueError, match="--out"):
        run(commands.knowledge_snapshot)
    with pytest.raises(ValueError, match="hide or unnamed"):
        run(commands.knowledge_snapshot, "--out", "x", "--unaccepted-clusters", "all")


def test_entity_review_refuses_unknown_keys_and_duplicate_names(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    with pytest.raises(ValueError, match="No entity"):
        run(drivers.knowledge_entities_accept, "--actor", "ai", "--key", "nope")
    with pytest.raises(ValueError, match="already has the name"):
        run(commands.knowledge_entities_rename, "--actor", "ai", "--key", "task--voice-cloning", "--name", "code completion")
    capsys.readouterr()
    run(commands.knowledge_entities_rename, "--actor", "ai", "--key", "task--voice-cloning", "--name", "Voice cloning", "--dry-run")
    assert "nothing to change" in capsys.readouterr().out


def test_reproject_runs_the_site_projection_after_the_files_are_written(client, tmp_path, monkeypatch, capsys):
    run(commands.knowledge_publish_run, "--apply")
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    seen = []

    class Report:
        ok = True
        errors: list = []

        def to_dict(self):
            return {"written": 5, "deleted": 0, "invalidated": 0}

    def fake_project_all(context):
        seen.append(sorted(path.name for path in (tmp_path / "site" / "_data" / "knowledge").rglob("index.json")))
        return Report()

    monkeypatch.setattr(commands, "project_all", fake_project_all)
    run(commands.knowledge_snapshot, "--out", str(tmp_path / "site"), "--as-of", "2026-10-19", "--reproject")
    assert seen == [["index.json"]]
    assert "Projected: 5 written" in capsys.readouterr().out


def test_the_reconcile_leaves_the_knowledge_files_alone():
    from papyrus_content.projection.plugins import is_plugin_runtime_key

    assert is_plugin_runtime_key("_data/knowledge/index.json")
    assert is_plugin_runtime_key("posts/_data/knowledge/entities/task--x.json")
    assert is_plugin_runtime_key("_data/reader/items.json")
    assert not is_plugin_runtime_key("posts/knowledge.html")


def node_by_key(client, key):
    return next(row for row in client.rows["SemanticNode"].values() if row["nodeKey"] == key)


def snapshot_to(tmp_path, monkeypatch, *flags, projector=None):
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: SimpleNamespace(writer=LocalDirectoryWriter(Path(options["out"])), projector=projector or Projector(), invalidate=None))
    run(commands.knowledge_snapshot, "--out", str(tmp_path / "site"), "--as-of", "2026-10-19", *flags)
    return tmp_path / "site"


# ------------------------------------------------------------------ who accepted

def test_front_matter_entities_are_recorded_as_accepted_by_the_ai_never_a_person(client, capsys):
    run(commands.knowledge_publish_run, "--apply", "--actor-name", "Research agent")
    for row in client.rows["SemanticNode"].values():
        accepted = decode_review(row["changeReason"]).accepted_by
        assert (accepted.actor, accepted.name, accepted.on) == ("ai", "Research agent", today_utc()) and row["status"] == "accepted"
    before = len(client.writes)
    run(commands.knowledge_publish_run, "--apply", "--json")
    assert len(client.writes) == before


def test_an_accepted_front_matter_node_without_a_record_gets_the_ai_record_but_a_hand_made_node_does_not(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    capsys.readouterr()
    legacy = node_by_key(client, "task--code-completion")
    legacy["changeReason"] = "front-matter entity"
    hand_made = {**legacy, "id": "semantic-node-hand", "lineageId": "semantic-node-hand", "nodeKey": "tool--hand", "displayName": "Hand", "importRunId": "other-run", "changeReason": None}
    client.rows["SemanticNode"].update({legacy["id"]: legacy, hand_made["id"]: hand_made})
    run(commands.knowledge_publish_run, "--apply")
    assert decode_review(client.rows["SemanticNode"][legacy["id"]]["changeReason"]).accepted_by.actor == "ai"
    assert client.rows["SemanticNode"]["semantic-node-hand"]["changeReason"] is None


def test_the_snapshot_publishes_who_accepted_each_entity_and_cluster(client, tmp_path, monkeypatch, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), "--corpus-key", "shipped", "--category-set", "set-1", "--apply", "--actor-name", "Research agent")
    run(drivers.knowledge_clusters_accept, "--uid", "tc-1", "--name", "Voice cloning", "--actor", "ai", "--actor-name", "Topic agent")
    out = snapshot_to(tmp_path, monkeypatch)
    index = json.loads((out / INDEX_FILE).read_text())
    assert {row["acceptedBy"]["actor"] for row in index["entities"]} == {"ai"}
    assert index["entities"][0]["acceptedBy"]["name"] == "Research agent"
    clusters = json.loads((out / CLUSTERS_FILE).read_text())["clusters"]
    assert [(row["uid"], row["name"], row["acceptedBy"]) for row in clusters] == [("tc-1", "Voice cloning", {"actor": "ai", "name": "Topic agent", "on": today_utc()})]


@pytest.mark.parametrize(
    ("function", "extra"),
    [
        (drivers.knowledge_entities_accept, ("--key", "task--voice-cloning")),
        (drivers.knowledge_entities_reject, ("--key", "task--voice-cloning")),
        (commands.knowledge_entities_rename, ("--key", "task--voice-cloning", "--name", "Cloning")),
        (commands.knowledge_entities_describe, ("--key", "task--voice-cloning", "--text", "Copying a voice.")),
        (drivers.knowledge_clusters_accept, ("--uid", "tc-1", "--name", "Voice")),
        (commands.knowledge_clusters_name, ("--uid", "tc-1", "--name", "Voice")),
        (drivers.knowledge_clusters_reject, ("--uid", "tc-1")),
        (drivers.knowledge_relations_accept, ("--id", "x")),
        (drivers.knowledge_relations_reject, ("--id", "x")),
    ],
)
def test_every_review_command_requires_an_actor_with_no_default(client, function, extra):
    with pytest.raises(ValueError, match="requires --actor ai\\|human"):
        run(function, *extra)
    with pytest.raises(ValueError, match="--actor is required"):
        run(function, *extra, "--actor", "robot")
    with pytest.raises(ValueError, match="email"):
        run(function, *extra, "--actor", "human", "--actor-name", "ann@example.org")
    assert client.writes == []


def test_a_description_edited_by_an_ai_is_ai_edited_and_by_a_person_is_reviewed(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    run(commands.knowledge_entities_describe, "--key", "task--voice-cloning", "--text", "Copying a voice.", "--actor", "ai", "--actor-name", "Wiki agent")
    voice = node_by_key(client, "task--voice-cloning")
    state, editor = description_state(voice)
    assert (state, editor.actor, editor.name) == ("ai_edited", "ai", "Wiki agent")
    assert decode_review(voice["changeReason"]).accepted_by.actor == "ai"
    run(commands.knowledge_entities_describe, "--key", "task--voice-cloning", "--text", "Copying a voice from a sample.", "--actor", "human", "--actor-name", "Ada")
    assert description_state(node_by_key(client, "task--voice-cloning"))[0] == "reviewed"


def test_a_person_accepting_after_the_ai_replaces_the_record_and_the_same_actor_twice_changes_nothing(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    capsys.readouterr()
    run(drivers.knowledge_entities_accept, "--key", "task--voice-cloning", "--actor", "human", "--actor-name", "Ada")
    assert decode_review(node_by_key(client, "task--voice-cloning")["changeReason"]).accepted_by.actor == "human"
    capsys.readouterr()
    run(drivers.knowledge_entities_accept, "--key", "task--voice-cloning", "--actor", "human", "--actor-name", "Ada")
    assert "nothing to change" in capsys.readouterr().out


def test_reject_records_who_rejected_and_accept_clears_it(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    run(drivers.knowledge_entities_reject, "--key", "maker--some-lab", "--actor", "human", "--actor-name", "Ada")
    marks = decode_review(node_by_key(client, "maker--some-lab")["changeReason"])
    assert marks.accepted_by is None and marks.rejected_by.name == "Ada"
    run(drivers.knowledge_entities_accept, "--key", "maker--some-lab", "--actor", "ai")
    marks = decode_review(node_by_key(client, "maker--some-lab")["changeReason"])
    assert marks.rejected_by is None and marks.accepted_by.actor == "ai"


# ------------------------------------------------------------------ clusters

CLUSTER_FLAGS = ("--corpus-key", "shipped", "--category-set", "set-1", "--apply")


def test_clusters_are_accepted_named_and_rejected_with_an_actor_and_a_continued_run_keeps_it(client, tmp_path, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), *CLUSTER_FLAGS)
    capsys.readouterr()
    run(drivers.knowledge_clusters_list)
    assert "tc-1\tproposed" in capsys.readouterr().out
    with pytest.raises(ValueError, match="A cluster name is needed"):
        run(drivers.knowledge_clusters_accept, "--uid", "tc-1", "--actor", "ai")
    run(drivers.knowledge_clusters_accept, "--uid", "tc-1", "--name", "Voice cloning", "--actor", "human", "--actor-name", "Ada")
    proposal = client.rows["SteeringProposal"][cluster_proposal_id("tc-1")]
    assert (proposal["status"], proposal["displayName"], proposal["reviewedBy"]) == ("accepted", "Voice cloning", "human:Ada")
    assert decode_metadata(proposal["summary"])["acceptedBy"] == {"actor": "human", "name": "Ada", "on": today_utc()}
    capsys.readouterr()
    run(drivers.knowledge_clusters_accept, "--uid", "tc-1", "--actor", "ai")
    assert "nothing to change" in capsys.readouterr().out
    run(commands.knowledge_clusters_name, "--uid", "tc-1", "--name", "Voice cloning and TTS", "--actor", "ai")
    write_run_directory(tmp_path / "run", run_id="run-2026-10-26")
    run(commands.knowledge_publish_run, *run_flags(run_dir), *CLUSTER_FLAGS)
    proposal = client.rows["SteeringProposal"][cluster_proposal_id("tc-1")]
    metadata = decode_metadata(proposal["summary"])
    assert (proposal["displayName"], metadata["runId"], metadata["acceptedBy"]["name"]) == ("Voice cloning and TTS", "run-2026-10-26", "Ada")
    run(drivers.knowledge_clusters_reject, "--uid", "tc-2", "--actor", "ai")
    assert client.rows["SteeringProposal"][cluster_proposal_id("tc-2")]["status"] == "rejected"
    with pytest.raises(ValueError, match="only a proposed cluster"):
        run(drivers.knowledge_clusters_accept, "--uid", "tc-2", "--name", "Code", "--actor", "ai")
    with pytest.raises(ValueError, match="No cluster"):
        run(drivers.knowledge_clusters_reject, "--uid", "nope", "--actor", "ai")


def test_review_proposal_sends_knowledge_clusters_to_the_command_that_records_the_actor(client, tmp_path, monkeypatch):
    from papyrus_content import categories_commands

    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), *CLUSTER_FLAGS)
    monkeypatch.setattr(categories_commands, "create_authoring_client", lambda *args, **kwargs: (client, {}))
    with pytest.raises(ValueError, match="knowledge proposals approve"):
        categories_commands.categories_review_proposal(["--proposal", cluster_proposal_id("tc-1"), "--action", "accept"])


def test_a_new_cluster_is_judged_by_its_earliest_publication_not_the_run_date(client, tmp_path, monkeypatch):
    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), *CLUSTER_FLAGS)
    run(drivers.knowledge_clusters_accept, "--uid", "tc-1", "--name", "Voice cloning", "--actor", "ai")
    run(drivers.knowledge_clusters_accept, "--uid", "tc-2", "--name", "Code", "--actor", "ai")
    identity = json.loads((run_dir / "identity.json").read_text())
    identity["clusters"][1]["event"] = "new"
    identity["clusters"][1]["earliest_published_at"] = "2026-06-01T00:00:00Z"
    (run_dir / "identity.json").write_text(json.dumps(identity))
    run(commands.knowledge_publish_run, *run_flags(run_dir), *CLUSTER_FLAGS)
    out = snapshot_to(tmp_path, monkeypatch)
    states = {row["uid"]: row["state"] for row in json.loads((out / CLUSTERS_FILE).read_text())["clusters"]}
    assert states == {"tc-1": "new", "tc-2": None}


# ------------------------------------------------------------------ typed entities and relations

def test_a_resolved_mention_links_unconfirmed_unless_confirm_resolved_and_the_node_is_accepted(client, tmp_path, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    run(commands.knowledge_publish_run, *run_flags(run_dir), *CLUSTER_FLAGS)
    to_lab = [row for row in client.rows["SemanticRelation"].values() if row["objectId"].endswith("some-lab-v1") and row["subjectLineageId"] == "lineage-alpha"]
    assert len(to_lab) == 1 and json.loads(to_lab[0]["metadata"])["confirmed"] is True     
    to_tern = [row for row in client.rows["SemanticRelation"].values() if row["objectId"].endswith("tern-3-v1")]
    assert {json.loads(row["metadata"])["confirmed"] for row in to_tern} == {False}
    assert {json.loads(row["metadata"])["extractorState"] for row in to_tern} == {"proposed", "resolved"}


def test_confirm_resolved_confirms_only_resolved_mentions_of_accepted_nodes(client, tmp_path, capsys):
    run(commands.knowledge_publish_run, "--apply")
    run(drivers.knowledge_entities_accept, "--key", "task--code-completion", "--actor", "ai")
    run_dir = write_run_directory(tmp_path / "run")
    entities = json.loads((run_dir / "entities.json").read_text())
    entities["items"][1]["entities"].append({"id": "e2", "kind": "task", "text": "Code completion", "state": "resolved", "entity_key": "task--code-completion", "span": None, "score": 1.0})
    entities["items"][1]["entities"].append({"id": "e3", "kind": "task", "text": "Voice cloning", "state": "proposed", "entity_key": None, "span": None, "score": 0.6})
    (run_dir / "entities.json").write_text(json.dumps(entities))
    flags = ("--entities", str(run_dir / "entities.json"), "--apply", "--confirm-resolved")
    run(commands.knowledge_publish_run, *flags)
    out = capsys.readouterr().out
    assert "linksConfirmedByResolution\t1" in out
    beta_links = {
        json.loads(row["metadata"])["extractorState"]: json.loads(row["metadata"])
        for row in client.rows["SemanticRelation"].values()
        if row["subjectLineageId"] == "lineage-beta" and json.loads(row["metadata"])["linkSource"] == "extractor"
    }
    assert beta_links["resolved"]["confirmed"] is True and beta_links["resolved"]["confirmedBy"]["actor"] == "ai"
    voice_links = [row for row in client.rows["SemanticRelation"].values() if row["subjectLineageId"] == "lineage-beta" and row["objectId"].endswith("voice-cloning-v1")]
    assert [json.loads(row["metadata"])["linkSource"] for row in voice_links] == ["front_matter"]


def test_typed_relations_wait_for_accepted_nodes_then_for_a_reviewer_and_only_accepted_ones_are_neighbours(client, tmp_path, monkeypatch, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    flags = ("--entities", str(run_dir / "entities.json"), "--apply")
    run(commands.knowledge_publish_run, *flags)
    assert "relationsSkippedUnaccepted\t1" in capsys.readouterr().out
    assert not [row for row in client.rows["SemanticRelation"].values() if row["predicate"] == "made_by"]

    run(drivers.knowledge_entities_accept, "--key", "model--tern-3", "--actor", "ai")
    run(commands.knowledge_publish_run, *flags)
    assert "relationsProposed\t1" in capsys.readouterr().out
    run(drivers.knowledge_relations_list)
    listing = capsys.readouterr().out
    relation = next(row for row in client.rows["SemanticRelation"].values() if row["predicate"] == "made_by")
    assert f"{relation['id']}\tproposed\tmade_by" in listing
    assert json.loads(relation["metadata"])["confirmed"] is False and relation["subjectKind"] == relation["objectKind"] == "semanticNode"

    out = snapshot_to(tmp_path, monkeypatch)
    tern = json.loads((out / "_data/knowledge/entities/model--tern-3.json").read_text())
    assert [row for row in tern["neighbours"] if row["relation"] == "made_by"] == []

    run(drivers.knowledge_relations_accept, "--id", relation["id"], "--actor", "human", "--actor-name", "Ada")
    assert json.loads(client.rows["SemanticRelation"][relation["id"]]["metadata"])["acceptedBy"]["name"] == "Ada"
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    tern = json.loads((out / "_data/knowledge/entities/model--tern-3.json").read_text())
    assert [(row["relation"], row["key"]) for row in tern["neighbours"] if row["relation"] == "made_by"] == [("made_by", "maker--some-lab")]

    run(drivers.knowledge_relations_reject, "--id", relation["id"], "--actor", "ai")
    assert json.loads(client.rows["SemanticRelation"][relation["id"]]["metadata"])["confirmed"] is False
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    tern = json.loads((out / "_data/knowledge/entities/model--tern-3.json").read_text())
    assert [row for row in tern["neighbours"] if row["relation"] == "made_by"] == []
    with pytest.raises(ValueError, match="No relation"):
        run(drivers.knowledge_relations_accept, "--id", "missing", "--actor", "ai")


# ------------------------------------------------------------------ base path

class BasedPolicy:
    root = "posts/"

    def key(self, site_key):
        return self.root + site_key

    def path(self, site_path):
        return "/" + self.root + site_path.lstrip("/")

    def url_for_key(self, key):
        return "/" + key.removesuffix("index.html")


class BasedProjector:
    policy = BasedPolicy()

    def item_page_paths(self, summary):
        return (f"posts/{summary.slug}/index.html",)


def test_a_based_site_gets_its_snapshot_under_the_base_path_with_hrefs_under_it(client, tmp_path, monkeypatch):
    run(commands.knowledge_publish_run, "--apply")
    out = snapshot_to(tmp_path, monkeypatch, "--entity-href", "/concepts/{key}/", projector=BasedProjector())
    stored = sorted(path.relative_to(out).as_posix() for path in out.rglob("*.json"))
    assert stored and all(key.startswith("posts/_data/knowledge/") for key in stored)
    index = json.loads((out / "posts/_data/knowledge/index.json").read_text())
    assert {row["href"] for row in index["entities"]} == {f"/posts/concepts/{row['key']}/" for row in index["entities"]}
    entity = json.loads((out / "posts/_data/knowledge/entities/task--voice-cloning.json").read_text())
    assert entity["relatedItems"][0]["url"].startswith("/posts/")
    before = {path: (out / path).read_bytes() for path in stored}
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19", "--entity-href", "/concepts/{key}/")
    assert {path: (out / path).read_bytes() for path in stored} == before


def test_a_template_that_already_names_the_base_path_is_taken_as_written():
    projector = BasedProjector()
    assert commands.based_template(projector, "/posts/concepts/{key}/") == "/posts/concepts/{key}/"
    assert commands.based_template(projector, "https://example.com/{key}") == "https://example.com/{key}"
    assert commands.based_template(Projector(), "/concepts/{key}/") == "/concepts/{key}/"
    assert commands.based_template(projector, None) is None


# ------------------------------------------------------------------ the operator lane

def test_auth_and_amplify_outputs_select_the_lane_and_endpoint_on_purpose_and_are_announced(client, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "user")
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://old.example/graphql")
    outputs = tmp_path / "amplify_outputs.json"
    outputs.write_text(json.dumps({"data": {"url": "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql"}}))
    run(drivers.knowledge_entities_list, "--auth", "iam", "--amplify-outputs", str(outputs), "--status", "all")
    announced = [line for line in capsys.readouterr().err.splitlines() if line.startswith("knowledge\tauth")]
    assert announced == ["knowledge\tauth\tiam\tabc123.appsync-api.us-east-1.amazonaws.com"]
    with pytest.raises(ValueError, match="--auth must be user or iam"):
        run(drivers.knowledge_entities_list, "--auth", "guest")
    with pytest.raises(ValueError, match="Cannot read --amplify-outputs"):
        run(drivers.knowledge_entities_list, "--amplify-outputs", str(tmp_path / "missing.json"))
    outputs.write_text("{}")
    with pytest.raises(ValueError, match="no GraphQL endpoint"):
        run(drivers.knowledge_entities_list, "--amplify-outputs", str(outputs))


# ------------------------------------------------------------------ retype and registry

def test_retype_migrates_the_node_its_links_and_its_relations_and_is_idempotent(client, tmp_path, monkeypatch, capsys):
    run_dir = write_run_directory(tmp_path / "run")
    flags = ("--entities", str(run_dir / "entities.json"), "--apply")
    run(commands.knowledge_publish_run, *flags)
    run(drivers.knowledge_entities_accept, "--key", "model--tern-3", "--actor", "ai")
    run(commands.knowledge_publish_run, *flags)
    capsys.readouterr()
    old = next(row for row in client.rows["SemanticNode"].values() if row["nodeKey"] == "model--tern-3")
    relation = next(row for row in client.rows["SemanticRelation"].values() if row["predicate"] == "made_by")
    run(drivers.knowledge_relations_accept, "--id", relation["id"], "--actor", "ai")

    run(commands.knowledge_entities_retype, "--key", "model--tern-3", "--kind", "model_family", "--actor", "ai", "--actor-name", "Reviewer", "--dry-run")
    assert "dry-run" in capsys.readouterr().out and not [n for n in client.rows["SemanticNode"].values() if n["nodeKey"].startswith("model-family")]

    run(commands.knowledge_entities_retype, "--key", "model--tern-3", "--kind", "model_family", "--actor", "ai", "--actor-name", "Reviewer")
    assert "model--tern-3 -> model-family--tern-3" in capsys.readouterr().out
    nodes = {row["nodeKey"]: row for row in client.rows["SemanticNode"].values()}
    new = nodes["model-family--tern-3"]
    assert (new["status"], new["versionState"], new["displayName"], new["aliases"], new["nodeKind"]) == ("accepted", "current", old["displayName"], old["aliases"], "model_family")
    marks = decode_review(new["changeReason"])
    assert marks.accepted_by.actor == "ai" and marks.retyped_by.to_dict() == {"actor": "ai", "name": "Reviewer", "on": today_utc()}
    superseded = client.rows["SemanticNode"][old["id"]]
    assert (superseded["versionState"], superseded["status"]) == ("superseded", "superseded")

    current = [row for row in client.rows["SemanticRelation"].values() if row["relationState"] == "current"]
    assert not [row for row in current if old["lineageId"] in (row["objectLineageId"], row["subjectLineageId"])]
    moved = [row for row in current if new["lineageId"] in (row["objectLineageId"], row["subjectLineageId"])]
    assert len(moved) == 3
    assert {row["predicate"] for row in moved} == {"mentions", "made_by"}
    assert all(json.loads(row["metadata"]).get("confirmed") is not None for row in moved)
    accepted_relation = next(row for row in moved if row["predicate"] == "made_by")
    assert json.loads(accepted_relation["metadata"])["acceptedBy"]["actor"] == "ai"

    before = len(client.writes)
    with pytest.raises(ValueError, match="No entity"):
        run(commands.knowledge_entities_retype, "--key", "model--tern-3", "--kind", "model_family", "--actor", "ai")
    with pytest.raises(ValueError, match="already of kind"):
        run(commands.knowledge_entities_retype, "--key", "model-family--tern-3", "--kind", "model_family", "--actor", "ai")
    assert len(client.writes) == before

    out = snapshot_to(tmp_path, monkeypatch)
    index = json.loads((out / INDEX_FILE).read_text())
    keys = {entity["key"] for entity in index["entities"]}
    assert "model-family--tern-3" in keys and "model--tern-3" not in keys
    assert not (out / "_data/knowledge/entities/model--tern-3.json").exists()


def test_retype_refuses_the_same_kind_a_taken_key_a_rejected_node_and_needs_an_actor(client, capsys):
    run(commands.knowledge_publish_run, "--apply")
    client.rows["SemanticNode"]["extra"] = {
        "id": "extra", "lineageId": "extra", "versionNumber": 1, "versionState": "current", "nodeKey": "maker--voice-cloning",
        "nodeKind": "maker", "displayName": "Voice cloning", "aliases": [], "status": "generated",
    }
    with pytest.raises(ValueError, match="already of kind"):
        run(commands.knowledge_entities_retype, "--key", "task--voice-cloning", "--kind", "task", "--actor", "ai")
    with pytest.raises(ValueError, match="already holds the key"):
        run(commands.knowledge_entities_retype, "--key", "task--voice-cloning", "--kind", "maker", "--actor", "ai")
    with pytest.raises(ValueError, match="requires --actor ai\\|human"):
        run(commands.knowledge_entities_retype, "--key", "task--voice-cloning", "--kind", "model")
    with pytest.raises(ValueError, match="requires --key"):
        run(commands.knowledge_entities_retype, "--actor", "ai")
    run(drivers.knowledge_entities_reject, "--key", "task--code-completion", "--actor", "ai")
    with pytest.raises(ValueError, match="rejected"):
        run(commands.knowledge_entities_retype, "--key", "task--code-completion", "--kind", "model", "--actor", "ai")


def test_the_registry_holds_every_accepted_node_with_all_its_names_and_drops_ambiguous_aliases(client, tmp_path, capsys):
    def node_row(key, kind, name, aliases, status="accepted"):
        return {"id": f"{key}-v1", "lineageId": key, "versionNumber": 1, "versionState": "current", "nodeKey": key, "nodeKind": kind, "displayName": name, "aliases": aliases, "status": status}

    rows = [
        node_row("maker--mistral-ai", "maker", "Mistral AI", ["Mistral", "mistral  ai", "Mistral-AI", "team@example.org"]),
        node_row("maker--other", "maker", "Other Lab", ["Mistral.", "Other"]),
        node_row("model--gemma-3", "model", "Gemma 3", []),
        node_row("model--generated", "model", "Generated", [], status="generated"),
    ]
    client.rows["SemanticNode"] = {row["id"]: row for row in rows}
    out = tmp_path / "run" / "registry.json"
    run(commands.knowledge_entities_registry, "--out", str(out))
    registry = json.loads(out.read_text())
    assert registry == [
        {"aliases": ["Mistral AI"], "key": "maker--mistral-ai", "kind": "maker"},
        {"aliases": ["Other Lab", "Other"], "key": "maker--other", "kind": "maker"},
        {"aliases": ["Gemma 3"], "key": "model--gemma-3", "kind": "model"},
    ]
    captured = capsys.readouterr()
    assert "3 entities" in captured.out and "'mistral'" in captured.err
    with pytest.raises(ValueError, match="--out"):
        run(commands.knowledge_entities_registry)


def test_a_rename_keeps_the_old_name_so_both_makers_resolve_through_the_registry(client, tmp_path):
    from .registry import build_registry

    run(commands.knowledge_publish_run, "--apply")
    run(commands.knowledge_entities_rename, "--key", "maker--some-lab", "--name", "Some Lab Inc", "--actor", "ai")
    registry, warnings = build_registry(client.list_records("SemanticNode"))
    entry = next(row for row in registry if row["key"] == "maker--some-lab")
    assert entry["aliases"] == ["Some Lab Inc", "Some Lab"] and warnings == []


def test_topic_config_writes_the_vectorizer_with_the_extra_stop_words(tmp_path, monkeypatch):
    import yaml

    from . import topic_config

    monkeypatch.setattr(topic_config, "english_stop_words", lambda: ["the", "and"])
    words = tmp_path / "stop-words.txt"
    words.write_text("# Shipped\ncard\nModels\n\nhugging  face  # two words\n", encoding="utf-8")
    out = tmp_path / "topic-modeling.yml"
    run(commands.knowledge_topic_config, "--out", str(out), "--stop-words", str(words))
    configuration = yaml.safe_load(out.read_text())
    vectorizer = configuration["bertopic_analysis"]["vectorizer"]
    listed = set(vectorizer["stop_words"])
    assert vectorizer["ngram_range"] == [1, 2]
    assert {"the", "and", "card", "models", "hugging", "face"} <= listed
    assert {"20", "35", "2026", "9999", "f1", "ab", "x", "7"} <= listed
    assert not ({"voice", "clone", "10000", "f1x", "abc"} & listed)
    assert vectorizer["stop_words"] == sorted(listed)
    assert configuration["bertopic_analysis"]["hdbscan_model"]["parameters"]["min_cluster_size"] == 5
    assert configuration["bertopic_analysis"]["parameters"] == {"nr_topics": None, "min_topic_size": 5}
    with pytest.raises(ValueError, match="--out"):
        run(commands.knowledge_topic_config)


# ------------------------------------------------------------------ kinds, aliases, concept kinds

def node_row(key, kind, name, aliases=(), status="accepted"):
    return {"id": f"{key}-v1", "lineageId": key, "versionNumber": 1, "versionState": "current", "nodeKey": key, "nodeKind": kind, "displayName": name, "aliases": list(aliases), "status": status}


def test_a_kind_keeps_the_vocabulary_key_in_nodes_and_only_the_entity_key_uses_hyphens(client, tmp_path, monkeypatch):
    path = tmp_path / "entities.json"
    path.write_text(json.dumps({
        "schema_version": 1, "vocabulary": {}, "backend": {}, "summary": {},
        "items": [{"item_id": "item-alpha", "entities": [{"id": "e1", "kind": "model_family", "text": "Tern", "state": "proposed", "entity_key": None, "span": None, "score": 0.9}], "relations": []}],
    }))
    run(commands.knowledge_publish_run, "--entities", str(path), "--apply")
    node = next(row for row in client.rows["SemanticNode"].values() if row["nodeKey"].startswith("model-family--"))
    assert (node["nodeKey"], node["nodeKind"]) == ("model-family--tern", "model_family")
    legacy = node_row("model-family--old", "model-family", "Old", status="generated")
    client.rows["SemanticNode"][legacy["id"]] = legacy
    from .publish_run import NodeIndex

    assert NodeIndex(client.rows["SemanticNode"].values()).resolve("model_family", "old")["id"] == legacy["id"]


def test_the_registry_writes_the_canonical_kind_and_maps_to_the_vocabulary_keys(client, tmp_path, capsys):
    client.rows["SemanticNode"] = {row["id"]: row for row in [
        node_row("model-family--tern", "model-family", "Tern"),
        node_row("model--gemma-3", "model", "Gemma 3"),
        node_row("benchmark--swe", "benchmark", "SWE"),
    ]}
    out = tmp_path / "registry.json"
    run(commands.knowledge_entities_registry, "--out", str(out))
    assert {entry["key"]: entry["kind"] for entry in json.loads(out.read_text())} == {"benchmark--swe": "benchmark", "model--gemma-3": "model", "model-family--tern": "model_family"}
    assert client.rows["SemanticNode"]["model-family--tern-v1"]["nodeKind"] == "model-family"

    vocabulary = tmp_path / "vocabulary.yml"
    vocabulary.write_text("version: 1\nentity_kinds:\n  - {key: model, label: AI model}\n  - {key: model_family, label: family}\n")
    run(commands.knowledge_entities_registry, "--out", str(out), "--vocabulary", str(vocabulary))
    assert {entry["key"]: entry["kind"] for entry in json.loads(out.read_text())} == {"model--gemma-3": "model", "model-family--tern": "model_family"}
    assert "benchmark--swe has kind 'benchmark', which the vocabulary does not have" in capsys.readouterr().err
    vocabulary.write_text("version: 1\n")
    with pytest.raises(ValueError, match="no entity_kinds"):
        run(commands.knowledge_entities_registry, "--out", str(out), "--vocabulary", str(vocabulary))


def test_alias_remove_takes_an_alias_off_and_refuses_the_name_and_a_pair(client, capsys):
    client.rows["SemanticNode"] = {row["id"]: row for row in [node_row("maker--mistral-ai", "maker", "Mistral AI")]}
    run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "Mistral", "--actor", "ai")
    run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--remove", " mistral ", "--actor", "human")
    assert client.rows["SemanticNode"]["maker--mistral-ai-v1"]["aliases"] == []
    with pytest.raises(ValueError, match="not an alias"):
        run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--remove", "Mistral AI", "--actor", "ai")
    with pytest.raises(ValueError, match="requires --add"):
        run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "A", "--remove", "B", "--actor", "ai")


def test_alias_adds_a_name_records_the_actor_and_makes_a_rejected_duplicate_resolve_to_the_accepted_node(client, tmp_path, capsys):
    from .publish_run import NodeIndex
    from .registry import build_registry

    client.rows["SemanticNode"] = {row["id"]: row for row in [
        node_row("maker--mistral-ai", "maker", "Mistral AI"),
        node_row("maker--mistral", "maker", "Mistral", status="rejected"),
        node_row("maker--other", "maker", "Other Lab", ["Other"]),
    ]}
    run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "Mistral", "--actor", "ai", "--actor-name", "Reviewer", "--dry-run")
    assert client.rows["SemanticNode"]["maker--mistral-ai-v1"]["aliases"] == []
    run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "Mistral", "--actor", "ai", "--actor-name", "Reviewer")
    node = client.rows["SemanticNode"]["maker--mistral-ai-v1"]
    assert node["aliases"] == ["Mistral"]
    assert decode_review(node["changeReason"]).aliased_by.to_dict() == {"actor": "ai", "name": "Reviewer", "on": today_utc()}
    assert NodeIndex(client.list_records("SemanticNode")).resolve("maker", "mistral")["nodeKey"] == "maker--mistral-ai"
    assert build_registry(client.list_records("SemanticNode"))[0][0]["aliases"] == ["Mistral AI", "Mistral"]
    before = len(client.writes)
    run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "mistral ", "--actor", "human")
    assert len(client.writes) == before
    with pytest.raises(ValueError, match="merge the two by hand"):
        run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "Other", "--actor", "ai")
    with pytest.raises(ValueError, match="rejected"):
        run(commands.knowledge_entities_alias, "--key", "maker--mistral", "--add", "Mistral Inc", "--actor", "ai")
    with pytest.raises(ValueError, match="requires --add"):
        run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--actor", "ai")
    with pytest.raises(ValueError, match="requires --actor ai\\|human"):
        run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "X")
    with pytest.raises(ValueError, match="email"):
        run(commands.knowledge_entities_alias, "--key", "maker--mistral-ai", "--add", "a@b.example", "--actor", "ai")


def test_concept_kinds_limit_the_concept_of_the_week_and_the_default_is_every_kind(client, tmp_path, monkeypatch):
    run(commands.knowledge_publish_run, "--apply")
    run(commands.knowledge_entities_describe, "--key", "task--voice-cloning", "--text", "Copying a voice.", "--actor", "ai")
    run(commands.knowledge_entities_describe, "--key", "maker--some-lab", "--text", "A lab.", "--actor", "ai")

    def concept(*flags):
        return json.loads((snapshot_to(tmp_path, monkeypatch, *flags) / INDEX_FILE).read_text())["conceptOfTheWeek"]

    assert concept()["key"] == "task--voice-cloning"
    assert concept("--concept-kinds", "maker")["key"] == "maker--some-lab"
    assert concept("--concept-kinds", "Task, model_family")["key"] == "task--voice-cloning"
    assert concept("--concept-kinds", "model_family") is None
    with pytest.raises(ValueError, match="--concept-kinds"):
        run(commands.knowledge_snapshot, "--out", str(tmp_path / "site"), "--concept-kinds")


# ------------------------------------------------------------------ the model kind and member_of

def test_a_model_is_its_own_kind_labelled_model_and_is_related_to_its_family_only_when_the_extractor_said_so(client, tmp_path, monkeypatch, capsys):
    path = tmp_path / "entities.json"
    path.write_text(json.dumps({
        "schema_version": 1, "vocabulary": {}, "backend": {}, "summary": {},
        "items": [{
            "item_id": "item-alpha",
            "entities": [
                {"id": "e1", "kind": "model", "text": "Tern 3", "state": "proposed", "entity_key": None, "span": None, "score": 0.9},
                {"id": "e2", "kind": "model_family", "text": "Tern", "state": "proposed", "entity_key": None, "span": None, "score": 0.9},
                {"id": "e3", "kind": "model", "text": "Lone 1", "state": "proposed", "entity_key": None, "span": None, "score": 0.9},
            ],
            "relations": [{"id": "r1", "type": "member_of", "subject": "e1", "object": "e2", "state": "proposed", "span": None, "score": 0.8}],
        }],
    }))
    flags = ("--entities", str(path), "--apply")
    for key in ("model--tern-3", "model-family--tern", "model--lone-1"):
        run(commands.knowledge_publish_run, *flags)
        run(drivers.knowledge_entities_accept, "--key", key, "--actor", "ai")
    run(commands.knowledge_publish_run, *flags)
    capsys.readouterr()

    relations = [row for row in client.rows["SemanticRelation"].values() if row["predicate"] == "member_of"]
    assert len(relations) == 1 and relations[0]["subjectId"].startswith("semantic-node-model--tern-3")
    assert relations[0]["objectId"].startswith("semantic-node-model-family--tern")
    run(drivers.knowledge_relations_accept, "--id", relations[0]["id"], "--actor", "ai")

    out = snapshot_to(tmp_path, monkeypatch)
    index = json.loads((out / "_data/knowledge/index.json").read_text())
    labels = {row["key"]: row["label"] for row in index["kinds"]}
    assert (labels["model"], labels["model_family"]) == ("Model", "Model Family")
    kinds = {row["key"]: row["kind"] for row in index["entities"] if row["kind"].startswith("model")}
    assert kinds == {"model--tern-3": "model", "model-family--tern": "model_family", "model--lone-1": "model"}

    def neighbours(key):
        body = json.loads((out / f"_data/knowledge/entities/{key}.json").read_text())
        return [(row["relation"], row["key"]) for row in body["neighbours"] if row["relation"] == "member_of"]

    assert neighbours("model--tern-3") == [("member_of", "model-family--tern")]
    assert neighbours("model-family--tern") == [("member_of", "model--tern-3")]
    assert neighbours("model--lone-1") == []


def test_reproject_builds_its_context_with_the_deletion_guard_unless_allowed(client, tmp_path, monkeypatch):
    from papyrus_content import project_commands
    from papyrus_content.projection.engine import DeletionGuard

    monkeypatch.setattr(project_commands, "load_projector", lambda _environment: Projector())
    monkeypatch.setattr(project_commands, "warn_if_checkout_is_behind", lambda _directory: None)
    guarded = project_commands._context_for(client, {"out": str(tmp_path), "static-dir": str(tmp_path)})
    unguarded = project_commands._context_for(client, {"out": str(tmp_path), "allow-deletions": True})
    assert guarded.deletion_guard == DeletionGuard()
    assert unguarded.deletion_guard is None


# ------------------------------------------------------------------ weekly archive

HISTORY = "_data/knowledge/history"


def archive_to(tmp_path, monkeypatch, *flags):
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    out = tmp_path / "site"
    run(commands.knowledge_archive, "--out", str(out), "--as-of", "2026-10-19", *flags)
    return out


def published_run(client, tmp_path, *, run_id="run-2026-10-19", edit=None):
    run_dir = write_run_directory(tmp_path / f"run-{run_id}", run_id=run_id)
    if edit:
        identity = json.loads((run_dir / "identity.json").read_text())
        edit(identity)
        (run_dir / "identity.json").write_text(json.dumps(identity))
    run(commands.knowledge_publish_run, *run_flags(run_dir), *CLUSTER_FLAGS)
    return run_dir


def test_archive_stores_the_week_with_cluster_identity_counts_and_the_run(client, tmp_path, monkeypatch, capsys):
    published_run(client, tmp_path)
    out = archive_to(tmp_path, monkeypatch)
    entry = json.loads((out / f"{HISTORY}/2026-10-19.json").read_text())
    assert (entry["asOf"], entry["runId"], entry["runAsOf"]) == ("2026-10-19", "run-2026-10-19", "2026-10-19")
    assert entry["archivedAt"].endswith("Z")
    assert {row["uid"]: row["identity"] for row in entry["clusters"]} == {
        "tc-1": {"status": "new"},
        "tc-2": {"status": "continued", "predecessor": "tc-2"},
    }
    assert entry["counts"] == {"entities": 3, "topics": 0, "clusters": 2}
    assert entry["snapshot"]["index"]["entityCount"] == 3
    assert sorted(entry["snapshot"]["entities"]) == ["maker--some-lab", "task--code-completion", "task--voice-cloning"]
    index = json.loads((out / f"{HISTORY}/index.json").read_text())
    assert [(row["asOf"], row["file"], row["identity"]) for row in index["entries"]] == [
        ("2026-10-19", "2026-10-19.json", {"new": 1, "continued": 1, "merged": 0, "split": 0})
    ]
    assert "created" in capsys.readouterr().out


def test_archive_records_merged_and_split_sources(client, tmp_path, monkeypatch):
    def edit(identity):
        identity["clusters"][0].update(event="merged", predecessor_uids=["old-b", "old-a"])
        identity["clusters"][1].update(event="split", predecessor_uids=["old-c"])

    published_run(client, tmp_path, edit=edit)
    out = archive_to(tmp_path, monkeypatch)
    entry = json.loads((out / f"{HISTORY}/2026-10-19.json").read_text())
    assert {row["uid"]: row["identity"] for row in entry["clusters"]} == {
        "tc-1": {"status": "merged", "sources": ["old-a", "old-b"]},
        "tc-2": {"status": "split", "source": "old-c"},
    }


def test_archiving_the_same_run_again_changes_nothing(client, tmp_path, monkeypatch, capsys):
    published_run(client, tmp_path)
    out = archive_to(tmp_path, monkeypatch)
    first = {path.name: path.read_bytes() for path in (out / HISTORY).iterdir()}
    capsys.readouterr()
    archive_to(tmp_path, monkeypatch)
    assert {path.name: path.read_bytes() for path in (out / HISTORY).iterdir()} == first
    assert len(first) == 2
    printed = capsys.readouterr().out
    assert "kept" in printed and "0 written" in printed


def test_another_run_of_the_same_week_is_refused_unless_replace_and_other_weeks_stay(client, tmp_path, monkeypatch, capsys):
    published_run(client, tmp_path)
    out = archive_to(tmp_path, monkeypatch)
    earlier = out / f"{HISTORY}/2026-10-12.json"
    earlier.write_text(json.dumps({"asOf": "2026-10-12", "runId": "run-old", "runAsOf": "2026-10-12", "archivedAt": "2026-10-12T06:00:00Z",
                                   "counts": {"entities": 1, "topics": 0, "clusters": 1}, "clusters": [{"uid": "x", "identity": {"status": "new"}}]}))
    kept = (out / f"{HISTORY}/2026-10-19.json").read_bytes()
    published_run(client, tmp_path, run_id="run-2026-10-19b")
    capsys.readouterr()
    with pytest.raises(SystemExit):
        archive_to(tmp_path, monkeypatch)
    assert "immutable" in capsys.readouterr().err
    assert (out / f"{HISTORY}/2026-10-19.json").read_bytes() == kept

    archive_to(tmp_path, monkeypatch, "--replace")
    assert json.loads((out / f"{HISTORY}/2026-10-19.json").read_text())["runId"] == "run-2026-10-19b"
    assert earlier.exists()
    index = json.loads((out / f"{HISTORY}/index.json").read_text())
    assert [(row["asOf"], row["runId"]) for row in index["entries"]] == [("2026-10-12", "run-old"), ("2026-10-19", "run-2026-10-19b")]


def test_two_consecutive_weeks_read_back_and_compare(client, tmp_path, monkeypatch):
    published_run(client, tmp_path)
    out = archive_to(tmp_path, monkeypatch)
    next_week = write_run_directory(tmp_path / "run-next", run_id="run-2026-10-26")
    trends = json.loads((next_week / "trends.json").read_text())
    trends["weekly_bins"]["as_of"] = "2026-10-26"
    (next_week / "trends.json").write_text(json.dumps(trends))
    run(commands.knowledge_publish_run, *run_flags(next_week), *CLUSTER_FLAGS)
    run(commands.knowledge_archive, "--out", str(out), "--as-of", "2026-10-26")
    index = json.loads((out / f"{HISTORY}/index.json").read_text())
    assert [row["asOf"] for row in index["entries"]] == ["2026-10-19", "2026-10-26"]
    first, second = (json.loads((out / f"{HISTORY}/{row['file']}").read_text()) for row in index["entries"])
    assert (first["runId"], second["runId"]) == ("run-2026-10-19", "run-2026-10-26")
    assert {row["uid"] for row in first["clusters"]} == {row["uid"] for row in second["clusters"]}


def test_a_snapshot_run_never_deletes_the_archive(client, tmp_path, monkeypatch):
    published_run(client, tmp_path)
    out = archive_to(tmp_path, monkeypatch)
    before = {path.name: path.read_bytes() for path in (out / HISTORY).iterdir()}
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    assert {path.name: path.read_bytes() for path in (out / HISTORY).iterdir()} == before


def test_archive_refuses_without_a_cluster_run_or_with_a_run_of_another_week(client, tmp_path, monkeypatch, capsys):
    run(commands.knowledge_publish_run, "--apply")
    with pytest.raises(SystemExit):
        archive_to(tmp_path, monkeypatch)
    assert "No cluster run" in capsys.readouterr().err
    assert not (tmp_path / "site" / HISTORY).exists()
    published_run(client, tmp_path)
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    with pytest.raises(SystemExit):
        run(commands.knowledge_archive, "--out", str(tmp_path / "site"), "--as-of", "2026-10-26")
    assert "outside the week" in capsys.readouterr().err


def test_archive_never_reprojects(client, tmp_path):
    with pytest.raises(ValueError, match="never re-projects"):
        run(commands.knowledge_archive, "--out", str(tmp_path), "--reproject")


def test_archive_runs_through_the_papyrus_cli_entry_point(client, tmp_path, monkeypatch, capsys):
    from papyrus import cli

    published_run(client, tmp_path)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")   # an operator command: it names its lane
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    out = tmp_path / "site"
    assert cli.main(["knowledge", "snapshot", "archive", "--out", str(out), "--as-of", "2026-10-19"]) == 0
    assert (out / f"{HISTORY}/2026-10-19.json").is_file()
    assert "knowledge\tarchive\tcreated" in capsys.readouterr().out
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    assert cli.main(["knowledge", "snapshot", "archive", "--out", str(out), "--as-of", "2026-10-19", "--replace"]) == 0


def test_the_cli_help_lists_the_archive_command(capsys):
    from papyrus import cli

    assert cli.main(["knowledge", "snapshot"]) == 0
    assert "archive" in capsys.readouterr().out


# -- monitor records (docs/knowledge-cloud-run.md, "Monitor records"): the Hub counts in the map and makes no page ----------
HUB = "https://huggingface.co"
HUB_CORPUS = "knowledge-corpus-shipped"


def hub_model(client, model_id: str, created: str, *, bases=(), status: str = "pending", **overrides) -> None:
    """A delivered Hub model: its Reference, which carries the monitor and the Hub details."""
    slug = model_id.replace("/", "--")
    reference = {
        "id": f"reference-{slug}", "lineageId": f"lineage-{slug}", "versionState": "current", "corpusId": HUB_CORPUS, "curationStatus": status,
        "sourceUri": f"{HUB}/{model_id}", "title": f"{model_id}: text-to-speech model", "sourcePublishedAt": created,
    }
    details = {
        "modelId": model_id, "author": model_id.split("/")[0], "createdAt": created, "pipelineTag": "text-to-speech", "license": "apache-2.0",
        "likes": 30, "downloads": 900, "baseModels": [{"modelId": base, "relation": relation} for base, relation in bases], **overrides,
    }
    reference.update(discoveredByMonitorId="huggingface", discoveryDetails=json.dumps(details))
    client.rows.setdefault("Reference", {})[reference["id"]] = reference


def with_published_rows(client) -> None:
    from .corpus_export_test import row

    client.rows["PublishedItem"] = {entry["id"]: entry for entry in (row("alpha"), row("beta"))}


@pytest.fixture
def hub(client, tmp_path):
    with_published_rows(client)
    hub_model(client, "org/base", "2026-10-06T08:00:00Z")
    hub_model(client, "org/tuned", "2026-10-14T08:00:00Z", bases=[("org/base", "finetune"), ("elsewhere/gone", "adapter")])
    hub_model(client, "org/lone", "2026-10-15T08:00:00Z", license="mit", pipelineTag="image-classification")
    hub_model(client, "org/refused", "2026-10-15T08:00:00Z", status="rejected")
    records = tmp_path / "run" / "monitor-records.json"
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19", "--monitor-records-out", str(records))
    return records


def test_the_corpus_export_keeps_records_out_of_the_corpus_and_writes_the_records_file(hub, tmp_path):
    names = sorted(path.name for path in (tmp_path / "raw").iterdir())
    assert names == ["item-alpha.md", "item-beta.md"]  # records are data: the topic model reads only the site's own items
    assert [entry["referenceId"] for entry in json.loads(hub.read_text())["records"]] == ["reference-org--lone", "reference-org--tuned", "reference-org--base"]


def test_the_corpus_export_says_records_are_data_only(hub, tmp_path, capsys):
    capsys.readouterr()
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19")
    assert "3 monitor records (data only, not in the corpus)" in capsys.readouterr().out


def test_the_corpus_export_adds_a_document_per_record_only_when_asked(hub, tmp_path, capsys):
    capsys.readouterr()
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19", "--records-in-topic-model")
    names = sorted(path.name for path in (tmp_path / "raw").iterdir())
    assert [name for name in names if name.startswith("record-")] == ["record-reference-org--base.md", "record-reference-org--lone.md", "record-reference-org--tuned.md"]
    document = (tmp_path / "raw" / "record-reference-org--tuned.md").read_text(encoding="utf-8")
    assert "kind: monitor-record" in document and "Built on org/base (finetune), elsewhere/gone (adapter)." in document
    assert "3 monitor records" in capsys.readouterr().out
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19")
    assert sorted(path.name for path in (tmp_path / "raw").iterdir()) == ["item-alpha.md", "item-beta.md"]  # an earlier export's record documents are removed


def test_without_monitor_sources_the_export_has_no_records(client, tmp_path):
    with_published_rows(client)
    hub_model(client, "org/base", "2026-10-06T08:00:00Z")
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"))
    assert sorted(path.name for path in (tmp_path / "raw").iterdir()) == ["item-alpha.md", "item-beta.md"]


def test_monitor_sources_need_the_corpus_key_and_a_supported_source(client, tmp_path):
    with pytest.raises(ValueError, match="--corpus-key"):
        run(commands.knowledge_corpus_export, "--out", str(tmp_path), "--monitor-sources", "huggingface")
    with pytest.raises(ValueError, match="Unsupported monitor source"):
        run(commands.knowledge_corpus_export, "--out", str(tmp_path), "--monitor-sources", "rss", "--corpus-key", "shipped")


def test_publish_run_imports_the_records_structured_entities_and_built_on_relations_and_is_idempotent(client, hub, capsys):
    capsys.readouterr()
    run(commands.knowledge_publish_run, "--monitor-records", str(hub))
    dry = capsys.readouterr().out
    assert "recordNodesCreated" in dry and "recordRelations\t1" in dry and "recordBaseModelsOffMap\t1" in dry
    assert not [write for write in client.writes if write[1] == "SemanticNode" and "org" in write[2]]

    run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--apply")
    capsys.readouterr()
    nodes = {row["nodeKey"]: row for row in client.rows["SemanticNode"].values()}
    assert {"model--org-tuned", "model--org-base", "model--org-lone", "maker--org", "licence--apache-2-0", "licence--mit", "task--text-to-speech", "task--image-classification"} <= set(nodes)
    assert "model--org-refused" not in nodes
    built_on = [row for row in client.rows["SemanticRelation"].values() if row["predicate"] == "built_on"]
    assert len(built_on) == 1 and json.loads(built_on[0]["metadata"])["subtype"] == "finetune"

    before = len(client.writes)
    run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--apply")
    assert len(client.writes) == before


def test_the_snapshot_counts_records_by_release_week_with_no_page_and_cites_them_apart_from_items(client, hub, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--apply")
    out = tmp_path / "site"
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19", "--entity-href", "/wiki/{slug}/", "--monitor-records", str(hub))
    index = json.loads((out / INDEX_FILE).read_text())
    by_key = {row["key"]: row for row in index["entities"]}
    maker = by_key["maker--org"]  # three records, no site item: counted, no page
    assert (maker["itemCount"], maker["recordCount"], maker["href"]) == (3, 3, None)
    assert maker["series8"][-2:] == [2, 0] and maker["series8"][-3] == 1  # released in the weeks of 10-12 (2) and 10-05 (1)
    licence = by_key["licence--apache-2-0"]
    assert licence["recordCount"] == 2 and licence["href"] is None
    assert "model--org-lone" not in by_key and {"model--org-tuned", "model--org-base"} <= set(by_key)
    detail = json.loads((out / "_data" / "knowledge" / "entities" / "maker--org.json").read_text())
    assert detail["relatedItems"] == [] and [row["title"] for row in detail["relatedRecords"]] == ["org/lone", "org/tuned", "org/base"]
    assert detail["relatedRecords"][1]["url"] == f"{HUB}/org/tuned" and detail["relatedRecords"][1]["provenance"] == "from the Hugging Face Hub"
    tuned = json.loads((out / "_data" / "knowledge" / "entities" / "model--org-tuned.json").read_text())
    [neighbour] = [row for row in tuned["neighbours"] if row["relation"] == "built_on"]
    assert (neighbour["key"], neighbour["subtype"], neighbour["evidence"]) == ("model--org-base", "finetune", f"{HUB}/org/tuned")


def test_a_snapshot_without_the_records_option_is_what_it_was(client, hub, tmp_path, monkeypatch):
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--apply")
    out = tmp_path / "site"
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19")
    index = json.loads((out / INDEX_FILE).read_text())
    assert all("recordCount" not in row for row in index["entities"])


# -- the incremental record import: the monitor ledger (docs/knowledge-cloud-run.md, "Monitor records: a run that adds nothing costs minutes") --

def import_records(hub, ledger, *flags, capsys=None):
    run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--monitor-ledger", str(ledger), "--apply", *flags)
    return capsys.readouterr().out if capsys is not None else ""


def count_of(output: str, name: str) -> int:
    line = next((line for line in output.splitlines() if f"\tplan\t{name}\t" in line), None)
    return int(line.rsplit("\t", 1)[1]) if line else 0


def test_a_first_import_writes_the_ledger_and_a_second_run_with_nothing_new_reads_and_writes_nothing_for_the_records(client, hub, tmp_path, capsys):
    ledger = tmp_path / "corpus" / "monitor-import-ledger.json"
    first = import_records(hub, ledger, capsys=capsys)
    assert count_of(first, "recordsImported") == 3 and count_of(first, "recordsUnchanged") == 0
    assert set(json.loads(ledger.read_text())["records"]) == {"reference-org--base", "reference-org--tuned", "reference-org--lone"}

    writes, before = len(client.writes), Counter(client.requests)
    second = import_records(hub, ledger, capsys=capsys)
    assert count_of(second, "recordsImported") == 0 and count_of(second, "recordsUnchanged") == 3
    assert len(client.writes) == writes
    # what the records cost on a run that adds nothing: no read of their links and no point read of their entities
    published = len(client.published_rows)
    assert client.requests["index"] - before["index"] <= published
    assert client.requests["get"] - before["get"] <= 2 * published + 10


def test_the_ledger_is_saved_only_after_the_import_was_applied(client, hub, tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--monitor-ledger", str(ledger))  # a dry run
    assert not ledger.exists()
    original = client.create_record

    def fail(model, payload):
        raise RuntimeError("AppSync is down")

    client.create_record = fail
    with pytest.raises(RuntimeError, match="AppSync is down"):
        import_records(hub, ledger)
    client.create_record = original
    assert not ledger.exists()  # the next run imports the same records again
    import_records(hub, ledger)
    assert ledger.exists()


def test_a_new_record_is_the_only_one_imported_and_the_ledger_grows(client, hub, tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    import_records(hub, ledger)
    hub_model(client, "org/newcomer", "2026-10-16T08:00:00Z", license="mit")
    records = tmp_path / "run" / "monitor-records-2.json"
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19", "--monitor-records-out", str(records))
    capsys.readouterr()
    before = len(client.writes)
    output = import_records(records, ledger, capsys=capsys)
    assert (count_of(output, "recordsImported"), count_of(output, "recordsUnchanged")) == (1, 3)
    written = [write for write in client.writes[before:] if write[0] == "create"]
    assert ("create", "SemanticNode", "semantic-node-model--org-newcomer-v1") in written
    assert all("newcomer" in write[2] or write[1] == "SemanticRelation" for write in written)
    assert len(json.loads(ledger.read_text())["records"]) == 4


def test_a_record_whose_import_fields_changed_is_imported_again_and_supersedes_the_links_it_lost(client, hub, tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    import_records(hub, ledger)
    assert any(row["objectLineageId"] == "semantic-node-licence--mit" and row["subjectLineageId"] == "lineage-org--lone" and row["relationState"] == "current" for row in client.rows["SemanticRelation"].values())
    hub_model(client, "org/lone", "2026-10-15T08:00:00Z", license="gpl-3.0", pipelineTag="image-classification")  # its licence changed on the Hub
    records = tmp_path / "run" / "monitor-records-2.json"
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19", "--monitor-records-out", str(records))
    capsys.readouterr()
    output = import_records(records, ledger, capsys=capsys)
    assert (count_of(output, "recordsImported"), count_of(output, "recordsUnchanged"), count_of(output, "recordLinksSuperseded")) == (1, 2, 1)
    states = {row["objectLineageId"]: row["relationState"] for row in client.rows["SemanticRelation"].values() if row["subjectLineageId"] == "lineage-org--lone" and row["predicate"] == "mentions"}
    assert states["semantic-node-licence--mit"] == "superseded" and states["semantic-node-licence--gpl-3-0"] == "current"


def test_a_likes_or_downloads_change_is_not_a_change_of_the_import(client, hub, tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    import_records(hub, ledger)
    hub_model(client, "org/base", "2026-10-06T08:00:00Z", likes=9000, downloads=1_000_000)
    records = tmp_path / "run" / "monitor-records-2.json"
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19", "--monitor-records-out", str(records))
    capsys.readouterr()
    assert count_of(import_records(records, ledger, capsys=capsys), "recordsImported") == 0


def test_a_record_waiting_for_its_base_model_is_imported_again_when_the_base_reaches_the_map(client, hub, tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    import_records(hub, ledger)  # org/tuned names elsewhere/gone, which has no record and no entity
    assert json.loads(ledger.read_text())["records"]["reference-org--tuned"]["unplacedBases"] == ["elsewhere/gone"]
    assert len([row for row in client.rows["SemanticRelation"].values() if row["predicate"] == "built_on"]) == 1
    hub_model(client, "elsewhere/gone", "2026-10-16T08:00:00Z")
    records = tmp_path / "run" / "monitor-records-2.json"
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19", "--monitor-records-out", str(records))
    capsys.readouterr()
    output = import_records(records, ledger, capsys=capsys)
    assert count_of(output, "recordsImported") == 2  # the newcomer and the record that was waiting for it
    built_on = {row["subjectLineageId"]: row["objectLineageId"] for row in client.rows["SemanticRelation"].values() if row["predicate"] == "built_on"}
    assert built_on["semantic-node-model--org-tuned"] == "semantic-node-model--elsewhere-gone"
    assert json.loads(ledger.read_text())["records"]["reference-org--tuned"]["unplacedBases"] == []
    assert count_of(import_records(records, ledger, capsys=capsys), "recordsImported") == 0


def test_monitor_full_imports_every_record_again_and_a_run_without_a_ledger_is_what_it_was(client, hub, tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    import_records(hub, ledger)
    writes = len(client.writes)
    assert count_of(import_records(hub, ledger, "--monitor-full", capsys=capsys), "recordsImported") == 3
    assert len(client.writes) == writes  # deterministic ids: importing them again writes nothing new
    capsys.readouterr()
    run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--apply")  # no --monitor-ledger: every record, every time
    output = capsys.readouterr().out
    assert (count_of(output, "recordsImported"), count_of(output, "recordsUnchanged")) == (3, 0)


def test_a_ledger_that_is_not_a_ledger_stops_the_import_instead_of_being_overwritten(client, hub, tmp_path):
    ledger = tmp_path / "ledger.json"
    ledger.write_text("[]")
    with pytest.raises(ValueError, match="not a monitor import ledger"):
        import_records(hub, ledger)
    assert ledger.read_text() == "[]"


def test_parallel_workers_give_the_same_import(client, hub, tmp_path, capsys):
    ledger = tmp_path / "ledger.json"
    output = import_records(hub, ledger, "--parallel", "4", capsys=capsys)
    assert count_of(output, "recordsImported") == 3
    with pytest.raises(ValueError, match="--parallel"):
        import_records(hub, ledger, "--parallel", "0")


# -- routed monitor records (docs/knowledge-cloud-run.md, "Routed records"): any monitor's References, linked to entities already on the map --

def routed_story(client, slug: str, title: str, created: str, *, monitor: str = "hn", status: str = "pending", **details) -> None:
    """A Reference the shared router delivered (Hacker News by default): a pending Reference at the story's address naming the monitor on the Reference."""
    reference = {
        "id": f"reference-{slug}", "lineageId": f"lineage-{slug}", "versionState": "current", "corpusId": HUB_CORPUS, "curationStatus": status,
        "sourceUri": f"https://example.org/{slug}", "title": title, "sourcePublishedAt": created,
    }
    reference.update(discoveredByMonitorId=monitor, **({"discoveryDetails": json.dumps(details)} if details else {}))
    client.rows.setdefault("Reference", {})[reference["id"]] = reference


def routed_export(tmp_path, *sources: str) -> Path:
    records = tmp_path / "run" / "monitor-records.json"
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", ",".join(sources), "--corpus-key", "shipped", "--as-of", "2026-10-19", "--monitor-records-out", str(records))
    return records


@pytest.fixture
def stories(client):
    with_published_rows(client)
    routed_story(client, "cloning", "Show HN: Voice cloning in 3 seconds, from Some Lab", "2026-10-14T09:00:00Z")
    routed_story(client, "unrelated", "Why my sourdough failed", "2026-10-15T09:00:00Z")
    routed_story(client, "refused", "Voice cloning scams", "2026-10-15T09:00:00Z", status="rejected")
    routed_story(client, "novel", "Quantum Gardening is trending", "2026-10-16T09:00:00Z")
    return client


def test_routed_records_come_from_any_monitor_and_not_from_a_rejected_or_unrouted_reference(stories, tmp_path):
    stories.rows["Reference"]["reference-bare"] = {
        "id": "reference-bare", "lineageId": "lineage-bare", "versionState": "current", "corpusId": HUB_CORPUS, "curationStatus": "accepted",
        "sourceUri": "https://example.org/bare", "title": "Voice cloning, imported by hand", "sourcePublishedAt": "2026-10-14T09:00:00Z",
    }
    routed_story(stories, "feed", "Voice cloning on arXiv", "2026-10-13T09:00:00Z", monitor="arxiv")
    records = json.loads(routed_export(tmp_path, "routed").read_text())
    assert sorted((entry["referenceId"], entry["source"]) for entry in records["records"]) == [
        ("reference-cloning", "hn"), ("reference-feed", "arxiv"), ("reference-novel", "hn"), ("reference-unrelated", "hn"),
    ]
    assert sorted(path.name for path in (tmp_path / "raw").iterdir()) == ["item-alpha.md", "item-beta.md"]  # data only


def test_a_routed_story_links_only_to_entities_already_accepted_and_creates_none(stories, tmp_path, capsys):
    run(commands.knowledge_publish_run, "--apply")
    nodes_before = set(stories.rows["SemanticNode"])
    run(commands.knowledge_publish_run, "--monitor-records", str(routed_export(tmp_path, "routed")), "--apply")
    assert set(stories.rows["SemanticNode"]) == nodes_before  # "Quantum Gardening" is on no map: no entity is made for it
    mentions = [row for row in stories.rows["SemanticRelation"].values() if json.loads(row["metadata"] or "{}").get("kind") == "knowledge.record_mention"]
    assert sorted((row["subjectLineageId"], row["objectLineageId"]) for row in mentions) == [
        ("lineage-cloning", "semantic-node-maker--some-lab"), ("lineage-cloning", "semantic-node-task--voice-cloning"),
    ]
    metadata = json.loads(mentions[0]["metadata"])
    assert (metadata["confirmed"], metadata["linkSource"], metadata["provenance"]) == (True, "monitor", "routed from the hn monitor")
    before = len(stories.writes)
    run(commands.knowledge_publish_run, "--monitor-records", str(routed_export(tmp_path, "routed")), "--apply")
    assert len(stories.writes) == before


def test_routed_records_count_in_entities_as_data_with_no_page(stories, tmp_path, monkeypatch):
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    run(commands.knowledge_publish_run, "--apply")
    records = routed_export(tmp_path, "routed")
    run(commands.knowledge_publish_run, "--monitor-records", str(records), "--apply")
    out = tmp_path / "site"
    run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19", "--entity-href", "/wiki/{slug}/", "--monitor-records", str(records))
    by_key = {row["key"]: row for row in json.loads((out / INDEX_FILE).read_text())["entities"]}
    assert by_key["task--voice-cloning"]["recordCount"] == 1 and by_key["task--voice-cloning"]["itemCount"] == 3  # two items and the story
    assert by_key["task--voice-cloning"]["series8"][-3:] == [1, 2, 0] and by_key["task--voice-cloning"]["href"] is not None  # its own items still give it a page
    assert "quantum" not in " ".join(by_key)
    detail = json.loads((out / "_data" / "knowledge" / "entities" / "task--voice-cloning.json").read_text())
    [story] = detail["relatedRecords"]
    assert (story["url"], story["source"], story["provenance"]) == ("https://example.org/cloning", "hn", "routed from the hn monitor")
    assert [row["title"] for row in detail["relatedRecords"]] == ["Show HN: Voice cloning in 3 seconds, from Some Lab"]


def test_a_new_entity_on_the_map_links_the_stories_that_name_it_even_with_the_ledger(stories, tmp_path):
    run(commands.knowledge_publish_run, "--apply")
    records, ledger = routed_export(tmp_path, "routed"), tmp_path / "ledger.json"
    import_records(records, ledger)
    import_records(records, ledger)  # unchanged: nothing is imported
    before = len(stories.writes)
    import_records(records, ledger)
    assert len(stories.writes) == before
    stories.rows["SemanticNode"]["semantic-node-concept--quantum-gardening-v1"] = {
        **next(iter(stories.rows["SemanticNode"].values())), "id": "semantic-node-concept--quantum-gardening-v1", "lineageId": "semantic-node-concept--quantum-gardening",
        "nodeKey": "concept--quantum-gardening", "nodeKind": "concept", "displayName": "Quantum Gardening", "aliases": [], "status": "accepted",
    }
    import_records(records, ledger)
    mentions = [row for row in stories.rows["SemanticRelation"].values() if row["subjectLineageId"] == "lineage-novel"]
    assert [row["objectLineageId"] for row in mentions] == ["semantic-node-concept--quantum-gardening"]


def test_a_site_without_the_routed_source_has_a_byte_identical_snapshot(client, hub, tmp_path, monkeypatch):
    monkeypatch.setattr(commands, "_context_for", lambda _client, options: snapshot_context(Path(options["out"])))
    def snapshot(name: str) -> dict[str, bytes]:
        run(commands.knowledge_publish_run, "--monitor-records", str(hub), "--apply")
        out = tmp_path / name
        run(commands.knowledge_snapshot, "--out", str(out), "--as-of", "2026-10-19", "--entity-href", "/wiki/{slug}/", "--monitor-records", str(hub))
        return {str(path.relative_to(out)): path.read_bytes() for path in sorted(out.rglob("*")) if path.is_file()}

    first, records = snapshot("before"), hub.read_bytes()
    routed_story(client, "cloning", "Show HN: Voice cloning in 3 seconds, from Some Lab", "2026-10-14T09:00:00Z")
    run(commands.knowledge_corpus_export, "--out", str(tmp_path / "raw"), "--monitor-sources", "huggingface", "--corpus-key", "shipped", "--as-of", "2026-10-19", "--monitor-records-out", str(hub))
    assert hub.read_bytes() == records
    assert snapshot("after") == first
