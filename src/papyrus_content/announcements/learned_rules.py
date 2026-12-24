"""What the announce drafter learned that applies to more than one Delivery, as rules an admin decides on (PPY-a7174b, slice O4; docs/announcement-learning.md).

A rule is a small record of its own, kept in one site document (``learned_rules``, every version kept like the lists), so it needs no change to the deployed proposals function. It is
proposed with the Deliveries that show it and any that argue against it, and it has no effect on any draft until an admin accepts it, which writes it into the writing guidelines (``learned_rule_guidelines``): the drafter reads the guidelines and nothing else, so a rule never counts twice. An accepted rule can be retired at any time and a
rejected one is remembered: the same words are not proposed again unless new Deliveries show them. A rule is only ever a guideline file of severity ``guidance`` or ``warn`` (prose for the writer, no detector):
it is never a check that refuses a post, and the floors and the checks every draft passes are code that no rule reaches, so a learned rule can never loosen one.
"""
from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

from papyrus_content.site_store import SiteSaveConflict, SiteStore

KIND = "learned_rules"
PROPOSED, ACCEPTED, REJECTED, RETIRED = "proposed", "accepted", "rejected", "retired"
STATES = (PROPOSED, ACCEPTED, REJECTED, RETIRED)
SEVERITIES = ("guidance", "warn")
MAXIMUM_GUIDANCE_CHARACTERS = 600


class LearnedRuleError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Rules:
    version: int
    rules: dict[str, dict[str, Any]]

    def in_state(self, state: str) -> list[dict[str, Any]]:
        return [rule for rule in self.rules.values() if rule["state"] == state]


NARROW, RETIRE = "narrow", "retire"
CHANGES = (NARROW, RETIRE)


def change_id(target: str) -> str:
    """The one proposal to change an accepted rule: the same for the same rule, so a later contradiction finds it."""
    return "change-" + hashlib.sha256(target.encode("utf-8")).hexdigest()[:20]


def rule_id(channel: str, kind: str, guidance: str) -> str:
    """The same words for the same channel and kind are the same rule, so a rejected one is found again."""
    words = " ".join(guidance.lower().split())
    return "rule-" + hashlib.sha256(f"{channel}|{kind}|{words}".encode("utf-8")).hexdigest()[:20]


def _validated(channel: Any, kind: Any, guidance: Any, severity: Any, evidence: Any, against: Any) -> tuple[str, str, str, str, list[str], list[str]]:
    if not isinstance(channel, str) or not channel.strip():
        raise LearnedRuleError("invalid_input", "A learned rule names the channel it is for.")
    if not isinstance(kind, str) or not kind.strip():
        raise LearnedRuleError("invalid_input", "A learned rule names the kind of announcement it is for.")
    if not isinstance(guidance, str) or not guidance.strip():
        raise LearnedRuleError("invalid_input", "A learned rule says what the drafter should do.")
    if len(guidance.strip()) > MAXIMUM_GUIDANCE_CHARACTERS:
        raise LearnedRuleError("invalid_input", f"A learned rule is at most {MAXIMUM_GUIDANCE_CHARACTERS} characters; this one is {len(guidance.strip())}.")
    if severity not in SEVERITIES:
        raise LearnedRuleError("invalid_input", f"A learned rule starts as {' or '.join(SEVERITIES)}, never as a check that refuses a post.")
    shown = [str(item) for item in (evidence or [])]
    if not shown:
        raise LearnedRuleError("invalid_input", "A learned rule names the Deliveries that show it.")
    return channel.strip(), kind.strip(), guidance.strip(), severity, shown, [str(item) for item in (against or [])]


