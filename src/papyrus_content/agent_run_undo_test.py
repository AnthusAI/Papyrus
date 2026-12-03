"""Undoing a run, and the list of writes a run keeps for it (the behaviour is features_backend/agents/poke-in.feature)."""
from __future__ import annotations

import json

import pytest

from papyrus_content import agent_run_undo as undo_module
from papyrus_content import agent_run_writes as writes
from papyrus_content.agent_gate import GateRun
from papyrus_content.agent_policy.document import PolicyError
from papyrus_content.agent_policy.resolve import PolicyState
from papyrus_content.agent_poke_in import PokeInError
from papyrus_content.agent_run_undo_fakes import TENANT, UndoBackend, announce, rate
from papyrus_content.images.handlers import Caller, Outcome, execute

EDIE = Caller(kind="person", subject="edie@example.test")


def undo(backend, run_id, reason="Wrong guidelines", caller=EDIE):
    return undo_module.undo(backend, TENANT, caller, run_id=run_id, reason=reason)


def statuses(answer):
    return {change["id"]: change["status"] for change in answer["changes"]}


# --- the rating agent's run ----------------------------------------------------------------------------------------------------------------------------


def test_the_rating_run_lists_each_suggestion_and_the_review_it_wrote_and_nothing_else():
    backend = UndoBackend()
    result = rate(backend, "run-1", {"s1": 4, "s2": 5})
    assert result["writes"] == [
        {"kind": "rating_suggestion", "id": "s1", "operation": "ratings_suggest", "stars": 4},
        {"kind": "rating_suggestion", "id": "s2", "operation": "ratings_suggest", "stars": 5},
        {"kind": "rating_review", "id": "rr-ratings-2026-11-23", "operation": "ratings_suggestions_review", "stories": ["s1", "s2"]},
    ]
    assert "Why s1" not in json.dumps(result["writes"]), "the list names records; it keeps no text"


def test_a_run_below_the_rung_that_writes_lists_no_writes():
    backend = UndoBackend()
    assert rate(backend, "run-1", {"s1": 4}, rung="observe")["writes"] == []
    answer = undo(backend, "run-1")
    assert answer["changes"] == [] and answer["says"] == "The run wrote nothing, so there is nothing to undo."


def test_undoing_the_run_takes_each_suggestion_off_and_withdraws_the_review_when_none_is_left():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4, "s2": 3})
    answer = undo(backend, "run-1")
    assert statuses(answer) == {"s1": "restored", "s2": "restored", "rr-ratings-2026-11-23": "restored"}
    assert backend.suggestion("s1") == {} and backend.suggestion("s2") == {}
    assert backend.records["ReviewRequest"]["rr-ratings-2026-11-23"]["state"] == "withdrawn"
    assert answer["counts"] == {"restored": 3, "already_undone": 0, "changed_since": 0, "cannot_undo": 0}


def test_a_story_a_person_rated_since_keeps_the_rating_the_suggestion_and_its_review_row():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4, "s2": 3})
    backend.rate("s2", 5, by="ada")
    answer = undo(backend, "run-1")
    assert statuses(answer) == {"s1": "restored", "s2": "changed_since", "rr-ratings-2026-11-23": "restored"}
    assert backend.items["s2-v1"]["starRating"] == 5 and backend.suggestion("s2")["starSuggestion"] == 3
    review = backend.records["ReviewRequest"]["rr-ratings-2026-11-23"]
    assert review["state"] == "open" and [link["id"] for link in json.loads(review["links"])] == ["s2"]
    assert "A person rated s2 5 stars since" in next(change["says"] for change in answer["changes"] if change["id"] == "s2")


def test_a_suggestion_a_later_run_made_is_not_this_runs_to_take_back():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    backend.update_record("Item", {"id": "s1-v1", "starSuggestionRun": "run-2", "starSuggestion": 3})
    answer = undo(backend, "run-1")
    assert statuses(answer)["s1"] == "changed_since" and backend.suggestion("s1")["starSuggestionRun"] == "run-2"
    assert "another run (run-2)" in answer["changes"][0]["says"]


def test_an_answered_review_is_left_as_it_is_because_it_records_what_people_decided():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    backend.update_record("ReviewRequest", {"id": "rr-ratings-2026-11-23", "state": "answered"})
    answer = undo(backend, "run-1")
    assert statuses(answer)["rr-ratings-2026-11-23"] == "changed_since" and backend.records["ReviewRequest"]["rr-ratings-2026-11-23"]["state"] == "answered"
    assert backend.suggestion("s1") == {}, "the suggestion itself is still taken back"


