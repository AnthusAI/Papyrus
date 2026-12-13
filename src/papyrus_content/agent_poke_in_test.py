"""Poke-in: which stopped wakes a resume sends again, and what wake now sends (features_backend/agents/poke-in.feature and kill-switches.feature have the narrative)."""
from __future__ import annotations

import json

import pytest

from papyrus_content import agent_poke_in
from papyrus_content.agent_poke_in import PokeInError, sent_again, stopped_wakes
from papyrus_content.appsync_event import amplify_function_event, user_pool_identity
from papyrus_content.images.handlers import Caller


def change_wake(subject: str, version: str, what: str, agent: str = "announce") -> dict:
    return {"wakeKey": f"{agent}|{subject}|{version}|{what}", "publicationId": "site", "procedureKey": "announce_story", "actorLabel": f"automation:{agent}",
            "input": {"story": subject, "version": version, "change": "rated"},
            "trigger": {"kind": "event", "automationId": agent, "story": subject, "version": version, "summary": f"Agent {agent} woke because Story {subject} was rated"}}


def run(at: str, wake: dict | None, reason: str | None) -> dict:
    return {"id": f"run-{at}", "requestedAt": at, "outcomeReason": reason, "wake": json.dumps(wake) if wake else None}


class Ledger:
    def __init__(self, rows):
        self.rows = rows

    def runs_since(self, automation_id, since):
        return sorted((row for row in self.rows if row["requestedAt"] >= since), key=lambda row: row["requestedAt"])

    def newest_first(self, automation_id):
        return iter(sorted(self.rows, key=lambda row: row["requestedAt"], reverse=True))


def test_each_subject_gets_its_latest_stopped_wake_once():
    first, second, other = change_wake("s1", "v1", "rated:3"), change_wake("s1", "v2", "rated:4"), change_wake("s2", "v1", "rated:5")
    ledger = Ledger([run("2026-11-23T10:00:00Z", first, "paused"), run("2026-11-23T11:00:00Z", other, "paused"), run("2026-11-23T12:00:00Z", second, "paused")])
    assert [wake["wakeKey"] for wake in stopped_wakes(ledger, "announce", "2026-11-23T09:00:00Z")] == [other["wakeKey"], second["wakeKey"]]


def test_a_subject_whose_latest_wake_ran_needs_nothing_and_a_run_that_kept_no_wake_is_left_alone():
    stopped, ran = change_wake("s1", "v1", "rated:3"), change_wake("s1", "v2", "rated:4")
    ledger = Ledger([run("2026-11-23T10:00:00Z", stopped, "paused"), run("2026-11-23T11:00:00Z", ran, "announced"), run("2026-11-23T12:00:00Z", None, "paused")])
    assert stopped_wakes(ledger, "announce", "2026-11-23T09:00:00Z") == []


def test_a_wake_before_the_pause_began_is_not_caught_up():
    ledger = Ledger([run("2026-11-23T08:00:00Z", change_wake("s1", "v1", "rated:3"), "paused")])
    assert stopped_wakes(ledger, "announce", "2026-11-23T09:00:00Z") == []


def test_a_wake_sent_again_keeps_its_subject_and_version_and_says_who_and_why():
    again = sent_again(change_wake("s1", "v2", "rated:4"), marker="resumed-v6", poke="resume", by="Ada", reason="Drafts checked", at="2026-11-23T15:00:00Z")
    assert again["wakeKey"] == "announce|s1|v2|rated:4+resumed-v6"
    assert again["trigger"]["poke"] == {"kind": "resume", "by": "Ada", "reason": "Drafts checked", "at": "2026-11-23T15:00:00Z", "repeats": "announce|s1|v2|rated:4"}
    assert again["trigger"]["summary"].startswith("Ada resumed (Drafts checked)") and again["input"] == {"story": "s1", "version": "v2", "change": "rated"}


def test_a_timer_tick_is_never_sent_again():
    tick = {**change_wake("s1", "v1", "x"), "wakeKey": "rate|schedule|2026-11-23T08:30:00Z"}
    with pytest.raises(PokeInError) as refused:
        sent_again(tick, marker="m", poke="resume", by="Ada", reason="r", at="t")
    assert refused.value.code == "constraint_conflict"


def test_wake_now_sends_the_subjects_latest_wake_once_under_a_persons_request():
    sent = []
    ledger = Ledger([run("2026-11-23T10:00:00Z", change_wake("s1", "v1", "rated:3"), "announced"), run("2026-11-23T11:00:00Z", change_wake("s2", "v1", "rated:4"), "paused")])
    result = agent_poke_in.wake(ledger, sent.append, Caller(kind="person", subject="Edie", request_id="r1"), agent="announce", subject="s1", reason="Draft it today")
    assert [request["wakeKey"] for request in sent] == ["announce|s1|v1|rated:3+woken-r1"]
    assert result["repeats"] == "announce|s1|v1|rated:3" and result["requestedBy"] == "Edie"


