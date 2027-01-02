"""One translation run: one Story, one language (``papyrus.story.localize``, PPY-843a7c; PPY-ca4f1e; design: papyrus-multilingual-humanus-design.md, section 3).

The run is an agent loop. The translator model is the agent; the deterministic checks and the bilingual judge are its tools and its feedback. No
translation is ever held or failed: a run ends with the translation the agent declared done, or it waits at its budget and resumes.

Stages, each stored under a key made of its inputs so a re-run of an interrupted run pays only for what is missing:

1. **collect** (``record.collect``): the source version, the previous localization and its alignment, which blocks changed, the glossary
   entries, the language's pack and register notes, the run key. Stops when the run key already finished and its translation was reviewed (no model call, no save).
2. **budget** (``budget.predict``): the predicted cost from this language's measured runs; waits when it is above the caller's ceiling.
3. **draft**: the agent translates only the blocks whose source changed (all of them the first time), with their neighbours as context, the
   glossary entries that occur in them and the register notes; links, citations, code and fixed attributes never reach the model (``blocks.protect``).
4. **first checks**: ``checks.BlockChecker`` on every translated block (the parity rules, the bilingual judge, the language's copy-edit policies);
   certain repairs (typography replacements, a fixed attribute put back, emphasis that would not render) are applied by code.
5. **the loop** (ReAct): the agent is shown its draft next to the English and the findings, and works with five tools until it calls ``done``:
   ``check(blocks)`` (the checks on named blocks), ``check_document()`` (structure, links, citations, code and directives on the whole text),
   ``revise(block, text)`` (a new text for a machine-owned block; certain repairs by code still apply), ``dismiss(finding, reason)`` (the agent
   judges a finding wrong for this text and says why; recorded) and ``done(summary)``. On ``done`` the code re-runs every check; any finding
   that blocks (an error-severity faithfulness finding, or a finding of a rule measured precise) and was neither fixed nor dismissed goes back to
   the agent as its next observation. A finding about what the translation must keep as the English has it (a link target, an image or figure
   directive, a protected attribute, the block structure: ``INVARIANT_POLICIES``) cannot be dismissed. The loop also runs when nothing was translated, if any
   finding (blocking or not) was never shown to an agent for its current text (a draft kept from a version saved without one), and a ``done`` that comes before the agent
   has seen every finding is answered with the ones it has not seen (it may leave them; it must have seen them). There is no number of rounds: the loop ends
   when the agent's ``done`` is accepted, when the run's budget is reached and it waits, or when the runner's time window is nearly used: the run then stops
   itself with every turn stored and asks for its own next wake (``deadline``, ``_window_closing``).
6. **record**: the translation is assembled and checked whole against the source, and the provenance is built: every turn (the findings shown, the
   revisions, the dismissals with their reasons, the agent's summary) and what a person's replaced wording said. Saving and the report back to the
   English Story are the caller's (``record``): this module writes nothing.

Spend is a budget, never a verdict. The caller's ceiling (``ceiling_usd``) pauses the run (``outcome: waiting``, nothing saved) and every turn is
stored, so the run resumes exactly where it stopped. Cost above the prediction band is recorded for learning the prediction and never stops a run.

A block a person corrected (owner ``human``, pinned) is never sent to a model and never changed while its English is unchanged. When its English
changes the agent translates the new English and the person's replaced wording is recorded in the provenance (PPY-ca4f1e). A block corrected by an
agent is the machine's. Every failure of the machinery raises: no other model is tried and no stage is skipped.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

from .blocks import FIELD_PREFIX, Block, PlaceholderError, Protected, blocks_of, join_body, keep_soft_breaks, protect, protect_like
from .budget import Prediction
from .checks import BlockChecker, Finding, apply_fixes, closing_emphasis
from .models import PROMPT_VERSION, LocalizeModels, Spend

PROCEDURE_KEY = "papyrus.story.localize"
MAXIMUM_ATTEMPTS = 3   # a draft reply without a usable structured answer is asked again, as editor_review.tac does; then the run fails (the runner retries it)
#: Policies whose findings are about what the translation must keep exactly as the English has it: link targets and web addresses, citations, code, image and
#: figure directives (and their protected attributes), and the structure of the blocks. The agent may fix them, never dismiss them (PPY-ca4f1e).
INVARIANT_POLICIES = frozenset({"structure", "links", "citations", "code", "directives"})
SPACED_LANGUAGES_BASES = ("es", "en")


class StageStore(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...

    def put(self, key: str, value: dict[str, Any]) -> None: ...


class MemoryStageStore:
    def __init__(self) -> None:
        self.values: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        value = self.values.get(key)
        return json.loads(json.dumps(value)) if value is not None else None

    def put(self, key: str, value: dict[str, Any]) -> None:
        self.values[key] = json.loads(json.dumps(value))


@dataclass(frozen=True)
class SourceVersion:
    lineage_id: str
    version_id: str
    version_number: int
    content_hash: str
    language: str
    title: str
    deck: str
    body: str
    section: str | None = None
    fields: tuple[tuple[str, str], ...] = ()   # (front matter key, text) of the reader-facing fields (blocks.FRONT_MATTER_FIELDS) the Story has
    images_with_text: tuple[dict[str, Any], ...] = ()   # pictures whose stored record says they hold words (image_variants.images_with_text): advice, never a block


@dataclass(frozen=True)
class AlignedBlock:
    """One block of the previous localization: the source block it came from, its text, and who owns it."""

    source_block: str | None
    text: str
    owner: str = "machine"      # machine | human
    pinned: bool = False
    #: Findings the agent dismissed for this very text, each ``{"policy", "key", "reason"}``; they stand while the block's text does (``Localizer._dismissed``).
    dismissed: tuple[dict[str, Any], ...] = ()
    #: An agent was shown every finding of this text and ended its run (``agent_reviewed``); False when that is not known. It stands while the block's text does.
    reviewed: bool = False


@dataclass
class LocalizeRequest:
    source: SourceVersion
    language: str
    localization_lineage: str
    run_key: str
    glossary: Any
    checker: BlockChecker
    #: How the localization's slug is drafted at its first save (``language_serving.localized_slug``): the site's ``languages.slugs`` for this language.
    slug_policy: str
    register_notes: list[str] = field(default_factory=list)
    previous: list[AlignedBlock] | None = None
    previous_source_hash: str | None = None
    prediction: Prediction | None = None
    ceiling_usd: float | None = None
    procedure_version: str = ""
    source_checker: Callable[[str], list[Finding]] | None = None   # the English copy-edit check, for the report back
    #: The language variants of pictures the previous translation already has (image_variants); they are applied again to the new translation.
    image_variants: list[Any] = field(default_factory=list)


class RunFailed(RuntimeError):
    """The run cannot finish: the reason is the message. Stored stages are kept, so the next start continues from them."""


def stage_key(stage: str, *parts: Any) -> str:
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:32]
    return f"{stage}/{digest}"


@dataclass
class _Slot:
    """One block of the translation being made."""

    source: Block
    protected: Protected | None
    text: str
    owner: str = "machine"
    pinned: bool = False
    translate: bool = False
    #: A person's pinned wording stood here and its English changed: the agent translates the new English and ``replaced`` keeps what the person had written.
    conflict: bool = False
    replaced: str | None = None
    findings: list[Finding] = field(default_factory=list)
    checked: bool = False
    dismissed: list[dict[str, Any]] = field(default_factory=list)
    #: An agent has already been shown every finding of this very text (a block kept from a version whose agent finished). A translated block never is.
    reviewed: bool = False


def _slot_at(body_slots: list[_Slot], body: str, finding: Finding) -> _Slot | None:
    """The body block whose text holds a document-level finding: by its span in the assembled body, else by the quoted excerpt."""
    if finding.span and finding.span[0] is not None:
        from humanus.check import Utf16Offsets

        position, offsets = 0, Utf16Offsets(body)
        at = offsets.to_index(finding.span[0])
        for slot in body_slots:
            text = slot.text.strip("\n")
            if position <= at < position + max(len(text), 1):
                return slot
            position += len(text) + 2   # join_body's blank line
        return None
    return next((slot for slot in body_slots if finding.excerpt and finding.excerpt in slot.text), None)


def _spaced(language: str) -> bool:
    return language.split("-")[0] in SPACED_LANGUAGES_BASES


@dataclass
class Plan:
    """The blocks of the translation to make, and the pinned wording of a person whose English was removed (no block of the new text takes its place)."""

    slots: list[_Slot]
    dropped: list[AlignedBlock] = field(default_factory=list)


def plan_slots(source_blocks: list[Block], previous: list[AlignedBlock] | None) -> Plan:
    """Which blocks keep their translation, which are translated, and what a person's pinned wording becomes when its English changed.

    The alignment spike's rule (PPY-1e2f29): an unchanged source block keeps its target, whoever owns it (a block's dismissed findings stand with it); a
    changed or new one is translated by the agent. A pinned block of a person whose source block changed or was deleted is replaced (PPY-ca4f1e): the new
    English is translated, the slot is marked ``conflict`` and keeps the person's wording in ``replaced``, so the agent is shown it and the provenance records
    it; a person's wording with no new block to take its place is returned in ``dropped``."""
    if not previous:
        return Plan([_Slot(block, protect(block.text) if block.translated else None, block.text, translate=block.translated) for block in source_blocks])
    old_ids = [entry.source_block for entry in previous]
    new_ids = [block.id for block in source_blocks]
    slots: list[_Slot] = []
    dropped: list[AlignedBlock] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=old_ids, b=new_ids, autojunk=False).get_opcodes():
        if tag == "equal":
            for old, block in zip(previous[i1:i2], source_blocks[j1:j2]):
                slots.append(_Slot(block, protect(block.text) if block.translated else None, old.text, owner=old.owner, pinned=old.pinned,
                                   dismissed=[dict(entry) for entry in old.dismissed], reviewed=old.reviewed))
            continue
        people = [entry for entry in previous[i1:i2] if entry.owner == "human" and entry.pinned]
        new_blocks = source_blocks[j1:j2]
        dropped += people[len(new_blocks):]
        for index, block in enumerate(new_blocks):
            replaced = people[index].text if index < len(people) else None
            slots.append(_Slot(block, protect(block.text) if block.translated else None, block.text, translate=block.translated,
                               conflict=replaced is not None, replaced=replaced))
    return Plan(slots, dropped)


