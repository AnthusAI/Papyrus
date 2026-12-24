"""The learner: it reads what people changed in earlier posts and proposes learned rules for an admin to decide on (PPY-a7174b, slice O4; ``learned_rules``).

It proposes nothing from one edit that carries no stated reason: a single change might be a matter of taste or of that one Story. It proposes from a repeated change (two or more edits that
agree) or from one edit whose person said why. A candidate rule is then tested against the account's own history: the posts a person approved and sent unchanged. Each of those the rule
would have changed argues against it and is shown beside the edits that support it; a rule that more approved posts argue against than edits support is not proposed at all, since the
people who approve posts have told us the opposite more often than they have told us this. Nothing here is accepted: the proposal waits for an admin, and the learner only ever proposes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from .drafting import Llm
from .learned_examples import Example
from .learned_rules import MAXIMUM_GUIDANCE_CHARACTERS, LearnedRuleError, LearnedRulesStore, rule_id

MAXIMUM_EDITS_READ = 20
MAXIMUM_APPROVED_POSTS_TESTED = 40
MAXIMUM_RULES_PER_RUN = 3

CANDIDATES_SYSTEM = (
    "You read how people changed the posts a machine drafted for a publication, and propose short rules the drafter should follow so people need to make those changes less. "
    "Propose a rule only for a change that repeats across edits, or that a person explained. Never propose a rule from a single edit with no stated reason. A rule is one or two plain sentences "
    f"of at most {MAXIMUM_GUIDANCE_CHARACTERS} characters about how to write, never about a fact, a Story or a name. List the numbers of the edits each rule comes from."
)
CANDIDATES_SCHEMA = {"type": "json_schema", "name": "learned_rule_candidates", "strict": True,
                     "schema": {"type": "object", "additionalProperties": False, "required": ["rules"],
                                "properties": {"rules": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["guidance", "edits"],
                                                                                    "properties": {"guidance": {"type": "string"}, "edits": {"type": "array", "items": {"type": "integer"}}}}}}}}
TEST_SYSTEM = (
    "A rule for writing posts is given, with posts that a person approved and sent exactly as the machine drafted them. List the numbers of the posts the rule would have made the "
    "drafter write differently. A post the rule does not apply to, or already follows, is not listed."
)
TEST_SCHEMA = {"type": "json_schema", "name": "learned_rule_test", "strict": True,
               "schema": {"type": "object", "additionalProperties": False, "required": ["would_change"],
                          "properties": {"would_change": {"type": "array", "items": {"type": "integer"}}}}}


@dataclass(frozen=True)
class ApprovedPost:
    """A sent post a person approved without changing it."""
    delivery: str
    text: str


@dataclass
class Learned:
    proposed: list[str] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)   # each candidate not proposed, with why, so a run says what it left out


def has_something_to_learn(edits: Sequence[Example]) -> bool:
    """A repeated change, or one a person explained. One edit with no stated reason is not enough."""
    return len(edits) >= 2 or any((edit.reason or "").strip() for edit in edits)


def _numbered(items: Sequence[str]) -> str:
    return "\n\n".join(f"{number}. {item}" for number, item in enumerate(items, 1))


def _edit_text(edit: Example) -> str:
    return f"Draft: {edit.before}\nPerson's version: {edit.after}" + (f"\nWhy: {edit.reason}" if edit.reason else "")


def _valid_numbers(numbers: Any, count: int) -> list[int]:
    return sorted({int(number) for number in numbers or [] if isinstance(number, int) and 1 <= number <= count})


def learn(store: LearnedRulesStore, tenant_id: str, *, channel: str, kind: str, edits: Sequence[Example], approved: Sequence[ApprovedPost], llm: Llm, by: str) -> Learned:
    """Propose the rules the edits teach, each tested against the approved posts. Writes only proposals."""
    result = Learned()
    read = list(edits)[:MAXIMUM_EDITS_READ]
    if not has_something_to_learn(read):
        result.skipped.append({"why": "one edit with no stated reason is not enough to propose a rule"})
        return result
    answer = llm(CANDIDATES_SYSTEM, f"Channel: {channel}. Kind: {kind}.\n\nEdits:\n\n{_numbered([_edit_text(edit) for edit in read])}", CANDIDATES_SCHEMA)
    tested_against = list(approved)[:MAXIMUM_APPROVED_POSTS_TESTED]
    for candidate in (answer.get("rules") or [])[:MAXIMUM_RULES_PER_RUN]:
        guidance = str(candidate.get("guidance") or "").strip()
        numbers = _valid_numbers(candidate.get("edits"), len(read))
        supporting = [read[number - 1] for number in numbers]
        if not guidance or not supporting:
            result.skipped.append({"guidance": guidance, "why": "the rule names no edit it comes from"})
            continue
        if not has_something_to_learn(supporting):
            result.skipped.append({"guidance": guidance, "why": "it comes from one edit with no stated reason"})
            continue
        against = _approved_posts_the_rule_would_change(guidance, tested_against, llm)
        if len(against) > len(supporting):
            result.skipped.append({"guidance": guidance, "why": f"{len(against)} approved posts argue against it and {len(supporting)} edits support it"})
            continue
        reason = f"{len(supporting)} edit{'s' if len(supporting) != 1 else ''} by people" + (f"; {len(against)} approved post{'s' if len(against) != 1 else ''} it would have changed" if against else "; no approved post it would have changed")
        try:
            store.propose(tenant_id, by, channel=channel, kind=kind, guidance=guidance, severity="guidance", reason=reason,
                                         evidence=[edit.delivery for edit in supporting], against=[post.delivery for post in against])
        except LearnedRuleError as error:   # a rule already rejected with nothing new to show it, or too long: said, and the rest still go
            result.skipped.append({"guidance": guidance, "why": error.message})
            continue
        result.proposed.append(rule_id(channel, kind, guidance))
    return result


def _approved_posts_the_rule_would_change(guidance: str, approved: Sequence[ApprovedPost], llm: Llm) -> list[ApprovedPost]:
    if not approved:
        return []
    answer = llm(TEST_SYSTEM, f"Rule: {guidance}\n\nApproved posts:\n\n{_numbered([post.text for post in approved])}", TEST_SCHEMA)
    return [approved[number - 1] for number in _valid_numbers(answer.get("would_change"), len(approved))]


def approved_unchanged(deliveries: Any, *, channel: str, account_id: str, words_of: Callable[[str], str] = str.strip, limit: int = MAXIMUM_APPROVED_POSTS_TESTED) -> list[ApprovedPost]:
    """The account's newest sent posts that no person changed, read through the account index, newest first, at most ``limit`` (nothing further is read after that)."""
    from . import delivery_text as dt
    from .delivery_examples import final_version, person_changed
    from .records import SENT

    found: list[ApprovedPost] = []
    for row in deliveries.for_account(channel, account_id):
        number = final_version(row) if row.get("state") == SENT else None
        if number is None:
            continue
        entry = next((version for version in dt.versions_of(row) if int(version["number"]) == number), None)
        text = deliveries.sent_text(row)
        if entry is None or person_changed(entry) or not text:
            continue
        found.append(ApprovedPost(delivery=row["id"], text=words_of(text)))
        if len(found) >= limit:
            break
    return found