def test_wake_now_for_a_subject_the_agent_never_saw_is_not_found_and_an_agent_may_not_ask():
    with pytest.raises(PokeInError) as missing:
        agent_poke_in.wake(Ledger([]), lambda request: None, Caller(kind="person", subject="Edie"), agent="announce", subject="s9", reason="r")
    assert missing.value.code == "not_found" and "never been woken for s9" in missing.value.message
    from papyrus_content.agent_policy.document import PolicyError

    with pytest.raises(PolicyError) as refused:
        agent_poke_in.wake(Ledger([]), lambda request: None, Caller(kind="agent", subject="rate"), agent="announce", subject="s1", reason="r")
    assert refused.value.code == "human_required"


def test_a_redirect_carries_the_words_on_its_wake_and_leaves_them_out_of_the_summary():
    sent = []
    ledger = Ledger([run("2026-11-23T10:00:00Z", change_wake("s1", "v1", "rated:3"), "announced")])
    result = agent_poke_in.redirect(ledger, sent.append, Caller(kind="person", subject="Edie", request_id="r1"), agent="announce", subject="s1", say="  Lead with the benchmark ", at="t")
    (again,) = sent
    assert again["wakeKey"] == "announce|s1|v1|rated:3+redirected-r1" and result["say"] == "Lead with the benchmark" and result["repeats"] == "announce|s1|v1|rated:3"
    assert again["trigger"]["steering"] == {"say": "Lead with the benchmark", "by": "Edie", "at": "t"}
    assert again["trigger"]["poke"] == {"kind": "redirect", "by": "Edie", "at": "t", "repeats": "announce|s1|v1|rated:3"}
    assert again["trigger"]["summary"].startswith("Edie redirected it; this repeats:") and "benchmark" not in again["trigger"]["summary"]


def test_a_later_poke_never_carries_an_earlier_redirects_words():
    redirected = sent_again(change_wake("s1", "v1", "rated:3"), marker="redirected-r1", poke="redirect", by="Edie", reason="", at="t", steering="Lead with the benchmark")
    woken = sent_again(redirected, marker="woken-r2", poke="wake", by="Ada", reason="Again", at="u")
    assert "steering" not in woken["trigger"]


def test_a_redirect_needs_words_a_person_and_a_wake_to_send_again():
    from papyrus_content.agent_policy.document import PolicyError

    with pytest.raises(PolicyError) as blank:
        agent_poke_in.redirect(Ledger([]), lambda request: None, Caller(kind="person", subject="Edie"), agent="announce", subject="s1", say="  ")
    assert blank.value.code == "invalid_input"
    with pytest.raises(PolicyError) as refused:
        agent_poke_in.redirect(Ledger([]), lambda request: None, Caller(kind="agent", subject="rate"), agent="announce", subject="s1", say="Do it")
    assert refused.value.code == "human_required"
    with pytest.raises(PokeInError) as missing:
        agent_poke_in.redirect(Ledger([]), lambda request: None, Caller(kind="person", subject="Edie"), agent="announce", subject="s9", say="Do it")
    assert missing.value.code == "not_found"


def test_the_runner_gives_the_run_the_steering_and_the_run_record_keeps_none_of_it():
    from papyrus_content import procedure_runner

    redirected = sent_again(change_wake("s1", "v1", "rated:3"), marker="redirected-r1", poke="redirect", by="Edie", reason="", at="t", steering="Lead with the benchmark")
    given = procedure_runner.steering_input(redirected)
    assert given["input"]["steering"] == {"say": "Lead with the benchmark", "by": "Edie", "at": "t"} and given["input"]["story"] == "s1"
    kept = procedure_runner.kept_wake(given)["wake"]
    assert "steering" not in kept["trigger"] and "steering" not in kept["input"] and kept["input"]["story"] == "s1"
    plain = change_wake("s1", "v1", "rated:3")
    assert procedure_runner.steering_input(plain) is plain and procedure_runner.kept_wake(plain)["wake"] is plain


def test_the_automation_page_function_redirects_for_an_editor_and_refuses_anyone_else():
    from papyrus_content.automation_view import handle

    class Client:
        tenant_id = None

        def list_by_index(self, *args, **kwargs):
            return []

        def iterate_newest_first(self, index_name, key):
            yield {"id": "run-1", "requestedAt": "2026-11-23T10:00:00Z", "wake": json.dumps(change_wake("s1", "v1", "rated:3"))}

    sent = []
    request = json.dumps({"op": "agents_redirect", "agent": "announce", "subject": "s1", "say": "Lead with the benchmark"})
    editor, reader = user_pool_identity("edie", ["editor"]), user_pool_identity("rita", ["reader"])
    answer = handle(amplify_function_event("Mutation", "agentWake", {"input": request}, editor), env={}, client_factory=Client, invoker=sent.append)
    assert answer["ok"] is True and answer["result"]["say"] == "Lead with the benchmark" and sent[0]["trigger"]["steering"]["say"] == "Lead with the benchmark"
    assert handle(amplify_function_event("Mutation", "agentWake", {"input": request}, reader), env={}, client_factory=Client, invoker=sent.append)["error"] == "not_authorized"
    bad = json.dumps({"op": "agents_redirect", "agent": "announce", "subject": "s1"})
    assert handle(amplify_function_event("Mutation", "agentWake", {"input": bad}, editor), env={}, client_factory=Client, invoker=sent.append)["error"] == "invalid_input"
    assert len(sent) == 1