def blocking(finding: Finding) -> bool:
    """Whether a finding must be fixed or dismissed before the agent's ``done`` is accepted: an error-severity faithfulness violation, or a finding of a
    rule measured right nine times in ten (``drives_rewrite``). Everything else is advice the agent may act on."""
    return finding.drives_rewrite or (finding.category == "faithfulness" and finding.severity == "error" and finding.status == "violation")


def agent_reviewed(provenance: Mapping[str, Any]) -> bool:
    """Whether the agent of the run that made this provenance was shown every finding of its text. A run records it (``agent.reviewed``); an older record does
    not, and its agent had reviewed the text when it ran at all (it ended with the ``done`` it needed to be saved), or when there was nothing to show it."""
    agent = provenance.get("agent") or {}
    if "reviewed" in agent:
        return bool(agent["reviewed"])
    return bool(agent.get("turns")) or not provenance.get("remaining")


def finding_id(block_id: str, finding: Finding) -> str:
    """The name the agent uses for a finding: its block and a short digest of its rule and what it is about (the same finding keeps its id across rechecks)."""
    return f"{block_id}:{hashlib.sha256(f'{finding.policy}|{finding.key()[1]}'.encode('utf-8')).hexdigest()[:6]}"


def _document_finding_id(finding: Finding) -> str:
    return "document:" + hashlib.sha256(f"{finding.policy}|{finding.message}|{finding.excerpt}".encode("utf-8")).hexdigest()[:8]