def test_a_review_shared_with_another_runs_stories_keeps_their_rows():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    rate(backend, "run-2", {"s2": 3})
    answer = undo(backend, "run-1")
    review = backend.records["ReviewRequest"]["rr-ratings-2026-11-23"]
    assert review["state"] == "open" and [link["id"] for link in json.loads(review["links"])] == ["s2"]
    assert review["reason"] == "1 rating suggested, 0 five-star candidates"
    assert statuses(answer)["rr-ratings-2026-11-23"] == "restored" and backend.suggestion("s2")["starSuggestionRun"] == "run-2"


def test_undoing_a_run_twice_changes_nothing_more_and_records_both_requests():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4, "s2": 5})
    undo(backend, "run-1", "First")
    writes_after_first = len(backend.writes)
    second = undo(backend, "run-1", "Again")
    assert set(statuses(second).values()) == {"already_undone"}
    assert [write for write in backend.writes[writes_after_first:]] == [("update", "ProcedureRun", "run-1")], "only the record of who asked is written"
    kept = backend.run_output("run-1")["undo"]
    assert [(entry["by"], entry["reason"]) for entry in kept] == [("edie@example.test", "First"), ("edie@example.test", "Again")]
    assert "result" in backend.run_output("run-1"), "the rest of the output is as the run left it"


def test_the_suggestion_is_cleared_only_while_it_is_still_the_runs_even_if_it_changes_after_the_check(monkeypatch):
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    real = backend.update_record_if

    def somebody_suggests_first(model, record, condition):
        if model == "Item":
            backend.update_record("Item", {"id": record["id"], "starSuggestionRun": "run-2"})
        return real(model, record, condition)

    monkeypatch.setattr(backend, "update_record_if", somebody_suggests_first)
    answer = undo(backend, "run-1")
    assert statuses(answer)["s1"] == "changed_since" and backend.suggestion("s1")["starSuggestionRun"] == "run-2"


# --- the announce agent's run --------------------------------------------------------------------------------------------------------------------------


def test_the_announce_run_lists_the_delivery_it_drafted_and_a_sent_one_only_as_sent():
    drafted = announce(UndoBackend(), "run-1", "s1")["writes"]
    assert [(write["kind"], write["channel"]) for write in drafted] == [("delivery_created", "email")] and drafted[0]["announcement"].startswith("announcement-")
    sent = announce(UndoBackend(), "run-1", "s1", send=True)["writes"]
    assert [write["kind"] for write in sent] == ["delivery_sent"]


def test_undoing_an_announce_run_withdraws_a_delivery_that_had_not_gone_and_cancels_its_announcement():
    backend = UndoBackend()
    written = announce(backend, "run-1", "s1")["writes"]
    answer = undo(backend, "run-1")
    assert statuses(answer) == {written[0]["id"]: "restored"} and "its Announcement is cancelled" in answer["changes"][0]["says"]
    (delivery,) = backend.rows("Delivery")
    (announcement,) = backend.rows("AnnouncementDecision")
    assert (delivery["state"], announcement["state"]) == ("withdrawn", "cancelled")
    assert statuses(undo(backend, "run-1")) == {written[0]["id"]: "already_undone"}


def test_a_delivery_that_went_out_is_listed_and_not_touched():
    backend = UndoBackend()
    written = announce(backend, "run-1", "s1", send=True)["writes"]
    before = backend.rows("Delivery")
    answer = undo(backend, "run-1")
    assert statuses(answer) == {written[0]["id"]: "cannot_undo"} and "went out on email" in answer["changes"][0]["says"]
    assert backend.rows("Delivery") == before, "undo wrote nothing to a Delivery that went"
    assert answer["counts"]["cannot_undo"] == 1


def test_a_delivery_a_correction_replaced_is_left_alone():
    backend = UndoBackend()
    written = announce(backend, "run-1", "s1")["writes"]
    backend.update_record("Delivery", {"id": written[0]["id"], "state": "superseded", "supersededBy": "d2"})
    assert statuses(undo(backend, "run-1")) == {written[0]["id"]: "changed_since"}


# --- the writes the other operations make and the lists the runs keep ---------------------------------------------------------------------------------


def test_a_write_the_list_has_no_witness_for_is_listed_as_unrecorded_and_never_reversed():
    backend = UndoBackend()
    backend.add_run("run-1", agent="research", output={"result": {writes.KEY: writes.witness("handoffs_request", {"story": "s"}, {"assignmentId": "a-1"})}})
    answer = undo(backend, "run-1")
    assert [(change["kind"], change["status"]) for change in answer["changes"]] == [("unrecorded", "cannot_undo")]
    assert "handoffs_request changed something this record does not describe" in answer["changes"][0]["says"]


