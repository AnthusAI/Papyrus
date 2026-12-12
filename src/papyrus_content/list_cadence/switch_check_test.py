"""Switching a weekly list from the Delivery to an issue Story: the dry run and the adoption (PPY-2c29e5)."""
from __future__ import annotations

import json

import pytest

from papyrus_content import story_reporting as sr
from papyrus_content.announcements import issue_story, records
from papyrus_content.announcements.assembly import Assembly
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries
from papyrus_content.announcements.fakes import StoryRecordsBackend, story_documents
from papyrus_content.announcements.links import StoryRef
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.list_cadence import assembler
from papyrus_content.list_cadence.announce import Candidate
from papyrus_content.list_cadence.settings import validate_document
from papyrus_content.list_cadence.store import ListState
from papyrus_content.list_cadence.switch_check import switch_check

NOW = "2026-11-17T09:00:00Z"
KEY = "roundup:weekly:2026-W48"
ORIGIN = "https://machines.example"


def document(**changes):
    entry = {"name": "Weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
             "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "rung": "prepare", **changes}
    return validate_document({"schemaVersion": 1, "lists": {"weekly": entry}})


Backend = StoryRecordsBackend


def story(name, stars=4):
    candidate = Candidate(StoryRef(name, f"{name}-v1", 1), "machines", "article", [], stars, True)
    return assembler.Qualified(candidate, name.title(), f"About {name}.", "", f"{ORIGIN}/{name}", "", "2026-11-16T10:00:00Z")


class Site:
    def __init__(self, lists):
        self.backend = Backend()
        self.deliveries = Deliveries(self.backend, MemoryDeliveryFiles(self.backend), documents=story_documents(self.backend))
        self.announcements = Announcements(self.backend, self.deliveries)
        self.lists, self.qualified = lists, [story("tide-tables"), story("slow-water")]
        for name in ("tide-tables", "slow-water"):
            self.backend.add_story(name, stars=4)

    def services(self):
        return assembler.Services(state=lambda: ListState(1, self.lists), announcements=self.announcements, qualified=lambda since: list(self.qualified),
                                  stars=lambda lineages: {name: 4 for name in lineages}, account_id="site-one")

    def run(self):
        return assembler.assemble(self.services(), policy_rung=lambda list_id: "prepare", now=NOW)

    def delivery(self):
        announcement = self.announcements.by_dedupe_key(KEY)
        (row,) = [row for row in self.deliveries.live_for_announcement(announcement["id"]) if row["channel"] == "email"]
        return row


def test_a_delivery_list_with_the_periods_issue_says_what_the_story_would_adopt():
    site = Site(document())
    site.run()
    assembly = Assembly(site.deliveries)
    row = site.delivery()
    assembly.rewrite(row["id"], "tide-tables", f"[Mine]({ORIGIN}/tide-tables) My words.", replaces=int(row["version"]), by="ada", url=f"{ORIGIN}/tide-tables", now=NOW)
    site.backend.tenant_id = "site-one"
    answer = switch_check(site.backend, ListState(1, site.lists), "weekly", "roundup_issue", NOW, site.deliveries)
    assert answer["ok"] and answer["blockers"] == [] and answer["period"]["key"] == KEY
    assert answer["delivery"]["entries"] == 2 and answer["delivery"]["personBlocks"] == 1 and answer["delivery"]["pinnedBlocks"] == 1
    assert "keeps its owner and pin" in answer["adopts"]["words"] and answer["issue"]["story"] is False


def test_the_switch_is_blocked_for_a_period_that_went_a_daily_list_and_a_bad_type():
    site = Site(document())
    site.run()
    row = site.delivery()
    site.deliveries._change(row, {"state": records.SENT, "attempts": json.dumps([{"number": 1, "at": NOW, "outcome": "sent", "closedAt": NOW}])}, by="worker", note="sent", now=NOW)
    site.backend.tenant_id = "site-one"
    went = switch_check(site.backend, ListState(1, site.lists), "weekly", "roundup_issue", NOW, site.deliveries)
    assert not went["ok"] and [b["code"] for b in went["blockers"]] == ["issue_went"]
    assert [b["code"] for b in switch_check(site.backend, ListState(1, site.lists), "weekly", "Round-up", NOW, site.deliveries)["blockers"]] == ["settings_refused", "issue_went"]
    assert "issue_type_needed" in [b["code"] for b in switch_check(site.backend, ListState(1, site.lists), "weekly", None, NOW, site.deliveries)["blockers"]]
    with pytest.raises(Exception, match="not a list"):
        switch_check(site.backend, ListState(1, site.lists), "nope", "roundup_issue", NOW, site.deliveries)


def test_the_check_writes_nothing():
    site = Site(document())
    site.run()
    site.backend.tenant_id = "site-one"
    before = len(site.backend.writes)
    switch_check(site.backend, ListState(1, site.lists), "weekly", "roundup_issue", NOW, site.deliveries)
    assert len(site.backend.writes) == before


def test_after_the_switch_the_first_run_makes_the_story_from_the_delivery_and_loses_nothing():
    site = Site(document())
    site.run()
    row = site.delivery()
    Assembly(site.deliveries).rewrite(row["id"], "tide-tables", f"[Mine]({ORIGIN}/tide-tables) My words.", replaces=int(row["version"]), by="ada", url=f"{ORIGIN}/tide-tables", now=NOW)
    Assembly(site.deliveries).drop(row["id"], "slow-water", replaces=int(site.delivery()["version"]), by="ada", reason="off topic", now=NOW)
    site.lists = document(workingDocument="story", issueType="roundup_issue")   # the switch
    (done,) = site.run()
    lineage = issue_story.issue_lineage(KEY)
    documents = site.deliveries.documents
    assembly = Assembly(versions=documents)
    assert [slot["story"] for slot in assembly.slots(lineage)] == ["tide-tables"] and assembly.slots(lineage)[0]["pinned"] and assembly.slots(lineage)[0]["owner"] == "human"
    assert "My words." in documents.row(lineage)["_body"] and [record["reason"] for record in assembly.removed(lineage)] == ["off topic"]
    assert done.left_out.get("slow-water") == "a person removed it from this issue"   # the removal came with it: the inserter does not add it back
    follows = site.delivery()
    assert issue_story.working_story_of(follows) == lineage and "My words." in site.deliveries.text(follows)