class LearnedRulesStore:
    def __init__(self, site_store: SiteStore, *, now: Callable[[], str]):
        self._store, self._now = site_store, now

    def read(self, tenant_id: str) -> Rules:
        version = self._store.current_version(tenant_id, KIND)
        if version == 0:
            return Rules(0, {})
        return Rules(version, dict(self._store.read_version(tenant_id, KIND, version).get("rules") or {}))

    def _change(self, tenant_id: str, by: str, note: str, edit: Callable[[dict[str, dict[str, Any]]], None]) -> Rules:
        before = self.read(tenant_id)
        rules = copy.deepcopy(before.rules)
        edit(rules)
        try:
            version = self._store.save(tenant_id, KIND, {"rules": rules}, by, note=note.strip(), expected_version=before.version)
        except SiteSaveConflict as error:
            raise LearnedRuleError("stale_version", "The learned rules changed while this change was being made; read them again.") from error
        return Rules(version, rules)

    def _entry(self, state: str, by: str, note: str) -> dict[str, Any]:
        return {"state": state, "by": by, "at": self._now(), "note": note.strip()}

    def propose(self, tenant_id: str, by: str, *, channel: str, kind: str, guidance: str, severity: str, reason: str, evidence: Iterable[str], against: Iterable[str] = ()) -> Rules:
        """Add a proposed rule. Words an admin rejected are not proposed again, unless Deliveries not seen before show them; words already proposed or accepted are left as they are."""
        channel, kind, guidance, severity, shown, contrary = _validated(channel, kind, guidance, severity, list(evidence), list(against))
        if not isinstance(reason, str) or not reason.strip():
            raise LearnedRuleError("invalid_input", "A change to a learned rule needs a reason.")
        identifier = rule_id(channel, kind, guidance)

        def edit(rules: dict[str, dict[str, Any]]) -> None:
            existing = rules.get(identifier)
            if existing is None:
                rules[identifier] = {"id": identifier, "channel": channel, "kind": kind, "guidance": guidance, "severity": severity, "reason": reason.strip(), "evidence": shown,
                                     "against": contrary, "state": PROPOSED, "history": [self._entry(PROPOSED, by, reason)]}
                return
            if existing["state"] in (PROPOSED, ACCEPTED):
                return
            seen = set(existing["evidence"]) | set(existing["against"])
            fresh = [item for item in shown if item not in seen]
            if existing["state"] == REJECTED and not fresh:
                raise LearnedRuleError("constraint_conflict", f"{identifier} was rejected earlier and no new Delivery shows it, so it is not proposed again.")
            existing.update(state=PROPOSED, evidence=[*existing["evidence"], *fresh], against=contrary, severity=severity, reason=reason.strip())
            existing["history"].append(self._entry(PROPOSED, by, reason))

        return self._change(tenant_id, by, f"proposed {identifier}: {reason}", edit)

    def propose_change(self, tenant_id: str, by: str, *, target: str, change: str, guidance: str, reason: str, evidence: Iterable[str]) -> Rules:
        """Propose narrowing or retiring an accepted rule, because later edits undid what it made the drafter do. There is one proposal for a rule: a later contradiction adds its edits to the
        open proposal and strengthens it instead of opening another. A change an admin rejected is proposed again only when an edit not seen before supports it."""
        if change not in CHANGES:
            raise LearnedRuleError("invalid_input", f"A change to an accepted rule is one of: {', '.join(CHANGES)}.")
        if not isinstance(reason, str) or not reason.strip():
            raise LearnedRuleError("invalid_input", "A change to a learned rule needs a reason.")
        current = self.read(tenant_id).rules.get(target)
        if current is None:
            raise LearnedRuleError("not_found", f"There is no learned rule {target}.")
        if current["state"] != ACCEPTED:
            raise LearnedRuleError("constraint_conflict", f"{target} is {current['state']}; only an accepted rule is narrowed or retired.")
        words = guidance if change == NARROW else current["guidance"]
        if change == NARROW and " ".join(str(guidance).lower().split()) == " ".join(current["guidance"].lower().split()):
            raise LearnedRuleError("invalid_input", "A narrowed rule says something different from the rule it narrows.")
        channel, kind, words, severity, shown, _ = _validated(current["channel"], current["kind"], words, current["severity"], list(evidence), [])
        identifier = change_id(target)

        def edit(rules: dict[str, dict[str, Any]]) -> None:
            existing = rules.get(identifier)
            if existing is None:
                rules[identifier] = {"id": identifier, "channel": channel, "kind": kind, "guidance": words, "severity": severity, "reason": reason.strip(), "evidence": shown, "against": [],
                                     "state": PROPOSED, "targets": target, "change": change, "history": [self._entry(PROPOSED, by, reason)]}
                return
            if existing["state"] in (ACCEPTED, RETIRED):
                raise LearnedRuleError("constraint_conflict", f"{identifier} was already {existing['state']}: the rule it changed has been replaced, and what is in force now is held to the same test as its own rule.")
            fresh = [item for item in shown if item not in existing["evidence"]]
            if not fresh:
                if existing["state"] == REJECTED:
                    raise LearnedRuleError("constraint_conflict", f"{identifier} was rejected earlier and no new Delivery shows it, so it is not proposed again.")
                return
            existing.update(state=PROPOSED, evidence=[*existing["evidence"], *fresh], guidance=words, change=change, reason=reason.strip())
            existing["history"].append(self._entry(PROPOSED, by, f"strengthened by {len(fresh)} more edit{'s' if len(fresh) != 1 else ''}: {reason}"))

        return self._change(tenant_id, by, f"proposed to {change} {target}: {reason}", edit)

    def decide(self, tenant_id: str, by: str, identifier: str, state: str, *, reason: str, guideline_version: int | None = None) -> Rules:
        """An admin accepts or rejects a proposed rule, or retires an accepted one. Nothing else moves a rule."""
        if not isinstance(reason, str) or not reason.strip():
            raise LearnedRuleError("invalid_input", "A change to a learned rule needs a reason.")
        allowed = {ACCEPTED: PROPOSED, REJECTED: PROPOSED, RETIRED: ACCEPTED}
        if state not in allowed:
            raise LearnedRuleError("invalid_input", f"A rule is accepted, rejected or retired; not {state}.")

        def edit(rules: dict[str, dict[str, Any]]) -> None:
            rule = rules.get(identifier)
            if rule is None:
                raise LearnedRuleError("not_found", f"There is no learned rule {identifier}.")
            if rule["state"] != allowed[state]:
                raise LearnedRuleError("constraint_conflict", f"{identifier} is {rule['state']}; only a {allowed[state]} rule is {state}.")
            rule["state"] = state
            rule["history"].append({**self._entry(state, by, reason), **({"guidelineVersion": guideline_version} if guideline_version is not None else {})})

        return self._change(tenant_id, by, f"{state} {identifier}: {reason}", edit)