def test_a_change_the_agent_made_that_nothing_takes_back_is_listed_with_its_reason():
    backend = UndoBackend()
    backend.add_run("run-1", agent="announce", output={"result": {writes.KEY: [writes.not_reversible("issue-1", "announce", "Cancelled the earlier issue.")]}})
    answer = undo(backend, "run-1")
    assert answer["changes"][0]["status"] == "cannot_undo" and answer["changes"][0]["says"].startswith("Cancelled the earlier issue. Undo did not touch it")


def test_every_gated_write_is_added_to_the_run_as_it_is_made_and_a_read_a_refusal_and_a_person_add_nothing():
    gate = GateRun(PolicyState(1, {"agents": {"rate": {"rung": "propose"}}}), "rate", "run-1")
    agent = Caller(kind="agent", subject="rate", gate_run=gate)
    handlers = {"ratings_suggest": lambda arguments, caller: Outcome({"lineageId": "s1", "stars": 3, "candidate": False}, "site"),
                "ratings_set": lambda arguments, caller: Outcome({"lineageId": "s1", "stars": 3}, "site"),
                "guidelines_get": lambda arguments, caller: Outcome({"kind": "writing", "found": False}, "site")}
    assert execute("ratings_suggest", {"story": "s1", "stars": 3}, agent, handlers)["ok"]
    assert execute("guidelines_get", {"kind": "writing"}, agent, handlers)["ok"]
    assert not execute("ratings_set", {"story": "s1", "stars": 3}, agent, handlers)["ok"], "a rating is a person's alone: the gate refuses it"
    assert execute("ratings_suggest", {"story": "s1", "stars": 4}, Caller(kind="person"), handlers)["ok"]
    assert gate.writes == [writes.entry(writes.RATING_SUGGESTION, "s1", "ratings_suggest", stars=3)]


def test_the_run_list_shows_what_the_run_wrote_in_words_and_who_undid_it():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    undo(backend, "run-1", "Wrong guidelines")
    shown = undo_module.run_writes(backend, TENANT, run_id="run-1")
    assert [write["says"] for write in shown["writes"]] == ["Suggested 4 stars for s1.", "Put 1 Story in review rr-ratings-2026-11-23."]
    assert shown["undone"] == [{"by": "edie@example.test", "at": shown["undone"][0]["at"], "reason": "Wrong guidelines"}] and shown["agent"] == "rate"


# --- what undo refuses ---------------------------------------------------------------------------------------------------------------------------------


def test_an_agent_may_not_undo_and_a_reason_is_needed():
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    with pytest.raises(PolicyError) as refused:
        undo(backend, "run-1", caller=Caller(kind="agent", subject="rate"))
    assert refused.value.code == "human_required" and backend.suggestion("s1")["starSuggestion"] == 4
    with pytest.raises(PolicyError) as missing:
        undo(backend, "run-1", reason="  ")
    assert missing.value.code == "invalid_input"


@pytest.mark.parametrize("run, code, words", [
    (None, "not_found", "There is no run run-2 on this site"),
    ({"output": None}, "constraint_conflict", "recorded no list of what it wrote"),
    ({"output": {"result": {"summary": "done"}}}, "constraint_conflict", "recorded no list of what it wrote"),
    ({"output": None, "status": "started"}, "constraint_conflict", "not completed"),
])
def test_a_run_that_recorded_no_list_is_refused_in_words_and_nothing_is_changed(run, code, words):
    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    if run is not None:
        backend.add_run("run-2", agent="research", output=run["output"], status=run.get("status", "completed"))
    before = backend.suggestion("s1"), len(backend.writes)
    with pytest.raises(PokeInError) as refused:
        undo(backend, "run-2")
    assert refused.value.code == code and words in refused.value.message
    assert (backend.suggestion("s1"), len(backend.writes)) == before


def test_a_run_of_another_site_is_not_found(monkeypatch):
    from papyrus_content import tenancy

    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    backend.records["ProcedureRun"]["run-1"]["tenantId"] = "beta"
    monkeypatch.setattr(tenancy, "TENANT_MODELS", {*tenancy.TENANT_MODELS, "ProcedureRun"})
    with pytest.raises(PokeInError) as refused:
        undo(backend, "run-1")
    assert refused.value.code == "not_found" and backend.suggestion("s1")["starSuggestion"] == 4
