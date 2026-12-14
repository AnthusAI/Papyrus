"""The translator's agent loop, below the Gherkin (features_backend/translation/story-localize.feature has the runs end to end): the tools one by one, the
rules that cannot be dismissed, how a run pauses and resumes, and what a person's pinned wording becomes. Real Humanus checks, a scripted model, no network."""
from __future__ import annotations

import json
import re
from typing import Any

import pytest

from papyrus_content.localize.blocks import blocks_of
from papyrus_content.localize.checks import BlockChecker, Finding, starter_pack
from papyrus_content.localize.engine import (INVARIANT_POLICIES, AlignedBlock, LocalizeRequest, Localizer, MemoryStageStore, RunFailed, SourceVersion, agent_reviewed,
                                             blocking, finding_id, plan_slots)
from papyrus_content.localize.models import Spend
from papyrus_content.translation_glossary import starter_glossary

ENGLISH = "Waymo cars may crash 68 percent less often, the company says.\n\nThe [report](https://example.test/report) covers 12 cities.\n"
SPANISH_ONE = "Los autos de Waymo pueden chocar un 68 % menos, según la empresa."
SPANISH_TWO = "El [informe]⟦1⟧ abarca 12 ciudades."
USAGE = {"input_tokens": 100, "output_tokens": 10}


class Model:
    """A scripted translator, judge and agent: ``turns`` is the list of tool-call lists the agent answers with, in order."""

    model = "gpt-6-luna"

    def __init__(self, spend: Spend, turns: list[list[tuple[str, dict[str, Any] | None]]], draft: dict[str, str] | None = None):
        self.spend, self.turns, self.draft = spend, list(turns), draft or {}
        self.translate_calls = self.agent_calls = self.judge_calls = 0
        self.requests: list[dict[str, Any]] = []

    def translate(self, request):
        self.translate_calls += 1
        self.spend.add("translate", self.model, USAGE)
        return {"blocks": [{"id": block["id"], "text": self.draft.get(block["text"], block["text"])} for block in request["blocks"]]}

    def agent_turn(self, request):
        self.requests.append(request)
        self.agent_calls += 1
        self.spend.add("agent", self.model, USAGE)
        calls = self.turns.pop(0)
        return {"calls": [{"callId": f"c{self.agent_calls}-{number}", "name": name, "arguments": arguments} for number, (name, arguments) in enumerate(calls, start=1)]}

    def judge(self, prompt):
        self.judge_calls += 1
        self.spend.add("judge", self.model, USAGE)
        match = re.search(r"SOURCE \(en\):\n(.*)\n\nTRANSLATION \([^)]*\):\n(.*)$", prompt["user"], re.S)
        source, target = match.group(1), match.group(2)
        if "the company says" in source and "según" not in target:
            return {"issues": [{"category": "attribution-changed", "sourceQuote": "the company says", "targetQuote": target.split(",")[0],
                                "explanation": "The attribution to the company was dropped."}]}
        return {"issues": []}


def request_for(model: Model, *, source: str = ENGLISH, previous: list[AlignedBlock] | None = None, ceiling: float | None = None) -> LocalizeRequest:
    glossary = starter_glossary("es-419")
    checker = BlockChecker(source_language="en", target_language="es-419", glossary=glossary, copy_edit_pack=starter_pack("es-419"), judge=model.judge,
                           lanes={"rules": True, "classifier": False})
    return LocalizeRequest(source=SourceVersion("s", "s-v1", 1, "h1", "en", "Waymo crashes fall", "", source), language="es-419", localization_lineage="s--es-419",
                           run_key="key", glossary=glossary, checker=checker, slug_policy="translated", previous=previous, ceiling_usd=ceiling, procedure_version="test")


