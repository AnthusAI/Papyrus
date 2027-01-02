"""The per-site publish approval gate (PPY-8c5438).

A site decides whether anything may publish without a person's approval. The setting is site data: one row of
``EditorialCheckSettings`` with the id ``publish-gate`` (editors read it, only admins and operators write it), so a change needs no
deploy and no repository edit.

* ``not_required`` (the default, also when nothing is stored): publishing works as it always did.
* ``required``: ``publish_item`` refuses unless a person approved this version of the item. A person is approved by acting:
  an editor pressing Publish (or Save on a live article) in the console passes ``approved_by`` and is never blocked by their own gate.
  Every other caller (the CLI, an automation or procedure, the import and wiki commands, a Lambda without a signed-in editor) raises
  or reuses one ``hard_gate`` review request about that version and does not publish. A person approving it in the console publishes
  that version (``require_approved_request``); the caller's next run is let through as well, and finds nothing left to do.

A version is the item record plus its content hash, so editing the text asks again; an approval never covers new words.

An agent's publish follows the same setting as a person's: there is no separate rule for a Story that is already published (Ryan removed it on 2026-12-13;
the permission design comes later, Dogwood). A translation is exempt: it follows its original, which a person approved, and translations have no human review
(Ryan, 2026-11-29). Review requests the removed rule filed earlier (``rr-publish-`` and ``rr-unpublish-``) stay readable, and the console still carries out a person's
approval of one through ``require_approved_request``.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from . import review_requests as rr

SETTINGS_MODEL = "EditorialCheckSettings"
SETTINGS_ID = "publish-gate"
REQUIRED = "required"
NOT_REQUIRED = "not_required"
# An enum that can grow: a later value (delegated approval, where an editor agent may approve after a person's first refusal
# lapses) adds a name here and a rule in ``accepted_approver_kinds``; nothing else reads the strings.
APPROVAL_VALUES = (REQUIRED, NOT_REQUIRED)
APPROVER_PERSON = "person"
APPROVER_AGENT = "agent"
NOBODY_ASKED = "nobody_asked"
PUBLISH_APPROVAL_KEY = "publishApproval"
PUBLISH_RECORD_FOR_EDITORS_KEY = "publishRecordForEditors"
LIVE_CHANGE_NOTE_OPTIONAL = "optional"
LIVE_CHANGE_NOTE_REQUIRED = "required"
LIVE_CHANGE_NOTE_VALUES = (LIVE_CHANGE_NOTE_REQUIRED, LIVE_CHANGE_NOTE_OPTIONAL)
DEFAULT_LIVE_CHANGE_NOTE = LIVE_CHANGE_NOTE_OPTIONAL
LIVE_CHANGE_NOTE_MISSING = "live-change-note-required"
LIVE_CHANGE_KEY = "liveChange"
NO_FACTUAL_CHANGE = "no_factual_change"
PUBLIC_CORRECTION = "public_correction"
AGENT_APPROVER_PREFIX = "agent:"
DEFAULT_APPROVAL = NOT_REQUIRED
RAISED_BY = "publish-gate"
APPROVAL_REQUIRED = "approval-required"
APPROVAL_REJECTED = "approval-rejected"
APPROVAL_STALE = "approval-stale"
PUBLISH_PREFIX = "rr-publish-"
UNPUBLISH_PREFIX = "rr-unpublish-"


class PublishGateError(ValueError):
    """The setting was asked to take a value it does not have."""


def read_settings(client) -> dict[str, Any]:
    """The stored gate setting with defaults. Nothing stored means ``not_required``."""
    row = client.get_record(SETTINGS_MODEL, SETTINGS_ID)
    stored = row.get("settings") if row else None
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            stored = {}
    stored = stored if isinstance(stored, dict) else {}
    approval = stored.get("approval")
    live_change_note = stored.get("liveChangeNote")
    return {
        "approval": approval if approval in APPROVAL_VALUES else DEFAULT_APPROVAL,
        "liveChangeNote": live_change_note if live_change_note in LIVE_CHANGE_NOTE_VALUES else DEFAULT_LIVE_CHANGE_NOTE,
        "updatedBy": stored.get("updatedBy"),
        "updatedAt": stored.get("updatedAt"),
        "stored": row is not None,
    }


def publish_approval(client) -> str:
    return read_settings(client)["approval"]


def set_publish_approval(client, approval: str, *, by: str, now: str | None = None) -> dict[str, Any]:
    if approval not in APPROVAL_VALUES:
        raise PublishGateError(f"approval must be one of {', '.join(APPROVAL_VALUES)}.")
    return _store_settings(client, {"approval": approval}, by=by, now=now)


def live_change_note(client) -> str:
    return read_settings(client)["liveChangeNote"]


def set_live_change_note(client, live_change_note_value: str, *, by: str, now: str | None = None) -> dict[str, Any]:
    if live_change_note_value not in LIVE_CHANGE_NOTE_VALUES:
        raise PublishGateError(f"live change note must be one of {', '.join(LIVE_CHANGE_NOTE_VALUES)}.")
    return _store_settings(client, {"liveChangeNote": live_change_note_value}, by=by, now=now)


def _store_settings(client, changed: dict[str, str], *, by: str, now: str | None) -> dict[str, Any]:
    """Each setting is written beside the other, never over it: both live in the one stored record."""
    at = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    kept = read_settings(client)
    value = {"approval": kept["approval"], "liveChangeNote": kept["liveChangeNote"], **changed, "updatedBy": by, "updatedAt": at}
    client.upsert(SETTINGS_MODEL, {"id": SETTINGS_ID, "settings": json.dumps(value)})
    return {**value, "stored": True}


def public_approval(approval_record_of_the_publish: dict[str, Any], *, at: str) -> dict[str, Any]:
    """What anyone may read about a publish's approval: the site's rule, whether a person, an agent or nobody approved, and when. Never who: a name, an address or an
    account id stays in the record signed-in editors read (``record_for_editors``)."""
    return {"siteRule": approval_record_of_the_publish["siteRule"], "approval": approval_record_of_the_publish["approval"], "at": at}


def public_live_change(live_change: dict[str, Any]) -> dict[str, Any]:
    return {"kind": live_change["kind"]}


def record_for_editors(approval_record_of_the_publish: dict[str, Any] | None, live_change: dict[str, Any] | None, *, version_number: Any, at: str, published_by: str) -> dict[str, Any]:
    """The whole record of one publish, kept on the Story's own row, which only signed-in editors read: who published, who approved, through which review request, and who
    stated what kind of change it was."""
    return {"versionNumber": version_number, "at": at, "publishedBy": published_by, "approval": approval_record_of_the_publish, "liveChange": live_change}


def live_change_record(client, *, replaces_a_live_version: bool, has_public_correction: bool, no_factual_change: bool, declared_by: str) -> dict[str, Any] | None:
    """What a publish says about the change it makes to words readers already see. A first publish, or the same version again, says nothing. Where the site
    requires a note, a new version over a live one is refused unless it carries a public correction or the declaration that no fact changed."""
    from .publishing import PublishError

    if not replaces_a_live_version:
        return None
    if has_public_correction and no_factual_change:
        raise PublishError(LIVE_CHANGE_NOTE_MISSING, "Give either a public correction or the declaration that no fact changed, not both.")
    if has_public_correction:
        return {"kind": PUBLIC_CORRECTION, "declaredBy": declared_by}
    if no_factual_change:
        return {"kind": NO_FACTUAL_CHANGE, "declaredBy": declared_by}
    if live_change_note(client) == LIVE_CHANGE_NOTE_REQUIRED:
        raise PublishError(LIVE_CHANGE_NOTE_MISSING, "This Story is live and this site requires a note on every change to a live Story. Say what changed for readers with "
                           '--public-correction "...", or declare --no-factual-change when no fact changed (wording, layout, a typo).')
    return None


def approver_kind_of(request: dict[str, Any]) -> str:
    """Who approved a request: an answer whose ``by`` starts with ``agent:`` is an agent's, anything else a person's."""
    by = str((request.get("answer") or {}).get("by") or "")
    return APPROVER_AGENT if by.startswith(AGENT_APPROVER_PREFIX) else APPROVER_PERSON


def accepted_approver_kinds(approval: str) -> tuple[str, ...]:
    """Whose approval lets a publish through under this setting. ``required`` accepts anyone acting in a signed-in session, a person or an agent working in that
    person's sign-in (Ryan, 2026-12-14: what the person may do, the agent may do). An unattended run under the site's agent policy never answers a review request:
    the gate answers it ``human_required`` before it reaches here."""
    return (APPROVER_PERSON, APPROVER_AGENT)


def request_prefix(item: dict[str, Any], kind: str = PUBLISH_PREFIX) -> str:
    """The id every review request about this version starts with: the record id and its content hash (``rr-publish-``, or ``rr-unpublish-`` for taking it down)."""
    digest = hashlib.sha256(f"{item['id']}\n{item.get('contentHash') or ''}".encode("utf-8")).hexdigest()[:20]
    return f"{kind}{digest}"


def _requests_for(client, prefix: str) -> list[dict[str, Any]]:
    """Every request about this version, by key: the first is ``prefix``, and each later one (raised only after the one before was withdrawn) is the next
    number, so they are read one id at a time until an id has no request. Nothing lists the review requests."""
    requests, number = [], 1
    while (row := client.get_record("ReviewRequest", prefix if number == 1 else f"{prefix}-{number}")) is not None:
        requests.append(rr.read_review(row))
        number += 1
    return requests


def _title(item: dict[str, Any]) -> str:
    return re.sub(r"\s+", " ", str(item.get("title") or item.get("headline") or item.get("slug") or item["id"])).strip()[:160]


def _person_approval(client, prefix: str, *, raise_request, pending_words: str, raised_words: str, rejected_words: str, details: dict[str, Any]) -> dict[str, Any]:
    """The gate's one rule, for any question: a person's approval of a request under ``prefix`` lets the action through; an open request, a refusal or no
    request at all stops it with a ``PublishError`` that names the request (``raise_request`` files the first one; trying again reuses it)."""
    from .publishing import PublishError

    requests = _requests_for(client, prefix)
    approving_request = next((request for request in requests if request["outcome"] == "approved" and approver_kind_of(request) in accepted_approver_kinds(REQUIRED)), None)
    if approving_request is not None:
        return approving_request
    pending = next((request for request in requests if request["state"] == "open"), None)
    if pending is not None:
        raise PublishError(APPROVAL_REQUIRED, pending_words.format(request=pending["id"]), details={**details, "reviewRequestId": pending["id"]})
    declined = next((request for request in requests if request["outcome"] in ("rejected", "feedback")), None)
    if declined is not None:
        raise PublishError(APPROVAL_REJECTED, rejected_words.format(request=declined["id"]), details={**details, "reviewRequestId": declined["id"]})
    created = raise_request(prefix if not requests else f"{prefix}-{len(requests) + 1}")   # earlier requests were withdrawn
    raise PublishError(APPROVAL_REQUIRED, raised_words.format(request=created["id"]), details={**details, "reviewRequestId": created["id"]})


def approval_record(site_rule: str, *, approved_by: str | None = None, approver_kind: str | None = None, review_request_id: str | None = None) -> dict[str, Any]:
    """What a published version says about its approval: the site's rule when it went live, who approved it and how, or plainly that nobody was asked."""
    approval = approver_kind or (APPROVER_PERSON if approved_by else NOBODY_ASKED)
    return {"siteRule": site_rule, "approval": approval, "approvedBy": approved_by, "reviewRequestId": review_request_id}


