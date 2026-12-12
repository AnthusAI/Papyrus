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

**A change to a live Story by an agent always waits for a person** (Ryan, 2026-12-11; whatever the site's setting). When the caller declared itself an agent
(``actorKind`` agent, on the command line, over the hosted tools or in a procedure run) and the Story already has a published version, a publish of a new
version, a dated correction (a publish) and an unpublish are not applied: one ``hard_gate`` review request names the Story, the version and what changes
(title, blurb, body, picture), and the answer is ``approval-required``. A person's own publish or unpublish goes through as before. A Story's first publish
keeps the site's setting above. A translation is exempt: it follows its original, which a person approved, and translations have no human review
(Ryan, 2026-11-29). A person approving the request in the console publishes (or takes down) that exact version at once; an agent's later retry of the
same version is let through by the approval.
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
    return {
        "approval": approval if approval in APPROVAL_VALUES else DEFAULT_APPROVAL,
        "updatedBy": stored.get("updatedBy"),
        "updatedAt": stored.get("updatedAt"),
        "stored": row is not None,
    }


def publish_approval(client) -> str:
    return read_settings(client)["approval"]


def set_publish_approval(client, approval: str, *, by: str, now: str | None = None) -> dict[str, Any]:
    if approval not in APPROVAL_VALUES:
        raise PublishGateError(f"approval must be one of {', '.join(APPROVAL_VALUES)}.")
    at = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    value = {"approval": approval, "updatedBy": by, "updatedAt": at}
    client.upsert(SETTINGS_MODEL, {"id": SETTINGS_ID, "settings": json.dumps(value)})
    return {**value, "stored": True}


def approver_kind_of(request: dict[str, Any]) -> str:
    """Who approved a request: an answer whose ``by`` starts with ``agent:`` is an agent's, anything else a person's."""
    by = str((request.get("answer") or {}).get("by") or "")
    return APPROVER_AGENT if by.startswith(AGENT_APPROVER_PREFIX) else APPROVER_PERSON


def accepted_approver_kinds(approval: str) -> tuple[str, ...]:
    """Whose approval lets a publish through under this setting. ``required`` accepts a person only."""
    return (APPROVER_PERSON,)


def request_prefix(item: dict[str, Any], kind: str = PUBLISH_PREFIX) -> str:
    """The id every review request about this version starts with: the record id and its content hash (``rr-publish-``, or ``rr-unpublish-`` for taking it down)."""
    digest = hashlib.sha256(f"{item['id']}\n{item.get('contentHash') or ''}".encode("utf-8")).hexdigest()[:20]
    return f"{kind}{digest}"


def agent_acting() -> bool:
    """True when the caller declared itself an agent (``actorKind`` agent): the declaration verified on the server, or the command line's own."""
    from .story_provenance import current_provenance

    return (current_provenance() or {}).get("actorKind") == APPROVER_AGENT


def _translation(client, item: dict[str, Any]) -> bool:
    from .localization_publish import original_of

    return original_of(client, item) is not None


def _front(row: dict[str, Any]) -> dict[str, Any]:
    import yaml

    metadata = row.get("metadata")
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata) if metadata.strip() else {}
        except ValueError:
            metadata = {}
    text = (metadata or {}).get("frontMatterYaml") if isinstance(metadata, dict) else None
    try:
        loaded = yaml.safe_load(text) if isinstance(text, str) and text.strip() else {}
    except yaml.YAMLError:
        loaded = {}
    return loaded if isinstance(loaded, dict) else {}