LEARNED_RULE_PROPOSE = "announcements_learned_rules_propose"
LEARNED_RULE_DECISIONS = {"announcements_learned_rules_accept": ACCEPTED, "announcements_learned_rules_reject": REJECTED, "announcements_learned_rules_retire": RETIRED}
LEARNED_RULE_CHANGE = "announcements_learned_rules_propose_change"   # the learner's own request to the site's function: it is not an operation of the table
LEARNED_RULE_OPERATIONS = (LEARNED_RULE_PROPOSE, *LEARNED_RULE_DECISIONS)


class RemoteLearnedRulesStore(LearnedRulesStore):
    """The learned rules as a signed-in person changes them: read from the site store as the local store does, and every change sent to the site's agent-policy function, because the
    person's own credentials hold no write on the document. ``send(request)`` answers ``{"ok": True, "version": n, "rules": {...}}`` or ``{"ok": False, "error": code, "message": words}``."""

    def __init__(self, site_store: SiteStore, send: Callable[[dict[str, Any]], dict[str, Any]], *, now: Callable[[], str]):
        super().__init__(site_store, now=now)
        self._send = send

    def _by_request(self, tenant_id: str, request: dict[str, Any]) -> Rules:
        answer = self._send({"tenantId": tenant_id, **request})
        if not answer.get("ok"):
            raise LearnedRuleError(str(answer.get("error") or "invalid_input"), str(answer.get("message") or "The site's function refused the change to the learned rules."))
        return Rules(int(answer["version"]), dict(answer["rules"]))

    def propose(self, tenant_id, by, *, channel, kind, guidance, severity, reason, evidence, against=()):
        return self._by_request(tenant_id, {"op": LEARNED_RULE_PROPOSE, "channel": channel, "kind": kind, "guidance": guidance, "severity": severity, "reason": reason,
                                            "evidence": list(evidence), "against": list(against)})

    def propose_change(self, tenant_id, by, *, target, change, guidance, reason, evidence):
        return self._by_request(tenant_id, {"op": LEARNED_RULE_CHANGE, "rule": target, "change": change, "guidance": guidance, "reason": reason, "evidence": list(evidence)})

    def decide(self, tenant_id, by, identifier, state, *, reason, guideline_version=None):
        operation = next(name for name, decided in LEARNED_RULE_DECISIONS.items() if decided == state)
        return self._by_request(tenant_id, {"op": operation, "rule": identifier, "reason": reason, **({"guidelineVersion": guideline_version} if guideline_version is not None else {})})


def apply_request(store: LearnedRulesStore, tenant_id: str, by: str, request: Mapping[str, Any]) -> Rules:
    """The function's side: the same change the local store makes. Raises ``LearnedRuleError``."""
    operation = request.get("op")
    if operation == LEARNED_RULE_PROPOSE:
        return store.propose(tenant_id, by, channel=request.get("channel"), kind=request.get("kind"), guidance=request.get("guidance"), severity=request.get("severity"),
                             reason=request.get("reason"), evidence=request.get("evidence") or [], against=request.get("against") or [])
    if operation == LEARNED_RULE_CHANGE:
        return store.propose_change(tenant_id, by, target=str(request.get("rule") or ""), change=request.get("change"), guidance=request.get("guidance") or "", reason=request.get("reason"),
                                    evidence=request.get("evidence") or [])
    if operation in LEARNED_RULE_DECISIONS:
        return store.decide(tenant_id, by, str(request.get("rule") or ""), LEARNED_RULE_DECISIONS[operation], reason=request.get("reason"),
                              guideline_version=request.get("guidelineVersion"))
    raise LearnedRuleError("invalid_input", f"A change to the learned rules is one of: {', '.join(LEARNED_RULE_OPERATIONS)}.")