def ensure_publish_approval(client, item: dict[str, Any], *, approved_by: str | None, actor: str) -> dict[str, Any]:
    """Raise ``PublishError`` unless this version may publish now. The site's setting decides, and stops nothing when it is off.
    Returns the approval record of the publish it lets through (``approval_record``), so a version published with nobody's approval says so."""
    if publish_approval(client) != REQUIRED:
        return approval_record(NOT_REQUIRED, approved_by=approved_by)
    prefix = request_prefix(item)
    if approved_by:
        for request in _requests_for(client, prefix):
            if request["state"] == "open":  # the person's own publish settles the question the gate asked
                rr.answer_review(client, request["id"], decision="approve", by=approved_by, feedback=f"Published by this person (approver: {APPROVER_PERSON}).")
        return approval_record(REQUIRED, approved_by=approved_by)
    lineage_id = item.get("lineageId") or item["id"]
    version = item.get("versionNumber") or 1
    details: dict[str, Any] = {"lineageId": lineage_id, "versionId": item["id"], "versionNumber": version, "action": "publish"}
    from .publish_touchpoint import ask_addendum

    reason = f"Approve publishing: {_title(item)}"
    ask = f"Publishing needs a person's approval on this site. Requested by {actor}. Approve to publish version {version} now." + ask_addendum(client, item)
    lead = "This site needs a person's approval to publish. Nothing was published."

    def raise_request(request_id: str) -> dict[str, Any]:
        return rr.raise_review(client, request_id=request_id, subject={"type": "story", "id": lineage_id}, mode="hard_gate", reason=reason, ask=ask,
                               raised_by=RAISED_BY, links=[{"type": "story", "id": item["id"], "label": f"version {version}"}])

    approve = f"a person approves it in the Notification Center, which publishes version {version}; publishing again changes nothing until then."
    approving_request = _person_approval(
        client, prefix, raise_request=raise_request, details=details,
        pending_words=f"{lead} Review request {{request}} is already waiting: {approve}",
        raised_words=f"{lead} Review request {{request}} was filed: {approve}",
        rejected_words="A person did not approve publishing this version (review request {request}). Change the text to ask again.",
    )
    return approval_record(REQUIRED, approved_by=str((approving_request.get("answer") or {}).get("by") or "") or None,
                           approver_kind=approver_kind_of(approving_request), review_request_id=approving_request["id"])


