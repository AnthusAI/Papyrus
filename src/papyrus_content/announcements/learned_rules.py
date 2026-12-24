"""What the announce drafter learned that applies to more than one Delivery, as rules an admin decides on (PPY-a7174b, slice O4; docs/announcement-learning.md).

A rule is a small record of its own, kept in one site document (``learned_rules``, every version kept like the lists), so it needs no change to the deployed proposals function. It is
proposed with the Deliveries that show it and any that argue against it, and it has no effect on any draft until an admin accepts it. An accepted rule can be retired at any time and a
rejected one is remembered: the same words are not proposed again unless new Deliveries show them. A rule is only ever extra guidance in the drafter's prompt, as ``guidance`` or ``warn``:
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
HEADING = "Rules an admin accepted after reading what people changed in earlier posts. Follow them where they apply, and never let one override the Story's facts or the checks:"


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

    def decide(self, tenant_id: str, by: str, identifier: str, state: str, *, reason: str) -> Rules:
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
            rule["history"].append(self._entry(state, by, reason))

        return self._change(tenant_id, by, f"{state} {identifier}: {reason}", edit)


def active(rules: Rules, *, channel: str, kind: str) -> list[dict[str, Any]]:
    """The rules a draft for this channel and kind reads: accepted ones only, the oldest accepted first. A proposed, rejected or retired rule is never read."""
    chosen = [rule for rule in rules.in_state(ACCEPTED) if rule["channel"] in (channel, "*") and rule["kind"] in (kind, "*")]
    return sorted(chosen, key=lambda rule: next(entry["at"] for entry in reversed(rule["history"]) if entry["state"] == ACCEPTED))


def prompt(rules: Iterable[Mapping[str, Any]]) -> str:
    lines = [f"{number}. ({rule['severity']}) {rule['guidance']}" for number, rule in enumerate(rules, 1)]
    return "" if not lines else HEADING + "\n" + "\n".join(lines)


LEARNED_RULE_PROPOSE = "announcements_learned_rules_propose"
LEARNED_RULE_DECISIONS = {"announcements_learned_rules_accept": ACCEPTED, "announcements_learned_rules_reject": REJECTED, "announcements_learned_rules_retire": RETIRED}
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

    def decide(self, tenant_id, by, identifier, state, *, reason):
        operation = next(name for name, decided in LEARNED_RULE_DECISIONS.items() if decided == state)
        return self._by_request(tenant_id, {"op": operation, "rule": identifier, "reason": reason})


def apply_request(store: LearnedRulesStore, tenant_id: str, by: str, request: Mapping[str, Any]) -> Rules:
    """The function's side: the same change the local store makes. Raises ``LearnedRuleError``."""
    operation = request.get("op")
    if operation == LEARNED_RULE_PROPOSE:
        return store.propose(tenant_id, by, channel=request.get("channel"), kind=request.get("kind"), guidance=request.get("guidance"), severity=request.get("severity"),
                             reason=request.get("reason"), evidence=request.get("evidence") or [], against=request.get("against") or [])
    if operation in LEARNED_RULE_DECISIONS:
        return store.decide(tenant_id, by, str(request.get("rule") or ""), LEARNED_RULE_DECISIONS[operation], reason=request.get("reason"))
    raise LearnedRuleError("invalid_input", f"A change to the learned rules is one of: {', '.join(LEARNED_RULE_OPERATIONS)}.")


def accepted_for_site(client: Any, *, channel: str, kind: str) -> list[dict[str, Any]]:
    """The accepted rules a draft for this channel and kind reads, from the site's own store. A site with no tenant known or no document has none. A read that fails is not hidden: the draft fails and says why,
    so a draft is never written under rules it did not read."""
    from papyrus_content.agent_definitions.cli import _site_store_for
    from papyrus_content.announcements.records import now_iso

    tenant = getattr(client, "tenant_id", None)
    if not tenant:
        return []
    return active(LearnedRulesStore(_site_store_for(client), now=now_iso).read(str(tenant)), channel=channel, kind=kind)
