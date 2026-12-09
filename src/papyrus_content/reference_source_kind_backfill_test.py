"""``papyrus references backfill-source-kind``: safe by default, idempotent, fills only an empty evidence level and nothing else."""
from __future__ import annotations

import copy
import json
from typing import Any

from .reference_curation_store import card_id
from .reference_source_kind_backfill import backfill_source_kind

CORPUS = "knowledge-corpus-demo"
PLAYLIST = "https://www.youtube.com/playlist?list=PLJkNSeYcYBlCaamscxip0l2LGYCZ2TIom"


def reference(identifier: str, address: str, status: str = "accepted", **extra: Any) -> dict[str, Any]:
    return {"id": identifier, "corpusId": CORPUS, "versionState": "current", "curationStatus": status, "sourceUri": address, **extra}


def card(reference_id: str, words: int | None, content: int | None) -> dict[str, Any]:
    body: dict[str, Any] = {"kind": "reference-curation", "capture": {"status": "completed", "wordCount": words}}
    if content is not None:
        body["links"] = {"total": content + 5, "content": content}
    return {"id": card_id({"id": reference_id}), "metadata": json.dumps(body)}


class Client:
    def __init__(self, rows, cards):
        self.rows = {row["id"]: copy.deepcopy(row) for row in rows}
        self.cards = {row["id"]: row for row in cards}
        self.updates: list[dict[str, Any]] = []

    def list_by_index(self, index: str, key: str):
        assert index == "referencesByCurationStatusKey"
        return [copy.deepcopy(row) for row in self.rows.values() if row["curationStatus"] == key.rsplit("#", 1)[1]]

    def get_record(self, model: str, record_id: str):
        assert model == "ReferenceAttachment"
        return self.cards.get(record_id)

    def update_record(self, model: str, row: dict[str, Any]) -> None:
        assert model == "Reference"
        self.updates.append(row)
        self.rows[row["id"]].update(row)


def world():
    rows = [
        reference("hub", "https://blog.example.org/series"),
        reference("article", "https://blog.example.org/post"),
        reference("playlist", PLAYLIST, "pending"),
        reference("edited", "https://blog.example.org/other-hub", evidenceLevel="secondary"),
        reference("already", "https://blog.example.org/known-hub", evidenceLevel="aggregation"),
        reference("old", "https://blog.example.org/old"),
        reference("uncurated", "https://blog.example.org/new"),
        reference("gone", "https://blog.example.org/gone", versionState="superseded"),
    ]
    cards = [card("hub", 346, 19), card("article", 3970, 26), card("playlist", None, None), card("edited", 300, 20), card("already", 300, 20),
             card("old", 346, None)]
    return Client(rows, cards)


def test_without_the_write_flag_it_reports_every_change_and_writes_nothing():
    client, lines = world(), []
    result = backfill_source_kind(client, corpus_id=CORPUS, progress=lines.append)
    assert client.updates == [] and result["dryRun"] is True and result["written"] == 0
    assert result["scanned"] == 7 and result["changed"] == 2 and result["byStructure"] == 1 and result["byAddress"] == 1
    assert result["alreadySet"] == 2 and result["notAggregation"] == 3 and result["noCard"] == 1 and result["noLinkCount"] == 2
    assert len(lines) == 2 and all(line.startswith("would write\t") for line in lines)
    assert any("hub" in line and "structure" in line and "wordsPerContentLink=18.21" in line for line in lines)


def test_with_the_write_flag_it_writes_only_an_empty_evidence_level_and_only_aggregation():
    client = world()
    result = backfill_source_kind(client, corpus_id=CORPUS, dry_run=False)
    assert result["written"] == 2
    assert sorted(client.updates, key=lambda row: row["id"]) == [{"id": "hub", "evidenceLevel": "aggregation"}, {"id": "playlist", "evidenceLevel": "aggregation"}]
    assert client.rows["edited"]["evidenceLevel"] == "secondary" and client.rows["already"]["evidenceLevel"] == "aggregation"
    assert "evidenceLevel" not in client.rows["article"] and "evidenceLevel" not in client.rows["old"] and "evidenceLevel" not in client.rows["gone"]


def test_a_second_run_writes_nothing():
    client = world()
    backfill_source_kind(client, corpus_id=CORPUS, dry_run=False)
    client.updates.clear()
    again = backfill_source_kind(client, corpus_id=CORPUS, dry_run=False)
    assert client.updates == [] and again["written"] == 0 and again["changed"] == 0