def require_approved_request(client, request_id: str, item: dict[str, Any], kind: str) -> dict[str, Any]:
    """The console carrying out an approval: the request must be the gate's, approved by a person, and about this very version (record and text) of
    ``kind`` (``publish`` or ``unpublish``). Raises ``PublishError`` (``approval-stale``) otherwise, so an approval never publishes other words."""
    from .publishing import PublishError

    prefix = request_prefix(item, UNPUBLISH_PREFIX if kind == "unpublish" else PUBLISH_PREFIX)
    row = client.get_record("ReviewRequest", request_id)
    request = rr.read_review(row) if row else None
    if (request is None or request.get("raisedBy") != RAISED_BY or not (request_id == prefix or request_id.startswith(f"{prefix}-"))):
        raise PublishError(APPROVAL_STALE, f"Review request {request_id} is not about this version as it is now, so nothing was {kind}ed. "
                                           "The Story changed after the request was made; the next change asks again.")
    if request["outcome"] != "approved" or approver_kind_of(request) not in accepted_approver_kinds(REQUIRED):
        raise PublishError(APPROVAL_STALE, f"Review request {request_id} is not approved by a signed-in editor, so nothing was {kind}ed.")
    return request


def run_command(command: str, flags: list[str]) -> None:
    """``papyrus system config show`` and ``set --approval required|not_required [--dry-run] [--json]``."""
    from .graphql_authoring import create_authoring_client
    from .options import normalize_string, parse_options, resolve_mutation_apply

    options = parse_options(flags)
    as_json = bool(options.get("json"))
    client, claims = create_authoring_client()
    if command == "show":
        settings = read_settings(client)
        print(json.dumps({"ok": True, **settings}, indent=2) if as_json else
              f"publish-gate\tapproval={settings['approval']}\tlive-change-note={settings['liveChangeNote']}\t{'stored' if settings['stored'] else 'default (nothing stored)'}"
              + (f"\tby {settings['updatedBy']} at {settings['updatedAt']}" if settings["updatedBy"] else ""))
        return
    if command != "set":
        raise ValueError("Usage: papyrus system config show | set [--approval required|not_required] [--live-change-note required|optional] [--dry-run] [--json]")
    apply = resolve_mutation_apply(options, "content publish-gate set")
    approval = normalize_string(options.get("approval"))
    note = normalize_string(options.get("live-change-note"))
    require_a_setting_to_change(approval, note)
    stored_before = read_settings(client)
    by = normalize_string((claims or {}).get("sub")) or "papyrus-cli"
    if apply and approval:
        set_publish_approval(client, approval, by=by)
    if apply and note:
        set_live_change_note(client, note, by=by)
    payload, line = change_answer(stored_before, approval, note, written=apply)
    print(json.dumps(payload, indent=2) if as_json else line)