def _plain(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("src") or value.get("url") or json.dumps(value, sort_keys=True)
    return re.sub(r"\s+", " ", str(value or "")).strip()


def live_changes(live: dict[str, Any], item: dict[str, Any]) -> list[dict[str, Any]]:
    """What publishing ``item`` would change on the live page ``live`` (a ``PublishedItem``), in the words a person checks: title, blurb, body, picture."""
    old_front, new_front = _front(live), _front(item)
    changes: list[dict[str, Any]] = []
    for field, old, new in (
        ("title", live.get("title") or live.get("headline") or old_front.get("title"), item.get("title") or item.get("headline") or new_front.get("title")),
        ("blurb", old_front.get("blurb"), new_front.get("blurb")),
        ("picture", old_front.get("coverImage"), new_front.get("coverImage")),
    ):
        if _plain(old) != _plain(new):
            changes.append({"field": field, "from": _plain(old)[:300] or None, "to": _plain(new)[:300] or None})
    if (live.get("bodyMarkus") or "").strip() != (item.get("bodyMarkus") or "").strip():
        changes.append({"field": "body"})
    changes.sort(key=lambda change: ("title", "blurb", "body", "picture").index(change["field"]))
    return changes


def describe_changes(changes: list[dict[str, Any]]) -> str:
    """One line: ``title "A" -> "B"; body changed``."""
    if not changes:
        return "no change to the title, blurb, body or picture (other details differ)"
    words = []
    for change in changes:
        if change["field"] in ("title", "blurb"):
            words.append(f'{change["field"]} "{change.get("from") or ""}" -> "{change.get("to") or ""}"')
        elif change["field"] == "picture":
            words.append("picture " + ("removed" if not change.get("to") else "added" if not change.get("from") else "replaced"))
        else:
            words.append("body changed")
    return "; ".join(words)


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


def _person_approval(client, prefix: str, *, raise_request, pending_words: str, raised_words: str, rejected_words: str, details: dict[str, Any]) -> None:
    """The gate's one rule, for any question: a person's approval of a request under ``prefix`` lets the action through; an open request, a refusal or no
    request at all stops it with a ``PublishError`` that names the request (``raise_request`` files the first one; trying again reuses it)."""
    from .publishing import PublishError

    requests = _requests_for(client, prefix)
    if any(request["outcome"] == "approved" and approver_kind_of(request) in accepted_approver_kinds(REQUIRED) for request in requests):
        return
    pending = next((request for request in requests if request["state"] == "open"), None)
    if pending is not None:
        raise PublishError(APPROVAL_REQUIRED, pending_words.format(request=pending["id"]), details={**details, "reviewRequestId": pending["id"]})
    declined = next((request for request in requests if request["outcome"] in ("rejected", "feedback")), None)
    if declined is not None:
        raise PublishError(APPROVAL_REJECTED, rejected_words.format(request=declined["id"]), details={**details, "reviewRequestId": declined["id"]})
    created = raise_request(prefix if not requests else f"{prefix}-{len(requests) + 1}")   # earlier requests were withdrawn
    raise PublishError(APPROVAL_REQUIRED, raised_words.format(request=created["id"]), details={**details, "reviewRequestId": created["id"]})


def ensure_publish_approval(client, item: dict[str, Any], *, approved_by: str | None, actor: str, live: dict[str, Any] | None = None) -> None:
    """Raise ``PublishError`` unless this version may publish now. ``live`` is the Story's ``PublishedItem`` when one exists and this version is not it:
    an agent's publish over it always needs a person (see the module). Otherwise the site's setting decides, and does nothing when it is off."""
    changes_live = live is not None and not approved_by and agent_acting() and not _translation(client, item)
    approval = publish_approval(client)
    if approval != REQUIRED and not changes_live:
        return
    prefix = request_prefix(item)
    if approved_by:
        for request in _requests_for(client, prefix):
            if request["state"] == "open":  # the person's own publish settles the question the gate asked
                rr.answer_review(client, request["id"], decision="approve", by=approved_by, feedback=f"Published by this person (approver: {APPROVER_PERSON}).")
        return
    lineage_id = item.get("lineageId") or item["id"]
    version = item.get("versionNumber") or 1
    details: dict[str, Any] = {"lineageId": lineage_id, "versionId": item["id"], "versionNumber": version, "action": "publish"}
    if changes_live:
        changes = live_changes(live, item)
        summary = describe_changes(changes)
        details.update({"live": True, "changes": changes})
        reason = f"Approve a change to a live Story: {_title(item)}"
        ask = (f"{actor} (an agent) asked to publish version {version} of this live Story. Nothing public has changed. What changes: {summary}. "
               f"Approve to publish version {version} now; reject to keep the live page as it is.")
        lead = f"This Story is live, and an agent's change to a live Story waits for a person. Nothing public changed (what would change: {summary})."
    else:
        from .publish_touchpoint import ask_addendum

        reason = f"Approve publishing: {_title(item)}"
        ask = f"Publishing needs a person's approval on this site. Requested by {actor}. Approve to publish version {version} now." + ask_addendum(client, item)
        lead = "This site needs a person's approval to publish. Nothing was published."

    def raise_request(request_id: str) -> dict[str, Any]:
        return rr.raise_review(client, request_id=request_id, subject={"type": "story", "id": lineage_id}, mode="hard_gate", reason=reason, ask=ask,
                               raised_by=RAISED_BY, links=[{"type": "story", "id": item["id"], "label": f"version {version}"}])

    approve = f"a person approves it in the Notification Center, which publishes version {version}; publishing again changes nothing until then."
    _person_approval(
        client, prefix, raise_request=raise_request, details=details,
        pending_words=f"{lead} Review request {{request}} is already waiting: {approve}",
        raised_words=f"{lead} Review request {{request}} was filed: {approve}",
        rejected_words=f"A person did not approve publishing this version (review request {{request}}). Change the text to ask again.",
    )


def ensure_unpublish_approval(client, live_item: dict[str, Any], *, actor: str) -> None:
    """Raise ``PublishError`` unless this unpublish may go ahead: an agent taking a live Story down needs a person's approval (see the module); anyone else
    unpublishes as before. ``live_item`` is the version that is published now."""
    if not agent_acting() or _translation(client, live_item):
        return
    lineage_id = live_item.get("lineageId") or live_item["id"]
    version = live_item.get("versionNumber") or 1

    def raise_request(request_id: str) -> dict[str, Any]:
        return rr.raise_review(
            client, request_id=request_id, subject={"type": "story", "id": lineage_id}, mode="hard_gate", raised_by=RAISED_BY,
            reason=f"Approve taking a live Story down: {_title(live_item)}",
            ask=f"{actor} (an agent) asked to unpublish this live Story (version {version}). Nothing public has changed. Approve to take the page down now; "
                "reject to keep it up.",
            links=[{"type": "story", "id": live_item["id"], "label": f"version {version}"}])

    lead = "This Story is live, and an agent taking a live Story down waits for a person. Nothing public changed."
    approve = "a person approves it in the Notification Center, which takes the page down; unpublishing again changes nothing until then."
    _person_approval(
        client, request_prefix(live_item, UNPUBLISH_PREFIX), raise_request=raise_request,
        details={"lineageId": lineage_id, "versionId": live_item["id"], "versionNumber": version, "action": "unpublish", "live": True},
        pending_words=f"{lead} Review request {{request}} is already waiting: {approve}",
        raised_words=f"{lead} Review request {{request}} was filed: {approve}",
        rejected_words="A person did not approve taking this Story down (review request {request}).",
    )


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
    if request["outcome"] != "approved" or approver_kind_of(request) != APPROVER_PERSON:
        raise PublishError(APPROVAL_STALE, f"Review request {request_id} is not approved by a person, so nothing was {kind}ed.")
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
              f"publish-gate\tapproval={settings['approval']}\t{'stored' if settings['stored'] else 'default (nothing stored)'}"
              + (f"\tby {settings['updatedBy']} at {settings['updatedAt']}" if settings["updatedBy"] else ""))
        return
    if command != "set":
        raise ValueError("Usage: papyrus system config show | set --approval required|not_required [--dry-run] [--json]")
    apply = resolve_mutation_apply(options, "content publish-gate set")
    approval = normalize_string(options.get("approval"))
    if approval not in APPROVAL_VALUES:
        raise ValueError(f"--approval must be one of {', '.join(APPROVAL_VALUES)}.")
    before = read_settings(client)["approval"]
    by = normalize_string((claims or {}).get("sub")) or "papyrus-cli"
    if apply:
        set_publish_approval(client, approval, by=by)
    payload = {"ok": True, "dryRun": not apply, "before": before, "approval": approval, "changed": before != approval}
    print(json.dumps(payload, indent=2) if as_json else
          f"publish-gate\tapproval {before} -> {approval}\t{'written' if apply else 'dry run (nothing written)'}")