def _now() -> float:
    return time.time()


class _Pause(Exception):
    """The run stops safely, with every turn stored, and resumes where it stopped. ``requeue`` is True when the time window is what ended it: the run then
    asks for its own next wake. A reached budget waits until budget is available."""

    def __init__(self, reason: str, requeue: bool = False):
        super().__init__(reason)
        self.requeue = requeue


class Localizer:
    """Runs the stages for one request. ``models`` makes every model call; ``stages`` keeps what each stage produced."""

    def __init__(self, request: LocalizeRequest, *, models: LocalizeModels, spend: Spend, stages: StageStore, deadline: float | None = None,
                 clock: Callable[[], float] | None = None):
        self.request, self.models, self.spend, self.stages = request, models, spend, stages
        #: The moment the runner stops this process (``agent_gate.run_context.DEADLINE_KEY``), as the runner configured it; None when nothing limits it.
        self.deadline, self.clock = deadline, clock or _now
        self.began = self.clock()
        self.worked = False          # a model call was made in this process (a call answered from a stored stage is not work)
        self.longest = 0.0           # the longest step seen in this process: the setup, then each turn of the loop with its checks
        self.languages = {"source": request.source.language, "target": request.language,
                          "source_name": _language_name(request.source.language), "target_name": _language_name(request.language)}
        self.turns: list[dict[str, Any]] = []        # every turn of the agent: its calls, the findings it was shown, its summary at the end
        self.revisions: list[dict[str, Any]] = []    # each revise: the block before and after, in the placeholders the agent sees
        self.dismissals: list[dict[str, Any]] = []   # each dismissed finding with the agent's reason
        self.shown: dict[str, tuple[str, str]] = {}  # every finding the agent was shown: id -> (rule, block)
        self.known: set[str] = set()                 # the findings of blocks kept from a version whose agent had been shown them: nobody needs to show them again
        self.summary = ""
        self.dropped: list[AlignedBlock] = []

    # --- the run -------------------------------------------------------------------------------------------------------------------------------

    def run(self) -> dict[str, Any]:
        request = self.request
        finished = self.stages.get(f"run/{request.run_key}")
        if finished is not None and agent_reviewed(finished.get("provenance") or {}):
            return {**finished, "repeated": True}   # a run whose saved translation no agent reviewed is not finished: it runs again (the run key may not change between releases)
        source_blocks = blocks_of(request.source.body, title=request.source.title, deck=request.source.deck, fields=request.source.fields)
        plan = plan_slots(source_blocks, request.previous)
        slots, self.dropped = plan.slots, plan.dropped
        to_translate = [slot for slot in slots if slot.translate]
        characters = sum(len(slot.source.text) for slot in to_translate)
        prediction = request.prediction
        if request.ceiling_usd is not None and prediction is not None and prediction.predicted_usd is not None and prediction.predicted_usd > request.ceiling_usd:
            return self._outcome(slots, "waiting", f"predicted cost ${prediction.predicted_usd:.4f} is above the budget ${request.ceiling_usd:.4f}; the run waits for budget",
                                 characters)
        self._translate(slots, to_translate)
        for slot in slots:
            if slot.source.translated and not slot.checked:
                self._check(slot)   # every translated block is checked against its source; unchanged ones from their stored results
        try:
            self._agent(slots)
        except _Pause as pause:
            return self._outcome(slots, "waiting", str(pause), characters, requeue=pause.requeue)
        return self._outcome(slots, None, None, characters)

    # --- stage 3: the draft --------------------------------------------------------------------------------------------------------------------

    def _translate(self, slots: list[_Slot], to_translate: list[_Slot]) -> None:
        if not to_translate:
            return
        index = {id(slot): position for position, slot in enumerate(slots)}
        pending = {slot.source.id: slot for slot in to_translate}
        problems: dict[str, str] = {}
        refused: dict[str, str] = {}
        for attempt in range(1, MAXIMUM_ATTEMPTS + 1):
            blocks = []
            for block_id, slot in pending.items():
                entry = {"id": block_id, "kind": slot.source.kind, "text": slot.protected.text}
                if block_id in problems:
                    entry["problem"] = f"Your previous translation of this block was refused: {problems[block_id]}."
                    if block_id in refused:   # what the model wrote, with every held part masked as its placeholder, so it can see its own slip and correct it
                        entry["previousTranslation"] = refused[block_id]
                blocks.append(entry)
            context = []
            for slot in pending.values():
                position = index[id(slot)]
                for neighbour in slots[max(0, position - 1):position] + slots[position + 1:position + 2]:
                    if neighbour.source.id not in pending and neighbour.source.translated:
                        context.append({"source": neighbour.source.text, "translation": neighbour.text})
            entries = self.request.glossary.entries_in([slot.source.text for slot in pending.values()], self.request.source.language)
            payload = {"languages": self.languages, "registerNotes": self.request.register_notes, "blocks": blocks, "context": context,
                       "glossary": self.request.glossary.prompt_lines(entries)}
            if attempt > 1:   # a retry is its own question: asked with the same refusal as the one before, it would be answered from the stored stage, the same wrong text again
                payload["attempt"] = attempt
            key = stage_key("translate", self.models.model, PROMPT_VERSION, payload)
            answer = self.stages.get(key)
            if answer is None:
                answer = self.models.translate(payload)
                self.worked = True
                self.stages.put(key, answer)
            replies = {reply.get("id"): reply.get("text") for reply in answer.get("blocks") or [] if isinstance(reply, dict)}
            problems = {}
            for block_id, slot in list(pending.items()):
                text = replies.get(block_id)
                if not isinstance(text, str) or not text.strip():
                    problems[block_id] = "it was missing from your answer"
                    continue
                try:
                    slot.text = self._normalize(slot.protected.restore(text), slot.source.text)
                except PlaceholderError as error:
                    problems[block_id] = str(error)
                    refused[block_id] = slot.protected.mask(text)
                    continue
                del pending[block_id]
            if not pending:
                return
        raise RunFailed(f"the translator did not return a usable translation of {len(pending)} block(s) after {MAXIMUM_ATTEMPTS} attempts: "
                        + "; ".join(f"{block_id}: {problem}" for block_id, problem in list(problems.items())[:3]))

    def _normalize(self, text: str, source: str) -> str:
        """Code's own repairs of a machine-owned block's text: emphasis that would not render, and a soft line break of the source that the translator
        made a blank line (``blocks.keep_soft_breaks``: only where the line structure of the two blocks provably lines up)."""
        return keep_soft_breaks(source, closing_emphasis(text, _spaced(self.request.language)))

    # --- the checks (the agent's tools run these) ------------------------------------------------------------------------------------------------

    def _findings(self, source: str, target: str) -> list[Finding]:
        checker = self.request.checker
        key = stage_key("check", self.models.model, checker.versions, source, target)
        stored = self.stages.get(key)
        if stored is None:
            faithful, _ = checker.faithfulness(source, target)
            self.worked = True
            copy_edit, _ = checker.copy_edit(target)
            stored = {"findings": [_finding_payload(f) for f in faithful + copy_edit]}
            self.stages.put(key, stored)
        return [_finding_from(payload) for payload in stored["findings"]]

    def _check(self, slot: _Slot) -> int:
        """Checks one block, and applies the repairs that are certain (a typography replacement, a fixed attribute put back, an approved glossary form)
        until none is left to apply: each repaired text is checked against the English again. Returns the number of repairs applied. A person's
        wording is checked for advice only."""
        if slot.owner == "human":
            slot.findings = [Finding(**{**f.__dict__, "drives_rewrite": False, "replacement": None}) for f in self._findings(slot.source.text, slot.text)]
            slot.checked = True
            return 0
        applied, seen = 0, {slot.text}
        while True:
            findings = self._findings(slot.source.text, slot.text)
            fixed, count = apply_fixes(slot.text, findings)
            repaired = self._normalize(fixed, slot.source.text) if count else slot.text
            if repaired in seen:
                break
            seen.add(repaired)
            slot.text, applied = repaired, applied + count
        slot.findings, slot.checked = findings, True
        return applied

    def _dismissal(self, slot: _Slot, finding: Finding) -> dict[str, Any] | None:
        key = finding.key()[1]
        return next((entry for entry in slot.dismissed if entry["policy"] == finding.policy and entry["key"] == key), None)

    def _open(self, slots: list[_Slot]) -> list[tuple[_Slot, Finding]]:
        """The blocking findings of the machine-owned blocks that the agent neither fixed nor dismissed."""
        return [(slot, f) for slot in slots for f in slot.findings if blocking(f) and self._dismissal(slot, f) is None]

    def _document(self, slots: list[_Slot]) -> list[tuple[Finding, _Slot | None]]:
        """The whole-text parity findings of the assembled body against the English body, each with the block it is about (None when it cannot be placed)."""
        body_slots = _body_slots(slots)
        body = join_body([slot.text for slot in body_slots])
        document, _ = self.request.checker.faithfulness_document(self.request.source.body, body)
        return [(f, _slot_at(body_slots, body, f)) for f in document]

    def _open_document(self, slots: list[_Slot], document: list[tuple[Finding, _Slot | None]] | None = None) -> list[tuple[Finding, _Slot | None]]:
        """The whole-text findings that block ``done``: errors the agent can act on, in a block it owns (or that cannot be placed in any block)."""
        return [(f, slot) for f, slot in (self._document(slots) if document is None else document) if f.severity == "error" and f.status == "violation"
                and (slot is None or (slot.owner == "machine" and slot.source.translated))]

    # --- the agent loop ------------------------------------------------------------------------------------------------------------------------

    def _agent(self, slots: list[_Slot]) -> None:
        machine = [slot for slot in slots if slot.owner == "machine" and slot.source.translated]
        # A finding no agent has been shown for this text is work, whether it blocks or not: a block kept from an earlier version is reviewed only when that
        # version's agent was shown its findings. Findings that do not block stay advice (done does not wait for them), but the agent always sees them.
        work = [slot for slot in machine if slot.translate or (not slot.reviewed and self._shown_findings(slot, show=False))
                or any(blocking(f) and self._dismissal(slot, f) is None for f in slot.findings)]
        document = self._document(slots)
        unreviewed = any(not slot.reviewed for slot in machine)
        if not work and not self._open_document(slots, document) and not (unreviewed and any(f.severity != "info" for f, _ in document)):
            return   # nothing was translated, no finding blocks and every finding was shown to an agent already (or there is none): nothing for the agent to improve
        self.known = {entry["id"] for slot in machine if slot not in work for entry in self._shown_findings(slot, show=False)}
        transcript: list[dict[str, Any]] = [{"role": "user", "content": json.dumps(self._opening(slots, machine, work), ensure_ascii=False)}]
        self.longest = max(self.longest, self.clock() - self.began)   # the draft and the first checks are a step too
        while True:
            reason = self._budget_reached()
            if reason:
                raise _Pause(reason)
            closing = self._window_closing()
            if closing:
                raise _Pause(closing, requeue=True)
            step_began = self.clock()
            request = {"languages": self.languages, "registerNotes": self.request.register_notes, "input": list(transcript)}
            key = stage_key("agent", self.models.model, PROMPT_VERSION, request)
            reply = self.stages.get(key)
            if reply is None:
                reply = self.models.agent_turn(request)
                self.worked = True
                if reply.get("calls"):
                    self.stages.put(key, reply)
            calls = reply.get("calls") or []
            if not calls:
                raise RunFailed("the translator answered a turn without calling a tool; the run continues from its stored turns when it is started again")
            turn: dict[str, Any] = {"turn": len(self.turns) + 1, "calls": []}
            self.turns.append(turn)
            finished = False
            for call in calls:
                output, record, finished = self._call(slots, machine, call, turn["turn"])
                turn["calls"].append(record)
                transcript += [{"type": "function_call", "call_id": call.get("callId"), "name": call.get("name"),
                                "arguments": json.dumps(call["arguments"], ensure_ascii=False) if call.get("arguments") is not None else (call.get("raw") or "{}")},
                               {"type": "function_call_output", "call_id": call.get("callId"), "output": json.dumps(output, ensure_ascii=False)}]
                if finished:
                    break
            self.longest = max(self.longest, self.clock() - step_began)
            if finished:
                return

    def _budget_reached(self) -> str | None:
        """Why the run must wait, or None. Only the caller's budget pauses a run; the prediction band never does (PPY-ca4f1e)."""
        spent, ceiling = self.spend.cost_usd, self.request.ceiling_usd
        if ceiling is not None and spent >= ceiling:
            return f"the run's cost ${spent:.4f} reached its budget ${ceiling:.4f}; the run waits for budget and resumes where it stopped"
        return None

    def _window_closing(self) -> str | None:
        """Why the run must stop now, safely, before the runner stops it, or None. The runner's own deadline is the one it configured and passed in; the room one more
        step needs is the longest step this process has seen (the setup, or a turn with its checks), so no number is fixed here. A process that has made no model
        call yet goes on, so a wake always makes progress and the next one is never asked to start where this one would stop."""
        if self.deadline is None or not self.worked:
            return None
        remaining = self.deadline - self.clock()
        if remaining > self.longest:
            return None
        return (f"the run reached its time window with {max(remaining, 0):.0f} s left and its longest step took {self.longest:.0f} s; "
                f"every turn is stored and the run continues in a new wake")

    def _opening(self, slots: list[_Slot], machine: list[_Slot], work: list[_Slot]) -> dict[str, Any]:
        entries = self.request.glossary.entries_in([slot.source.text for slot in work], self.request.source.language)
        blocks = []
        for slot in work:
            blocks.append({"id": slot.source.id, "kind": slot.source.kind, "english": slot.protected.text, "translation": self._shown_text(slot),
                           "findings": self._shown_findings(slot), **({"personsReplacedWording": self._mask_all(slots, slot.replaced)} if slot.replaced else {})})
        document = [self._shown_document(f, slot) for f, slot in self._document(slots) if f.severity != "info"]
        opening: dict[str, Any] = {
            "task": "Improve this translation until you judge it finished, then call done.", "blocks": blocks,
            "unchangedBlocksWithNoFindings": sum(1 for slot in machine if slot not in work), "glossary": self.request.glossary.prompt_lines(entries),
            "documentFindings": document}
        if any(slot.replaced for slot in work) or self.dropped:
            opening["conflicts"] = ("A person had corrected some blocks whose English has since changed. Their wording is replaced by your translation of the "
                                    "new English (see personsReplacedWording); it is recorded.")
        return opening

    def _mask_all(self, slots: list[_Slot], text: str) -> str:
        for slot in slots:
            if slot.protected is not None:
                text = slot.protected.mask(text)
        return text

    def _shown_text(self, slot: _Slot) -> str:
        return protect_like(slot.protected, slot.text).text

    def _shown_findings(self, slot: _Slot, *, show: bool = True) -> list[dict[str, Any]]:
        """The findings of a block as the agent reads them. ``show`` records that the agent is being given them; a caller that only needs to know what there is to
        show passes False."""
        out = []
        for f in slot.findings:
            if f.severity == "info" and not blocking(f) and f.replacement is None:
                continue   # information the checks give and nobody needs to act on
            identity = finding_id(slot.source.id, f)
            if show:
                self.shown.setdefault(identity, (f.policy, slot.source.id))
            mask = slot.protected.mask
            entry: dict[str, Any] = {"id": identity, "block": slot.source.id, "policy": f.policy, "severity": f.severity, "message": mask(f.message),
                                     "mustFix": f.policy in INVARIANT_POLICIES, "blocking": blocking(f)}
            if f.excerpt:
                entry["translation"] = mask(f.excerpt)
            if f.source_excerpt:
                entry["english"] = mask(f.source_excerpt)
            if f.replacement is not None:
                entry["suggestedReplacement"] = mask(f.replacement)
            dismissal = self._dismissal(slot, f)
            if dismissal is not None:
                entry["dismissed"] = dismissal["reason"]
            out.append(entry)
        return out

    def _shown_document(self, finding: Finding, slot: _Slot | None, *, show: bool = True) -> dict[str, Any]:
        mask = (lambda text: slot.protected.mask(text)) if slot is not None and slot.protected is not None else (lambda text: text)
        identity = _document_finding_id(finding)
        if show:
            self.shown.setdefault(identity, (finding.policy, slot.source.id if slot is not None else "document"))
        entry = {"id": identity, "policy": finding.policy, "severity": finding.severity, "message": mask(finding.message), "mustFix": True,
                 "blocking": finding.severity == "error" and finding.status == "violation"}
        if slot is not None:
            entry["block"] = slot.source.id
        if finding.excerpt:
            entry["translation"] = mask(finding.excerpt)
        if finding.source_excerpt:
            entry["english"] = mask(finding.source_excerpt)
        return entry

    def _call(self, slots: list[_Slot], machine: list[_Slot], call: dict[str, Any], turn: int) -> tuple[dict[str, Any], dict[str, Any], bool]:
        """One tool call of the agent: the observation it is given, the record kept in the provenance, and whether the agent is finished."""
        name, arguments = call.get("name"), call.get("arguments")
        record: dict[str, Any] = {"tool": name}
        if not isinstance(arguments, dict):
            output = {"error": "the arguments of the call were not valid JSON; call the tool again with a JSON object"}
        elif name == "check":
            output = self._tool_check(slots, machine, arguments)
        elif name == "check_document":
            output = self._tool_check_document(slots)
        elif name == "revise":
            output = self._tool_revise(slots, machine, arguments, turn)
        elif name == "dismiss":
            output = self._tool_dismiss(slots, machine, arguments, turn)
        elif name == "done":
            output, finished = self._tool_done(slots, machine, arguments)
            record.update({"summary": str(arguments.get("summary") or "")[:2000], "accepted": finished,
                           **({} if finished else {"open": [{"id": entry["id"], "policy": entry["policy"]} for entry in output["open"]],
                                                                    "unseen": [{"id": entry["id"], "policy": entry["policy"]} for entry in output["unseen"]]})})
            return output, record, finished
        else:
            output = {"error": f"there is no tool {name!r}; the tools are check, check_document, revise, dismiss and done"}
        if isinstance(arguments, dict):
            record.update({key: value for key, value in arguments.items() if key in ("blocks", "block", "finding", "reason")})
        record["result"] = _compact(name, output)
        return output, record, False

    def _editable(self, machine: list[_Slot], block: Any) -> _Slot | str:
        slot = next((candidate for candidate in machine if candidate.source.id == block), None)
        if slot is None:
            return f"there is no block {block!r} that you may change; blocks are named by the ids of the opening message (a block a person corrected is theirs)"
        return slot

    def _tool_check(self, slots: list[_Slot], machine: list[_Slot], arguments: dict[str, Any]) -> dict[str, Any]:
        names = arguments.get("blocks")
        if not isinstance(names, list):
            return {"error": "blocks is a list of block ids; an empty list checks every block"}
        chosen: list[_Slot] = []
        for name in names or [slot.source.id for slot in machine]:
            slot = self._editable(machine, name)
            if isinstance(slot, str):
                return {"error": slot}
            chosen.append(slot)
        report = []
        for slot in chosen:
            repaired = self._check(slot)
            entry: dict[str, Any] = {"id": slot.source.id, "findings": self._shown_findings(slot)}
            if repaired:
                entry.update({"repairedByCode": repaired, "translation": self._shown_text(slot)})
            report.append(entry)
        return {"blocks": report}

    def _tool_check_document(self, slots: list[_Slot]) -> dict[str, Any]:
        for slot in slots:
            if slot.source.translated and not slot.checked:
                self._check(slot)
        return {"findings": [self._shown_document(f, slot) for f, slot in self._document(slots)]}

    def _tool_revise(self, slots: list[_Slot], machine: list[_Slot], arguments: dict[str, Any], turn: int) -> dict[str, Any]:
        slot = self._editable(machine, arguments.get("block"))
        if isinstance(slot, str):
            return {"error": slot}
        text = arguments.get("text")
        if not isinstance(text, str) or not text.strip():
            return {"error": "text is the whole new text of the block"}
        try:
            restored = slot.protected.restore(text)
        except PlaceholderError as error:
            return {"error": f"the block was not changed: {error}"}
        before = self._shown_text(slot)
        slot.text = self._normalize(restored, slot.source.text)
        slot.findings, slot.checked, slot.dismissed = [], False, []   # a dismissal was for the earlier text; a finding of it is stale
        self.revisions.append({"turn": turn, "block": slot.source.id, "before": before, "after": self._shown_text(slot)})
        return {"revised": slot.source.id, "translation": self._shown_text(slot), "note": "call check to see the findings for the new text"}

    def _tool_dismiss(self, slots: list[_Slot], machine: list[_Slot], arguments: dict[str, Any], turn: int) -> dict[str, Any]:
        identity, reason = arguments.get("finding"), arguments.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            return {"refused": "a dismissal needs the reason the finding is wrong for this text"}
        if isinstance(identity, str) and identity.startswith("document:"):
            return {"refused": "a finding about the whole text (structure, links, citations, code, directives) cannot be dismissed: fix the block it names with revise"}
        for slot in machine:
            for f in slot.findings:
                if finding_id(slot.source.id, f) != identity:
                    continue
                if f.policy in INVARIANT_POLICIES:
                    return {"refused": f"a {f.policy} finding is about what the translation must keep as the English has it (a link target, an image or figure directive, "
                                       "a protected attribute, the blocks' structure); it cannot be dismissed. Fix the block with revise."}
                entry = {"policy": f.policy, "key": f.key()[1], "reason": reason.strip()[:1000]}
                slot.dismissed = [existing for existing in slot.dismissed if not (existing["policy"] == entry["policy"] and existing["key"] == entry["key"])] + [entry]
                self.dismissals.append({"turn": turn, "block": slot.source.id, "finding": identity, "policy": f.policy, "message": slot.protected.mask(f.message),
                                        "translation": slot.protected.mask(f.excerpt), "english": slot.protected.mask(f.source_excerpt), "reason": entry["reason"]})
                return {"dismissed": identity, "reason": entry["reason"]}
        return {"refused": f"there is no finding {identity!r} on a block as it is now: it may be fixed already, or the block was revised since you checked it; call check"}

    def _tool_done(self, slots: list[_Slot], machine: list[_Slot], arguments: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        summary = str(arguments.get("summary") or "").strip()
        for slot in slots:
            if slot.source.translated:
                self._check(slot)   # every check again, on every block: whatever the agent changed, and whatever it did not
        remaining = [self._shown_findings(slot, show=False) for slot in machine]
        document = self._document(slots)
        open_blocks = [entry for findings in remaining for entry in findings if entry["blocking"] and "dismissed" not in entry]
        open_document = [self._shown_document(f, slot, show=False) for f, slot in self._open_document(slots, document)]
        # Whatever the agent was never shown for the text as it is now (a block it revised and did not check) is shown with this answer: done is accepted
        # once it has seen every finding, and a finding that does not block is one it may leave.
        unseen = [entry for findings in remaining for entry in findings if entry["id"] not in self.shown and entry["id"] not in self.known]
        unseen += [entry for entry in (self._shown_document(f, slot, show=False) for f, slot in document if f.severity != "info") if entry["id"] not in self.shown]
        if open_blocks or open_document or unseen:
            for entry in unseen:
                self.shown.setdefault(entry["id"], (entry["policy"], entry.get("block", "document")))
            note = ("done is not accepted yet: " + ("these findings are neither fixed nor dismissed. Fix them with revise (mustFix ones can only be fixed), "
                    "or dismiss the ones that are wrong for this text with your reason" if open_blocks or open_document else
                    "these findings are new for the text as it is now and you have not seen them. They do not block done: fix the ones worth fixing, leave the rest") +
                    ", then call done again.")
            return {"accepted": False, "open": open_blocks + open_document, "unseen": unseen, "note": note}, False
        self.summary = summary
        return {"accepted": True}, True

    # --- stage 6: assemble, check whole, record --------------------------------------------------------------------------------------------------

    def _outcome(self, slots: list[_Slot], stopped: str | None, stopped_reason: str | None, characters: int, *, requeue: bool = False) -> dict[str, Any]:
        request = self.request
        title = next((slot.text for slot in slots if slot.source.kind == "title"), "")
        deck = next((slot.text for slot in slots if slot.source.kind == "deck"), "")
        translated_fields = {slot.source.kind[len(FIELD_PREFIX):]: slot.text for slot in slots if slot.source.kind.startswith(FIELD_PREFIX)}
        body_slots = _body_slots(slots)
        body = join_body([slot.text for slot in body_slots])
        document: list[Finding] = []
        if stopped is None:
            document, _ = request.checker.faithfulness_document(request.source.body, body)
        findings = [f for slot in slots for f in slot.findings]
        outcome = "waiting" if stopped == "waiting" else "saved"
        report_back = self._report_back(slots) if stopped is None else []
        cost = self.spend.cost_usd
        remaining = []
        for slot in slots:
            for f in slot.findings:
                if f.category == "faithfulness" or f.drives_rewrite or f.severity in ("error", "warn"):
                    entry = f.payload()
                    dismissal = self._dismissal(slot, f)
                    if dismissal is not None:
                        entry["dismissed"] = dismissal["reason"]
                    remaining.append(entry)
        remaining += [f.payload() for f in document if f.category == "faithfulness" or f.severity in ("error", "warn")]
        provenance = {
            "schemaVersion": 2,
            "procedure": {"key": PROCEDURE_KEY, "version": request.procedure_version},
            "runKey": request.run_key,
            "source": {"lineageId": request.source.lineage_id, "versionId": request.source.version_id, "versionNumber": request.source.version_number,
                       "contentHash": request.source.content_hash, "language": request.source.language},
            "target": {"language": request.language, "lineageId": request.localization_lineage},
            "blocks": {"translated": sum(1 for s in slots if s.translate), "reused": sum(1 for s in slots if not s.translate and s.owner == "machine" and s.source.translated),
                       "pinned": sum(1 for s in slots if s.owner == "human"), "conflicted": sum(1 for s in slots if s.conflict),
                       "copied": sum(1 for s in slots if not s.source.translated), "sourceCharactersTranslated": characters},
            "models": {"translate": self.models.model, "judge": self.models.model, "agent": self.models.model, "promptVersion": PROMPT_VERSION},
            "versions": request.checker.versions,
            "rounds": self.turns,
            "agent": {"summary": self.summary, "turns": len(self.turns), "reviewed": outcome == "saved", "revisions": self.revisions, "dismissals": self.dismissals,
                      "replacedHumanWording": [{"block": slot.source.id, "wording": slot.replaced} for slot in slots if slot.replaced]
                      + [{"block": entry.source_block, "wording": entry.text, "removed": True} for entry in self.dropped]},
            "evaluation": _evaluation(request.language, self.shown, self.dismissals),
            "findings": _counts(findings + document),
            "remaining": remaining[:200],
            "reportBack": report_back,
            "cost": {"totalUsd": round(cost, 6), "byPurpose": self.spend.by_purpose(),
                     "prediction": request.prediction.payload() if request.prediction else None, "ceilingUsd": request.ceiling_usd},
            "outcome": outcome, "reason": stopped_reason or self.summary,
            "alignment": [{"sourceBlock": s.source.id, "owner": s.owner, "pinned": s.pinned, **({"conflict": True} if s.conflict else {}),
                           **({"dismissed": s.dismissed} if s.dismissed else {})} for s in slots],
            "checklist": _checklist(outcome, len(self.dismissals), request.source.content_hash),
        }
        return {"story": request.localization_lineage, "language": request.language, "reason": provenance["reason"],
                "outcome": outcome, "published": False, "rounds": len(self.turns), "costUsd": round(cost, 6), "requeue": requeue,
                "findings": provenance["findings"], "runKey": request.run_key,
                "translation": {"title": title, "deck": deck, "fields": translated_fields, "body": body, "blocks": [s.text for s in slots]},
                "provenance": provenance}

    def _report_back(self, slots: list[_Slot]) -> list[dict[str, Any]]:
        """Stock phrasing the copy edit keeps finding in the translation that the English block has too: advice for the English Story's editor
        (Ryan, 2026-11-13). Fixing it in the English is the cure; fixing it per language would make the languages differ."""
        checker = self.request.source_checker
        if checker is None:
            return []
        advice = []
        for position, slot in enumerate(slots):
            if not any(f.category == "slop" for f in slot.findings):
                continue
            for finding in checker(slot.source.text):
                if finding.category == "slop":
                    advice.append({"block": position, "sourceBlock": slot.source.id, "phrase": finding.excerpt, "policy": finding.policy,
                                   "message": finding.message})
        return advice


def _body_slots(slots: list[_Slot]) -> list[_Slot]:
    return [slot for slot in slots if slot.source.kind not in ("title", "deck") and not slot.source.kind.startswith(FIELD_PREFIX)]


def finish(request: LocalizeRequest, stages: StageStore, outcome: dict[str, Any]) -> None:
    """Marks the run key finished, so the same run started again does nothing (no model call, no save). Called after the save succeeded."""
    if outcome["outcome"] == "saved":
        stages.put(f"run/{request.run_key}", {key: value for key, value in outcome.items() if key != "translation"})


def _counts(findings: list[Finding]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for finding in findings:
        out.setdefault(finding.category, {}).setdefault(finding.severity, 0)
        out[finding.category][finding.severity] += 1
    return out


def _evaluation(language: str, shown: Mapping[str, tuple[str, str]], dismissals: list[dict[str, Any]]) -> dict[str, Any]:
    """What this run says about the checks, per rule: how many findings the agent was shown and how many it dismissed (PPY-d130d5 reads these across runs, with a
    person's later corrections, so a rule that is often dismissed is visible)."""
    count: Callable[[list[str]], dict[str, int]] = lambda policies: {policy: policies.count(policy) for policy in sorted(set(policies))}  # noqa: E731
    return {"language": language, "shown": count([policy for policy, _ in shown.values()]), "dismissed": count([entry["policy"] for entry in dismissals])}


def _compact(name: str | None, output: dict[str, Any]) -> dict[str, Any]:
    """What a tool's result keeps in the provenance: the findings the agent was shown (rule, severity, message), never the texts it was shown again."""
    if name == "check":
        return {"blocks": [{"id": block["id"], "findings": [{k: f[k] for k in ("id", "policy", "severity", "message") if k in f} for f in block["findings"]],
                            **({"repairedByCode": block["repairedByCode"]} if "repairedByCode" in block else {})} for block in output.get("blocks", [])],
                **({"error": output["error"]} if "error" in output else {})}
    if name == "check_document":
        return {"findings": [{k: f[k] for k in ("id", "policy", "severity", "message", "block") if k in f} for f in output.get("findings", [])]}
    return {key: value for key, value in output.items() if key != "translation"}


def _checklist(outcome: str, dismissed: int, source_hash: str) -> dict[str, dict[str, Any]]:
    """The localization's checklist steps (PPY-c61c9c), each proven by this run's records, none markable by hand."""
    saved = outcome == "saved"
    return {
        "translate": {"done": saved, "proof": f"provenance names source {source_hash}"},
        "faithfulness": {"done": saved, "proof": "parity rules and the bilingual judge on every block; every finding that blocks was fixed"
                         + (f" or dismissed with a recorded reason ({dismissed})" if dismissed else "")},
        "copy_edit": {"done": saved, "proof": "the agent loop's last copy-edit check of every block, run again when the agent declared the translation done"},
        "publish": {"done": False, "proof": "this procedure never publishes"},
        "corrector_review": {"done": False, "optional": True, "proof": "a corrector's correction or Looks right"},
    }


def _finding_payload(finding: Finding) -> dict[str, Any]:
    return {**finding.__dict__, "span": list(finding.span) if finding.span else None}


def _finding_from(payload: Mapping[str, Any]) -> Finding:
    return Finding(**{**payload, "span": tuple(payload["span"]) if payload.get("span") else None})


def _language_name(tag: str) -> str:
    import humanus

    return humanus.resolve_language(tag).name
