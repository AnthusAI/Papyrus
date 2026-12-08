"""In-memory stand-ins for the specs and tests of undoing a run (agent_run_undo.py): a site whose Stories, review requests, Announcements, Deliveries and run records are in
one backend, and the two agents that write to them run for real over it: the rating agent (``rate_items``, with a scripted judge) and the announce agent
(``announce_story``, with the real alert drafter). No network, no AWS, no model."""
from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

from . import rating_agent, rating_handlers, run_bodies
from .run_bodies_fakes import MemoryRunBodies
from .agent_gate import run_context
from .agent_policy.resolve import PolicyState
from .announcements.decisions import Announcements
from .announcements.deliveries import Deliveries
from .announcements.fakes import StoryRecordsBackend
from .announcements.link_reads import StoryRef
from .announcements.records_fakes import MemoryDeliveryFiles
from .images.handlers import Outcome, execute
from .list_cadence import story_wake
from .list_cadence.alert_text import alert_drafter
from .list_cadence.announce import Candidate
from .list_cadence.store import ListState

TENANT, ACCOUNT = "alpha", "alpha-send"
LISTS = {"stories": {"name": "New stories", "cadence": "each", "rule": {"minStars": 3}, "emptyPeriod": None}}


class UndoBackend(MemoryRunBodies, StoryRecordsBackend):
    """``StoryRecordsBackend`` (Stories, Announcements, Deliveries) that also answers the suggestion read and holds review requests and run records.
    A run's input, output and error are its stored body, kept in memory here (run_bodies_fakes.py)."""

    def __init__(self) -> None:
        super().__init__()
        self.keep_run_bodies()

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        assert "StorySuggestion" in query, query
        row = self.items.get(variables["id"])
        return {"getItem": copy.deepcopy(row) if row else None}

    def add_run(self, run_id: str, *, agent: str, output: dict[str, Any] | None, status: str = "completed", subject: str | None = None) -> dict[str, Any]:
        """A run record as the runner leaves it: the row, and the procedure's output (``{"summary", "result": ...}``) as the run's stored body."""
        row = {"id": run_id, "tenantId": TENANT, "automationId": agent, "runStatus": status, "outcome": "acted", "subjectId": subject}
        self.records.setdefault("ProcedureRun", {})[run_id] = row
        run_bodies.write_run_body(self, run_id, {"output": output}, now="2026-11-20T00:00:00Z")
        return row

    def run_output(self, run_id: str) -> dict[str, Any]:
        return run_bodies.read_run_body(self, run_id)["output"]

    def suggestion(self, lineage: str) -> dict[str, Any]:
        row = self.items[f"{lineage}-v1"]
        return {name: row.get(name) for name in ("starSuggestion", "starSuggestedBy", "starSuggestionRun") if row.get(name) is not None}


def rating_environment(run_id: str, rung: str = "propose") -> dict[str, str]:
    return run_context.to_environment(run_id, "rate", PolicyState(1, {"agents": {"rate": {"rung": rung}}}), None)


def rate(backend: UndoBackend, run_id: str, stars_by_story: dict[str, int], *, day: str = "2026-11-23", rung: str = "propose") -> dict[str, Any]:
    """The rating agent's run over this site, for real: it judges each Story with the stars given, suggests through the gate and raises the day's review. Its result is stored
    on a run record named ``run_id`` as the runner stores it, and returned."""
    for lineage in stars_by_story:
        if f"{lineage}-v1" not in backend.items:
            backend.add_story(lineage, title=f"Story {lineage}")
    rows = [dict(backend.items[f"{lineage}-v1"]) for lineage in stars_by_story]
    services = rating_agent.Services(
        stories=lambda: iter(rows), judge=lambda row, guidelines: {"stars": stars_by_story[row["lineageId"]], "reason": f"Why {row['lineageId']}."}, execute=execute,
        story=lambda lineage: rating_agent.story_as_it_is(backend, lineage), stories_based_on=lambda reference: [],
        handlers={"guidelines_resolve": lambda arguments, caller: Outcome({"kind": "writing", "found": False, "document": {}, "fieldSources": {}, "layers": [], "warnings": []}, "site"),
                  **rating_handlers.signed_in_handlers(lambda: backend)},
        clock=lambda: 0.0, today=lambda: day)
    result = rating_agent.rate_items(rating_environment(run_id, rung), services)
    backend.add_run(run_id, agent="rate", output={"summary": result["summary"], "result": result, "run_outcome": result["run_outcome"]})
    return result


def announce(backend: UndoBackend, run_id: str, lineage: str, *, stars: int = 4, rung: str = "prepare", send: bool = False) -> dict[str, Any]:
    """The announce agent's run for a Story that went live, for real over this site's records, with the real alert drafter. With ``send`` the email Delivery goes out in the same
    run (the sender stood in for Caducus marks it sent), as an approved Delivery's wake would send it."""
    if f"{lineage}-v1" not in backend.items:
        backend.add_story(lineage, stars=stars, title=f"Story {lineage}")
    candidate = Candidate(StoryRef(lineage, f"{lineage}-v1", 1), "science", "article", [], stars)
    page = SimpleNamespace(title=f"Story {lineage}", dek="A dek.", body="The body.\n", path=f"/science/{lineage}.html")

    def send_email(now):
        if not send:
            return []
        rows = [row for row in backend.rows("Delivery") if row["channel"] == "email" and row.get("state") != "sent"]
        for row in rows:
            backend.update_record("Delivery", {"id": row["id"], "state": "sent"})
        return [dict(backend.records["Delivery"][row["id"]]) for row in rows]

    services = story_wake.Services(state=lambda: ListState(1, {"schemaVersion": 1, "lists": LISTS}), announcements=Announcements(backend, Deliveries(backend, MemoryDeliveryFiles())), read_story=lambda _: candidate,
                                   draft=alert_drafter(lambda _: page, lambda: "https://alpha.example.test"), account_id=ACCOUNT, send_email=send_email)
    environment = run_context.to_environment(run_id, "announce", PolicyState(1, {"agents": {"announce": {"rung": rung}}}), None)
    result = story_wake.announce_story(lineage, f"{lineage}-v1", "stage_entered", "stage_entered.published", "published", environ=environment, services=services,
                                       now="2026-11-23T10:00:00Z")
    backend.add_run(run_id, agent="announce", output={"summary": result["summary"], "result": result, "run_outcome": result["run_outcome"]}, subject=lineage)
    return result