def require_a_setting_to_change(approval: str | None, note: str | None) -> None:
    if approval is None and note is None:
        raise ValueError("Give --approval required|not_required, --live-change-note required|optional, or both.")
    if approval is not None and approval not in APPROVAL_VALUES:
        raise ValueError(f"--approval must be one of {', '.join(APPROVAL_VALUES)}.")
    if note is not None and note not in LIVE_CHANGE_NOTE_VALUES:
        raise ValueError(f"--live-change-note must be one of {', '.join(LIVE_CHANGE_NOTE_VALUES)}.")


def change_answer(stored_before: dict[str, Any], approval: str | None, note: str | None, *, written: bool) -> tuple[dict[str, Any], str]:
    """The answer of a change to the site's publish settings, the same words from the command line and the hosted tools. A setting that was not named is left out."""
    payload: dict[str, Any] = {"ok": True, "dryRun": not written}
    words = ["publish-gate"]
    if approval:
        payload.update({"before": stored_before["approval"], "approval": approval, "changed": stored_before["approval"] != approval})
        words.append(f"approval {stored_before['approval']} -> {approval}")
    if note:
        payload.update({"liveChangeNoteBefore": stored_before["liveChangeNote"], "liveChangeNote": note})
        payload["changed"] = bool(payload.get("changed")) or stored_before["liveChangeNote"] != note
        words.append(f"live-change-note {stored_before['liveChangeNote']} -> {note}")
    words.append("written" if written else "dry run (nothing written)")
    return payload, "\t".join(words)
