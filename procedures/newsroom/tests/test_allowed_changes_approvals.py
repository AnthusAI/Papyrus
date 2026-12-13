"""Hard stop 2 of the interim safety layer (PPY-964ed6): allowed-changes.json cannot change without a person's recorded word.

Every entry of infra/pipeline/allowed-changes.json must either be in BASELINE (the entries that were already there on 2026-12-12, before this rule) or have
an entry in infra/pipeline/allowed-changes-approvals.json naming the change, the person who approved it, the date and their quote. Nothing is ever added to
BASELINE: a new entry goes in the approvals file, on a person's word (AGENTS.md). features_backend/platform/allowed-changes-need-approval.feature says the same story.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ALLOWED = ROOT / "infra" / "pipeline" / "allowed-changes.json"
APPROVALS = ROOT / "infra" / "pipeline" / "allowed-changes-approvals.json"

BASELINE = {
    ("papyrus-monitoring", "SuggestBacklogSchedule", "Remove"),
    ("papyrus-monitoring", "DistinctiveSuggestBacklogSchedule", "Remove"),
    ("papyrus-monitoring", "DecisionReadyInvokePermission", "Replace"),
    ("papyrus-monitoring", "OperatorEmailMapping", "Replace"),
    ("papyrus-monitoring", "OperatorIngestMapping", "Replace"),
    ("papyrus-monitoring", "StoryEventSourceMapping", "Replace"),
    ("papyrus-monitoring", "SuggestEventSourceMapping", "Replace"),
    ("papyrus-monitoring", "OperatorDeadmanSeed", "Replace"),
    ("papyrus-monitoring", "OperatorRecipientKey", "Replace"),
    ("papyrus-monitoring", "OperatorSesEventsPermission", "Replace"),
    ("papyrus-monitoring", "RouterConfigApplier", "Replace"),
    ("papyrus-monitoring", "RouterProcedureRunnerPolicy", "Remove"),
    ("PapyrusChatDataCandidate", "CDKMetadata", "Remove"),
}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def key(entry: dict) -> tuple[str, str, str]:
    return entry["stack"], entry["logicalId"], entry["change"]


def unapproved(allowed: list[dict], approvals: list[dict]) -> list[tuple[str, str, str]]:
    """Entries of allowed-changes.json that are neither baseline nor approved by a complete approval entry."""
    complete = {
        key(a["change"]) for a in approvals
        if isinstance(a.get("change"), dict) and all(a["change"].get(f) for f in ("stack", "logicalId", "change"))
        and str(a.get("approvedBy", "")).strip() and DATE.match(str(a.get("date", ""))) and str(a.get("quote", "")).strip()
    }
    return sorted(key(e) for e in allowed if key(e) not in BASELINE and key(e) not in complete)


def test_every_allowed_change_is_baseline_or_approved_by_a_person():
    allowed = json.loads(ALLOWED.read_text())["allowed"]
    approvals = json.loads(APPROVALS.read_text())["approvals"]
    missing = unapproved(allowed, approvals)
    assert not missing, (
        "infra/pipeline/allowed-changes.json lists changes with no approval. Each needs an entry in infra/pipeline/allowed-changes-approvals.json with "
        '{"change": {"stack", "logicalId", "change"}, "approvedBy", "date": "YYYY-MM-DD", "quote"} from a person who said so; an agent never writes one on its own: ' + repr(missing))


def test_an_entry_with_no_approval_fails():
    added = [{"stack": "s", "logicalId": "Gone", "change": "Remove", "reason": "r"}]
    assert unapproved(added, []) == [("s", "Gone", "Remove")]


def test_an_approval_missing_the_person_the_date_or_the_quote_does_not_count():
    added = [{"stack": "s", "logicalId": "Gone", "change": "Remove", "reason": "r"}]
    good = {"change": {"stack": "s", "logicalId": "Gone", "change": "Remove"}, "approvedBy": "A Person", "date": "2026-12-12", "quote": "yes, remove it"}
    assert unapproved(added, [good]) == []
    for field, bad in (("approvedBy", ""), ("date", "yesterday"), ("quote", " ")):
        assert unapproved(added, [{**good, field: bad}]) == [("s", "Gone", "Remove")]


def test_an_approval_for_another_change_does_not_cover_it():
    added = [{"stack": "s", "logicalId": "Gone", "change": "Remove", "reason": "r"}]
    other = {"change": {"stack": "s", "logicalId": "Gone", "change": "Replace"}, "approvedBy": "A Person", "date": "2026-12-12", "quote": "ok"}
    assert unapproved(added, [other]) == [("s", "Gone", "Remove")]