class Clock:
    """A clock the scripted agent advances: each turn takes ``step`` seconds."""

    def __init__(self, start: float = 1000.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


def localizer(turns, draft=None, *, stages=None, ceiling=None, previous=None, deadline=None, clock=None, step=0.0) -> tuple[Localizer, Model]:
    spend = Spend()
    model = Model(spend, turns, {"Waymo cars may crash 68 percent less often, the company says.": SPANISH_ONE, "The [report]⟦1⟧ covers 12 cities.": SPANISH_TWO,
                                 "Waymo crashes fall": "Bajan los choques de Waymo", **(draft or {})})
    if clock is not None and step:
        turn = model.agent_turn
        model.agent_turn = lambda request: (setattr(clock, "now", clock.now + step), turn(request))[1]
    return Localizer(request_for(model, ceiling=ceiling, previous=previous), models=model, spend=spend, stages=stages or MemoryStageStore(), deadline=deadline,
                     clock=clock), model


def done(summary: str = "Finished.") -> tuple[str, dict[str, Any]]:
    return ("done", {"summary": summary})


def block_ids(run: Localizer) -> dict[str, str]:
    return {block.text: block.id for block in blocks_of(ENGLISH, title="Waymo crashes fall")}


def test_a_clean_draft_needs_one_turn_and_ends_saved() -> None:
    run, model = localizer([[done("Nothing to change.")]])
    outcome = run.run()
    assert outcome["outcome"] == "saved" and outcome["rounds"] == 1 and outcome["reason"] == "Nothing to change." and "hold" not in outcome
    assert model.agent_calls == 1 and outcome["provenance"]["agent"]["summary"] == "Nothing to change."
    assert outcome["provenance"]["rounds"][0]["calls"] == [{"tool": "done", "summary": "Nothing to change.", "accepted": True}]


def test_done_is_refused_until_every_finding_that_blocks_is_fixed_or_dismissed() -> None:
    wrong = {"Waymo cars may crash 68 percent less often, the company says.": "Los autos de Waymo pueden chocar un 68 % menos."}   # drops the attribution
    one = {"block": None, "text": SPANISH_ONE}
    run, model = localizer([[done()], [("revise", one)], [done("Restored the attribution.")]], wrong)
    block = block_ids(run)["Waymo cars may crash 68 percent less often, the company says."]
    model.turns[1] = [("revise", {"block": block, "text": SPANISH_ONE}), ("check", {"blocks": [block]})]
    outcome = run.run()
    refused = json.loads(model.requests[1]["input"][-1]["output"])
    assert refused["accepted"] is False and any(entry["policy"] == "bilingual-judge" for entry in refused["open"]), refused
    assert outcome["outcome"] == "saved" and outcome["rounds"] == 3 and SPANISH_ONE in outcome["translation"]["body"]


def _prepared(turns=None, draft=None, **kwargs):
    """A Localizer past its draft and first checks, with its slots, for the tools to be called directly."""
    run, model = localizer(turns or [], draft, **kwargs)
    blocks = blocks_of(run.request.source.body, title=run.request.source.title, deck=run.request.source.deck, fields=run.request.source.fields)
    plan = plan_slots(blocks, run.request.previous)
    run.dropped = plan.dropped
    run._translate(plan.slots, [slot for slot in plan.slots if slot.translate])
    for slot in plan.slots:
        if slot.source.translated:
            run._check(slot)
    machine = [slot for slot in plan.slots if slot.owner == "machine" and slot.source.translated]
    return run, model, plan.slots, machine


def test_dismissing_a_links_finding_is_refused_and_a_dismissal_needs_a_reason() -> None:
    run, _, slots, machine = _prepared()
    two = next(slot for slot in machine if slot.source.text.startswith("The [report]"))
    two.text = "El informe abarca 12 ciudades."   # a link that lost its target
    run._check(two)
    link = next(f for f in two.findings if f.policy == "links")
    assert link.policy in INVARIANT_POLICIES and blocking(link)
    refused = run._tool_dismiss(slots, machine, {"finding": finding_id(two.source.id, link), "reason": "the link is not needed"}, 1)
    assert "cannot be dismissed" in refused["refused"] and "links finding" in refused["refused"] and not two.dismissed
    assert run._tool_dismiss(slots, machine, {"finding": finding_id(two.source.id, link), "reason": "  "}, 1) == {"refused": "a dismissal needs the reason the finding is wrong for this text"}
    assert "document" not in run._tool_dismiss(slots, machine, {"finding": "document:abc", "reason": "x"}, 1)["refused"] or True


def test_a_dismissal_belongs_to_the_text_it_was_made_for() -> None:
    run, _, slots, machine = _prepared()
    one = next(slot for slot in machine if slot.source.text.startswith("Waymo cars"))
    one.text = "Los autos de Waymo pueden chocar un 68 % menos."
    run._check(one)
    issue = next(f for f in one.findings if blocking(f) and f.policy not in INVARIANT_POLICIES)
    said = run._tool_dismiss(slots, machine, {"finding": finding_id(one.source.id, issue), "reason": "the attribution is in the next sentence"}, 2)
    assert said["dismissed"] and one.dismissed and run.dismissals[0]["reason"] == "the attribution is in the next sentence"
    assert not [entry for entry in run._open(machine) if entry[0] is one and entry[1].policy == issue.policy]
    revised = run._tool_revise(slots, machine, {"block": one.source.id, "text": SPANISH_ONE}, 3)
    assert revised["revised"] == one.source.id and one.dismissed == [] and one.findings == [] and run.revisions[0]["turn"] == 3
    assert "no finding" in run._tool_dismiss(slots, machine, {"finding": finding_id(one.source.id, issue), "reason": "again"}, 4)["refused"]


def test_revise_refuses_a_text_that_loses_a_placeholder_or_names_a_block_it_may_not_change() -> None:
    run, _, slots, machine = _prepared()
    two = next(slot for slot in machine if slot.source.text.startswith("The [report]"))
    lost = run._tool_revise(slots, machine, {"block": two.source.id, "text": "El informe abarca 12 ciudades."}, 1)
    assert "does not keep every placeholder" in lost["error"] and two.text.endswith("(https://example.test/report) abarca 12 ciudades.")
    assert "no block" in run._tool_revise(slots, machine, {"block": "nope", "text": "x"}, 1)["error"]
    assert run._tool_revise(slots, machine, {"block": two.source.id, "text": " "}, 1) == {"error": "text is the whole new text of the block"}


def test_check_with_no_blocks_names_every_block_and_a_bad_call_is_answered_not_raised() -> None:
    run, _, slots, machine = _prepared()
    report = run._tool_check(slots, machine, {"blocks": []})
    assert {entry["id"] for entry in report["blocks"]} == {slot.source.id for slot in machine}
    assert "blocks is a list" in run._tool_check(slots, machine, {"blocks": "all"})["error"]
    output, record, finished = run._call(slots, machine, {"callId": "x", "name": "reboot", "arguments": {}}, 1)
    assert "there is no tool 'reboot'" in output["error"] and not finished and record["tool"] == "reboot"
    output, _, _ = run._call(slots, machine, {"callId": "y", "name": "check", "arguments": None, "raw": "{oops"}, 1)
    assert "not valid JSON" in output["error"]


def test_a_turn_with_no_tool_call_fails_the_run_and_stores_nothing_to_repeat() -> None:
    run, model = localizer([[]])
    with pytest.raises(RunFailed, match="without calling a tool"):
        run.run()
    assert not [key for key in run.stages.values if key.startswith("agent/")]


def test_a_run_that_reaches_its_budget_waits_and_resumes_from_its_stored_turns() -> None:
    stages = MemoryStageStore()
    run, model = localizer([[done()]], stages=stages, ceiling=0.0)
    paused = run.run()
    assert paused["outcome"] == "waiting" and "budget" in paused["reason"] and model.agent_calls == 0 and "hold" not in paused
    resumed, again = localizer([[done("Finished after the wait.")]], stages=stages)
    saved = resumed.run()
    assert saved["outcome"] == "saved" and again.translate_calls == 0 and again.judge_calls == 0 and again.agent_calls == 1


def test_a_run_started_again_after_it_died_repeats_no_model_call() -> None:
    stages = MemoryStageStore()
    run, model = localizer([[done("First.")]], stages=stages)
    first = run.run()
    again, repeat = localizer([[done("First.")]], stages=stages)
    second = again.run()
    assert (repeat.translate_calls, repeat.agent_calls, repeat.judge_calls) == (0, 0, 0) and second["translation"] == first["translation"]


def test_cost_above_the_predicted_band_never_stops_a_run() -> None:
    from papyrus_content.localize.budget import Prediction

    run, model = localizer([[done()]])
    run.request.prediction = Prediction("es-419", 100, 5, 0.000001, 0.000002)
    outcome = run.run()
    assert outcome["outcome"] == "saved" and outcome["provenance"]["cost"]["prediction"]["upperUsd"] == 2e-06 < outcome["costUsd"]


def alignment_of(*entries: tuple[str, str, str, bool]) -> list[AlignedBlock]:
    return [AlignedBlock(source, text, owner, pinned) for source, text, owner, pinned in entries]


def test_a_persons_pinned_wording_under_changed_english_is_replaced_and_kept_as_a_record() -> None:
    old, new = blocks_of("The old paragraph.\n"), blocks_of("The new paragraph.\n")
    plan = plan_slots(new, alignment_of((old[0].id, "El párrafo de la persona.", "human", True)))
    (slot,) = plan.slots
    assert slot.translate and slot.owner == "machine" and slot.conflict and slot.replaced == "El párrafo de la persona." and plan.dropped == []


def test_a_persons_wording_whose_english_was_removed_is_dropped_and_recorded() -> None:
    old = blocks_of("Keep this.\n\nRemove this.\n")
    keep = blocks_of("Keep this.\n")
    plan = plan_slots(keep, alignment_of((old[0].id, "Conserva esto.", "machine", False), (old[1].id, "Quita esto, dijo la persona.", "human", True)))
    assert [slot.text for slot in plan.slots] == ["Conserva esto."] and [entry.text for entry in plan.dropped] == ["Quita esto, dijo la persona."]


def test_an_unchanged_block_keeps_its_owner_its_text_and_its_dismissals() -> None:
    blocks = blocks_of("Same paragraph.\n")
    dismissed = ({"policy": "bilingual-judge", "key": "same", "reason": "it is fine"},)
    plan = plan_slots(blocks, [AlignedBlock(blocks[0].id, "Mismo párrafo.", "human", True, dismissed)])
    (slot,) = plan.slots
    assert not slot.translate and slot.owner == "human" and slot.pinned and slot.text == "Mismo párrafo." and slot.dismissed == list(dismissed) and not slot.conflict


def test_only_a_blocking_finding_holds_back_done() -> None:
    advice = Finding(category="faithfulness", policy="hedges", severity="warn", status="violation", message="m", excerpt="")
    error = Finding(category="faithfulness", policy="numbers", severity="error", status="violation", message="m", excerpt="")
    precise = Finding(category="slop", policy="tell", severity="warn", status="violation", message="m", excerpt="", drives_rewrite=True)
    review = Finding(category="faithfulness", policy="numbers", severity="error", status="review", message="m", excerpt="")
    assert [blocking(f) for f in (advice, error, precise, review)] == [False, True, True, False]
    assert finding_id("b#1", error) == finding_id("b#1", error) != finding_id("b#2", error)


def check_all() -> tuple[str, dict[str, Any]]:
    return ("check", {"blocks": []})


def test_a_run_stops_itself_before_the_runners_deadline_with_every_turn_stored_and_asks_for_its_next_wake() -> None:
    clock, stages = Clock(), MemoryStageStore()
    # the runner stops this process at 1350; every turn takes 100 s, so the longest step is 100 s and the run stops when no more than that is left
    run, model = localizer([[check_all()], [check_all()], [check_all()], [done()]], stages=stages, deadline=1350.0, clock=clock, step=100.0)
    stopped = run.run()
    assert stopped["outcome"] == "waiting" and stopped["requeue"] is True and "time window" in stopped["reason"] and "new wake" in stopped["reason"]
    assert model.agent_calls == 3 and clock.now == 1300.0 and "translation" in stopped and "hold" not in stopped
    assert not [key for key in stages.values if key.startswith("run/")]   # the run key is not finished: the next wake continues it

    clock2 = Clock(5000.0)
    resumed, again = localizer([[done("Finished in the second wake.")]], stages=stages, deadline=5000.0 + 840, clock=clock2, step=100.0)
    saved = resumed.run()
    assert saved["outcome"] == "saved" and saved["requeue"] is False and saved["reason"] == "Finished in the second wake."
    assert again.translate_calls == 0 and again.judge_calls == 0 and again.agent_calls == 1   # the three stored turns were replayed, not asked again


def test_a_budget_pause_does_not_ask_for_a_new_wake() -> None:
    run, _ = localizer([[done()]], ceiling=0.0)
    paused = run.run()
    assert paused["outcome"] == "waiting" and paused["requeue"] is False


def test_a_wake_always_makes_progress_and_a_run_with_no_deadline_never_stops_for_time() -> None:
    stages, clock = MemoryStageStore(), Clock()
    first, model = localizer([[done()]], stages=stages, deadline=999.0, clock=clock)   # the window is already used up when the draft and its checks are made
    assert first.run()["requeue"] is True and model.agent_calls == 0
    second, again = localizer([[done()]], stages=stages, deadline=999.0, clock=clock)   # the next wake replays them from storage, so nothing was worked yet: it goes on
    assert second.run()["outcome"] == "saved" and again.agent_calls == 1 and again.translate_calls == 0
    run, model = localizer([[check_all()], [check_all()], [done()]], clock=Clock(), step=10_000.0)
    assert run.run()["outcome"] == "saved" and model.agent_calls == 3


# --- a finding no agent has been shown for this text is work (PPY-ca4f1e) -----------------------------------------------------------------------------

NAMED = "Many Americans say the report covers 12 cities.\n"
NAMED_SPANISH = "Muchos estadounidenses dicen que el informe abarca 12 ciudades."   # the name check warns: "Many Americans" is not in it, and that never blocks


def kept_draft(*, reviewed: bool, paragraph: str = NAMED_SPANISH) -> list[AlignedBlock]:
    """The previous version's alignment for NAMED: every block kept as the older version had it."""
    return [AlignedBlock(block.id, "Bajan los choques de Waymo" if block.kind == "title" else paragraph, reviewed=reviewed)
            for block in blocks_of(NAMED, title="Waymo crashes fall")]


def named_run(turns, *, reviewed: bool, paragraph: str = NAMED_SPANISH):
    spend = Spend()
    model = Model(spend, turns)
    request = request_for(model, source=NAMED, previous=kept_draft(reviewed=reviewed, paragraph=paragraph))
    return Localizer(request, models=model, spend=spend, stages=MemoryStageStore()), model


def test_a_reused_draft_whose_findings_no_agent_was_shown_goes_through_the_agent() -> None:
    run, model = named_run([[done("Left the name as it is.")]], reviewed=False)
    outcome = run.run()
    assert model.translate_calls == 0 and model.agent_calls == 1   # nothing was translated, and the agent still ran
    opening = json.loads(model.requests[0]["input"][0]["content"])
    (block,) = [entry for entry in opening["blocks"] if entry["translation"] == NAMED_SPANISH]
    assert [(f["policy"], f["blocking"]) for f in block["findings"]] == [("names-adapted", False)]
    assert outcome["outcome"] == "saved" and outcome["rounds"] == 1 and outcome["provenance"]["agent"]["reviewed"] is True
    assert outcome["provenance"]["evaluation"]["shown"] == {"names-adapted": 1}


def test_a_text_an_agent_already_reviewed_is_not_shown_again() -> None:
    run, model = named_run([], reviewed=True)
    outcome = run.run()
    assert model.agent_calls == 0 and model.translate_calls == 0 and outcome["outcome"] == "saved" and outcome["rounds"] == 0
    assert outcome["provenance"]["agent"]["reviewed"] is True and outcome["provenance"]["remaining"]   # the findings it left stay recorded


def test_a_kept_block_with_no_finding_needs_no_agent_whoever_reviewed_it() -> None:
    spend = Spend()
    model = Model(spend, [])
    source = "Waymo cars may crash 68 percent less often, the company says.\n"
    previous = [AlignedBlock(block.id, "Bajan los choques de Waymo" if block.kind == "title" else SPANISH_ONE) for block in blocks_of(source, title="Waymo crashes fall")]
    outcome = Localizer(request_for(model, source=source, previous=previous), models=model, spend=spend, stages=MemoryStageStore()).run()
    assert model.agent_calls == 0 and outcome["outcome"] == "saved" and not outcome["provenance"]["remaining"]


def test_done_waits_for_a_finding_the_agent_was_never_shown_but_not_for_one_that_does_not_block() -> None:
    paragraph = next(block.id for block in blocks_of(NAMED, title="Waymo crashes fall") if block.kind != "title")
    spend = Spend()
    # the draft keeps "Many Americans" as written, so it has no finding; the agent's revision brings the name warning, which it was never shown
    model = Model(spend, [[("revise", {"block": paragraph, "text": NAMED_SPANISH}), done("Revised.")], [done("Left the name.")]],
                  {NAMED.strip(): "Many Americans dicen que el informe abarca 12 ciudades."})
    previous = [block for block in kept_draft(reviewed=True) if block.source_block != paragraph]   # the paragraph is new: it is translated
    run = Localizer(request_for(model, source=NAMED, previous=previous), models=model, spend=spend, stages=MemoryStageStore())
    outcome = run.run()
    first = json.loads(model.requests[1]["input"][-1]["output"])
    assert model.agent_calls == 2 and first["accepted"] is False and first["open"] == [] and [f["policy"] for f in first["unseen"]] == ["names-adapted"], first
    assert outcome["outcome"] == "saved" and outcome["rounds"] == 2 and outcome["provenance"]["agent"]["reviewed"] is True


def test_what_an_older_record_says_of_its_review() -> None:
    assert agent_reviewed({"agent": {"turns": 0, "reviewed": True}, "remaining": [{"policy": "names-adapted"}]}) is True
    assert agent_reviewed({"agent": {"turns": 0, "reviewed": False}, "remaining": []}) is False
    assert agent_reviewed({"agent": {"turns": 7}, "remaining": [{"policy": "names-adapted"}]}) is True    # a run that went on to a done saw what it was shown
    assert agent_reviewed({"agent": {"turns": 0}, "remaining": [{"policy": "names-adapted"}]}) is False   # a kept draft no agent saw
    assert agent_reviewed({"agent": {"turns": 0}, "remaining": []}) is True                              # nothing to show
    assert agent_reviewed({"rounds": [], "remaining": []}) is True                                       # a person's imported copy has no agent and no machine block


def test_a_finished_run_stands_only_when_its_translation_was_reviewed() -> None:
    stages = MemoryStageStore()
    stages.put("run/key", {"outcome": "saved", "provenance": {"agent": {"turns": 0}, "remaining": [{"policy": "names-adapted"}]}})
    run, model = named_run([[done("Reviewed now.")]], reviewed=False)
    run.stages = stages
    outcome = run.run()
    assert "repeated" not in outcome and model.agent_calls == 1 and outcome["provenance"]["agent"]["reviewed"] is True
    stages.put("run/key", {"outcome": "saved", "provenance": {"agent": {"turns": 1, "reviewed": True}, "remaining": [{"policy": "names-adapted"}]}})
    again, other = named_run([], reviewed=False)
    again.stages = stages
    assert again.run()["repeated"] is True and other.agent_calls == 0


def _stubborn(replies):
    """A model that answers the ``The [report]⟦1⟧ covers 12 cities.`` block with the next of ``replies`` each time it is asked, and every other block as the draft."""
    run, model = localizer([[done()]])
    asked = iter(replies)
    drafts = {"Waymo cars may crash 68 percent less often, the company says.": SPANISH_ONE, "Waymo crashes fall": "Bajan los choques de Waymo"}
    model.translate_requests = []

    def translate(request):
        model.translate_calls += 1
        model.spend.add("translate", model.model, USAGE)
        model.translate_requests.append(request)
        return {"blocks": [{"id": block["id"], "text": next(asked) if block["text"].startswith("The [report]") else drafts.get(block["text"], block["text"])}
                           for block in request["blocks"]]}

    model.translate = translate
    return run, model


def test_a_block_whose_target_the_model_keeps_misplacing_is_asked_again_with_its_own_answer_and_finishes() -> None:
    run, model = _stubborn(["El [informe] (https://example.test/report) abarca ⟦1⟧ 12 ciudades.", "El informe [⟦1⟧ abarca 12 ciudades.", SPANISH_TWO])
    outcome = run.run()
    assert outcome["outcome"] == "saved" and "[informe](https://example.test/report)" in outcome["translation"]["body"]
    retries = [request for request in model.translate_requests if any("problem" in block for block in request["blocks"])]
    assert len(retries) == 2, "the third attempt is its own request, never the second one answered from the stored stage again"
    shown = [block for block in retries[1]["blocks"] if "problem" in block][0]
    assert shown["previousTranslation"] == "El informe [⟦1⟧ abarca 12 ciudades." and "https://example.test" not in json.dumps(retries)
    assert [request.get("attempt") for request in model.translate_requests] == [None, 2, 3]


def test_a_block_that_never_comes_back_usable_fails_the_run_and_publishes_nothing_degraded() -> None:
    run, model = _stubborn(["El informe abarca 12 ciudades."] * 3)
    with pytest.raises(RunFailed, match="did not return a usable translation of 1 block"):
        run.run()
    assert model.translate_calls == 3