def test_the_automation_page_function_wakes_for_an_editor_and_refuses_anyone_else():
    from papyrus_content.automation_view import handle

    class Client:
        tenant_id = None

        def list_by_index(self, *args, **kwargs):
            return []

        def iterate_newest_first(self, index_name, key):
            assert index_name == "procedureRunWakesByAutomation" and key == "announce"
            yield {"id": "run-1", "requestedAt": "2026-11-23T10:00:00Z", "wake": json.dumps(change_wake("s1", "v1", "rated:3"))}

    sent = []
    wake_input = json.dumps({"op": "agents_wake", "agent": "announce", "subject": "s1", "reason": "Draft it today"})
    editor = user_pool_identity("edie", ["editor"])
    answer = handle(amplify_function_event("Mutation", "agentWake", {"input": wake_input}, editor), env={}, client_factory=Client, invoker=sent.append)
    assert answer["ok"] is True and answer["result"]["subject"] == "s1" and len(sent) == 1 and sent[0]["trigger"]["poke"]["kind"] == "wake"
    reader = user_pool_identity("rita", ["reader"])
    assert handle(amplify_function_event("Mutation", "agentWake", {"input": wake_input}, reader), env={}, client_factory=Client, invoker=sent.append)["error"] == "not_authorized"
    bad = json.dumps({"agent": "announce", "subject": "s1"})
    assert handle(amplify_function_event("Mutation", "agentWake", {"input": bad}, editor), env={}, client_factory=Client, invoker=sent.append)["error"] == "invalid_input"
    assert len(sent) == 1


def test_the_grammar_help_names_every_flag_the_generated_spec_has():
    """The poke-in operations moved from ``agents`` to the ``procedures`` group; the help of the command each one went to must name every flag of the operation."""
    import re

    from papyrus_content.grammar_help import render_help
    from papyrus_content.images.cli_generated import COMMANDS

    entries = [entry for entry in COMMANDS if entry["group"] == "agents"]
    assert sorted(entry["op"] for entry in entries) == ["agents_evidence", "agents_pause", "agents_pauses", "agents_redirect", "agents_resume", "agents_run_writes", "agents_runbook", "agents_undo", "agents_wake", "agents_wake_overdue"]
    went_to = {"pause": ("pause",), "resume": ("resume",), "pauses": ("pauses", "list"), "wake": ("wake",), "redirect": ("redirect",), "wake-overdue": ("overdue", "wake"), "writes": ("runs", "show"), "runbook": ("runbook", "show"), "evidence": ("evidence", "show"), "undo": ("runs", "undo")}
    for entry in entries:
        help_text = render_help(("procedures", *went_to[entry["words"][-1]]), lambda verb: True, surface="cli")
        # --input-file and --dry-run are the old generic spelling; the grammar takes a body with --body-file and previews with --dry-run only where it writes.
        for flag in {flag for flag in re.findall(r"--[a-z-]+", entry["usage"]) if not flag.startswith("--no-")} - {"--input-file", "--dry-run"}:
            assert flag in help_text, (entry["words"], flag)


def test_the_automation_page_function_undoes_a_run_for_an_editor_and_refuses_anyone_else():
    from papyrus_content.agent_run_undo_fakes import UndoBackend, rate
    from papyrus_content.automation_view import handle

    backend = UndoBackend()
    rate(backend, "run-1", {"s1": 4})
    request = json.dumps({"op": "agents_undo", "run": "run-1", "reason": "Wrong guidelines"})

    def answer(identity, body=request):
        return handle(amplify_function_event("Mutation", "agentWake", {"input": body}, identity), env={}, client_factory=lambda: backend)

    assert answer(user_pool_identity("rita", ["reader"]))["error"] == "not_authorized" and backend.suggestion("s1")["starSuggestion"] == 4
    done = answer(user_pool_identity("edie", ["editor"], email="edie@example.test"))
    assert done["ok"] is True and done["result"]["undoneBy"] == "edie@example.test" and done["result"]["counts"]["restored"] == 2 and backend.suggestion("s1") == {}
    assert answer(user_pool_identity("edie", ["editor"]), json.dumps({"op": "agents_undo", "run": "run-1"}))["error"] == "invalid_input", "the reason is required"
    refused = answer(user_pool_identity("edie", ["editor"]), json.dumps({"op": "agents_undo", "run": "nope", "reason": "r"}))
    assert (refused["ok"], refused["error"]) == (False, "not_found")
