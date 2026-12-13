"""The ``announcements`` function's operations: what the console calls. Editors read; admins change.

Each operation answers ``{"ok": true, ...}`` or ``{"ok": false, "error": code, "message": plain words}``. No answer holds a secret.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Mapping

from ..actor_identity import (  # noqa: F401
    PERSON_CLIENT_IDS_VARIABLE,
    credential_is_person,
    person_client_ids,
)
from ..appsync_event import NoOperation, operation_name
from . import opportunity_inbox, opportunity_runs, opportunity_search
from .channel import native_image_upload_supported
from .opportunity_decisions import DecisionStore
from .settings import AnnouncementSettings
from .x_account import AnnouncementError, XAccounts, has_media_permission

READS = {"announcementsSettings", "announcementsXStatus", "announcementsXUsage", "announcementsXSpend"}
CHANGES = {"announcementsSaveSettings", "announcementsPause", "announcementsXSaveApp", "announcementsXBegin",
           "announcementsXComplete", "announcementsXDisconnect"}
PAID_SEARCH = "opportunitiesXSearch"
RUN_HISTORY = "opportunitiesRunHistory"
INBOX = "opportunitiesInbox"
DECIDE = "opportunitiesDecide"
OPERATIONS = sorted(READS | CHANGES | {PAID_SEARCH})


#: The group an IAM role of the function's own AWS account acts in: the shared procedure runner that runs the announce agent signs its calls with its role, which carries no
#: Cognito group. It may make the read operations only; every change stays an admin's.
OPERATOR = "operator"
LOGGER = logging.getLogger(__name__)


def is_operator_of_this_account(identity: Mapping[str, Any], account_id: str | None) -> bool:
    """An IAM principal (a role or user) of ``account_id``. A Cognito user, or an identity-pool user, is not one."""
    if not account_id:
        return False
    arn = identity.get("userArn")
    return (isinstance(arn, str) and arn.startswith("arn:") and identity.get("accountId") == account_id
            and not identity.get("cognitoIdentityId") and not identity.get("sub") and not identity.get("claims"))


def handle_event(event: Mapping[str, Any], accounts: XAccounts, settings: AnnouncementSettings, ledger: Callable[[], Any] | None = None,
                 *, account_id: str | None = None, run_store: Callable[[], Any] | None = None,
                 reference_lookup: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """What the function does with one AppSync request: the operation is the GraphQL field (``appsync_event.operation_name``),
    the payload is the ``input`` argument, and the caller's groups and name come from the identity."""
    try:
        operation = operation_name(event)
    except NoOperation as error:
        return {"ok": False, "error": "no_operation", "message": str(error)}
    identity = event.get("identity") or {}
    groups = identity.get("groups") if isinstance(identity.get("groups"), list) else []
    claims = identity.get("claims") or {}
    actor = str(claims.get("email") or identity.get("username") or "console")[:100]
    if is_operator_of_this_account(identity, account_id):
        groups, actor = [OPERATOR], str(identity.get("userArn"))[:100]
    try:
        payload = _payload((event.get("arguments") or {}).get("input"))
    except ValueError:
        return {"ok": False, "error": "invalid_input", "message": "The request input must be a JSON object."}
    if operation in {PAID_SEARCH, RUN_HISTORY, INBOX, DECIDE}:
        try:
            if not {"editor", "admin"}.intersection(groups):
                raise AnnouncementError("forbidden", "Your role cannot search for this site.")
            person = credential_is_person(claims)
            granted = opportunity_search.authorize(identity, person, settings if operation == PAID_SEARCH else None)
            if granted is not None:   # a command-line session the admin granted: one search for one Reference, with its request id
                return _command_line_search(payload, identity, accounts, settings, ledger, granted, run_store, reference_lookup)
            if operation == RUN_HISTORY:
                cursor = opportunity_runs.validated_cursor(payload)
                try:
                    if run_store is None:
                        raise RuntimeError("Run store not configured")
                    return {"ok": True, **run_store().list_recent(cursor)}
                except Exception:
                    raise AnnouncementError("history_unavailable", "Saved search history is unavailable.") from None
            ranked_search = operation == PAID_SEARCH and "brief" in payload
            brief_input = payload.pop("brief") if ranked_search else None
            wants_inbox = operation in {INBOX, DECIDE} or ranked_search
            if wants_inbox and run_store is None:
                raise AnnouncementError("opportunity_inbox_unavailable", "The newsroom inbox is not configured on this site.")
            if run_store is None:
                return {"ok": True, **opportunity_search.search(payload, accounts, settings, ledger)}
            if operation == PAID_SEARCH:
                query, limit = opportunity_search.validated_query(payload)
            try:
                store = run_store()
            except Exception:
                raise AnnouncementError("search_run_store_unavailable",
                                        "The search history is unavailable. Nothing was searched.") from None
            decisions = DecisionStore(store.table, store.tenant_id, store.clock) if wants_inbox else None
            if operation == INBOX:
                try:
                    if set(payload) - {"cursor"} or ("cursor" in payload and not isinstance(payload["cursor"], str)):
                        raise ValueError("Invalid cursor")
                    return {"ok": True, **decisions.list_page(payload.get("cursor"))}
                except ValueError:
                    raise AnnouncementError("opportunity_invalid_cursor", "Use an inbox cursor from the previous page.") from None
                except Exception:
                    raise AnnouncementError("opportunity_inbox_unavailable", "Saved opportunities are unavailable.") from None
            if wants_inbox and reference_lookup is None:
                raise AnnouncementError("opportunity_inbox_unavailable", "The newsroom inbox is not configured on this site.")
            try:
                if operation == DECIDE:
                    return opportunity_inbox.decide(payload, identity["sub"], store, decisions, reference_lookup)
                brief = opportunity_inbox.parse_brief(brief_input, query, reference_lookup, store.tenant_id) if wants_inbox else None
            except AnnouncementError:
                raise
            except Exception:
                raise AnnouncementError("opportunity_inbox_unavailable", "The newsroom could not verify or save the opportunity.") from None
            return opportunity_runs.record_search(
                store, query, limit, identity["sub"],
                lambda reserve: opportunity_search.search(payload, accounts, settings, ledger, on_reserved=reserve),
                select_candidate=(lambda result: opportunity_inbox.rank(result, brief, decisions)) if brief else None,
            )
        except AnnouncementError as error:
            return {"ok": False, "error": error.code, "message": error.message}
    person = credential_is_person(claims)
    return handle(operation, payload, [g for g in groups if isinstance(g, str)], actor, accounts, settings, ledger,
                  person_credential=person, authorize_search_settings=lambda: opportunity_search.authorize(identity, person),
                  search_grant_subject=identity.get("sub") if person else None)


def _command_line_search(payload: dict[str, Any], identity: Mapping[str, Any], accounts: XAccounts, settings: AnnouncementSettings, ledger: Callable[[], Any] | None,
                         granted: Mapping[str, Any], run_store: Callable[[], Any] | None, reference_lookup: Callable[[str], Any] | None) -> dict[str, Any]:
    """The one search a granted command-line session may make. Everything is checked before a request id is claimed, and the id is claimed before money is reserved, so a repeat
    (or a replay of the same request) is refused without a second reservation or a second call to X. The run's receipt is the site's existing one."""
    from datetime import datetime, timezone

    from .opportunity_inbox import accepted_reference

    search_input, reference_id, request_id = opportunity_search.cli_request(payload)
    query, limit = opportunity_search.validated_query(search_input)
    if run_store is None or reference_lookup is None:
        raise AnnouncementError("opportunity_inbox_unavailable", "The newsroom inbox is not configured on this site.")
    try:
        store = run_store()
    except Exception:
        raise AnnouncementError("search_run_store_unavailable", "The search history is unavailable. Nothing was searched.") from None
    try:
        row = accepted_reference(reference_lookup, store.tenant_id, reference_id)
    except AnnouncementError:
        raise
    except Exception:
        raise AnnouncementError("opportunity_inbox_unavailable", "The newsroom could not verify the Reference.") from None
    opportunity_search.check_reference(row, datetime.now(timezone.utc))
    answer = opportunity_runs.record_search(
        store, query, limit, identity["sub"],
        lambda reserve: opportunity_search.search(search_input, accounts, settings, ledger, on_reserved=reserve, authorized_settings=granted),
        request_id=request_id)
    _log_search_outcome("complete" if answer.get("ok") else str(answer.get("error")), **(answer.get("receipt") or {}))
    return answer


def _log_search_outcome(outcome: str, **receipt: Any) -> None:
    # Never the query, a token, a provider body, the subject or any post text: the outcome and the receipt's counts and amounts only.
    LOGGER.warning("%s", json.dumps({"event": "opportunities_x_search", "outcome": outcome, **receipt}, sort_keys=True))


def _payload(raw: Any) -> dict[str, Any]:
    """The ``input`` argument is AWSJSON: a JSON object, or its text. Absent means an empty request."""
    if raw is None:
        return {}
    parsed = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(parsed, dict):
        raise ValueError("input is not a JSON object")
    return parsed


def turns_announcements_on(operation: str, payload: dict[str, Any], settings: AnnouncementSettings) -> bool:
    if operation != "announcementsSaveSettings":
        return False
    proposed = payload.get("settings") or {}
    return isinstance(proposed, dict) and proposed.get("mode") == "on" and settings.read().get("mode") != "on"


def changes_search_settings(proposed: Any, current: Mapping[str, Any]) -> bool:
    if not isinstance(proposed, dict):
        return False
    options = current.get("opportunities") or {}
    if "opportunities" in proposed and proposed["opportunities"] != options:
        return True
    return bool(options.get("enabled") and "billingCycleDay" in proposed and proposed["billingCycleDay"] != current.get("billingCycleDay"))


def handle(operation: str, payload: dict[str, Any], groups: list[str], actor: str, accounts: XAccounts, settings: AnnouncementSettings,
           ledger: Callable[[], Any] | None = None, *, person_credential: bool = True,
           authorize_search_settings: Callable[[], None] | None = None, search_grant_subject: str | None = None) -> dict[str, Any]:
    try:
        if operation not in READS | CHANGES:
            raise AnnouncementError("unknown_operation", f"Unknown operation {operation}.")
        allowed = {"admin"} if operation in CHANGES else {"admin", "editor", OPERATOR}
        if not allowed.intersection(groups):
            raise AnnouncementError("forbidden", "Your role cannot do this.")
        if not person_credential and turns_announcements_on(operation, payload, settings):
            raise AnnouncementError("person_only", "Only a person signed in to the console can turn announcements On. This credential is not one. Nothing was saved.")
        if operation == "announcementsSaveSettings":
            proposed = payload.get("settings") or {}
            current = settings.read()
            if proposed.get("requireNativeImage", current.get("requireNativeImage", False)) is True:
                if not native_image_upload_supported():
                    raise AnnouncementError("native_image_unsupported", "The installed Caducus release cannot attach required native cover images yet. No post was sent.")
                granted = set((accounts.status() or {}).get("scopes") or ())
                if not has_media_permission(granted):
                    raise AnnouncementError("media_scope_needed", "Reconnect the connected X account and grant it permission to upload media before requiring native cover images. No post was sent.")
            if changes_search_settings(proposed, current):
                if authorize_search_settings is None:
                    raise AnnouncementError("person_only", "Only an admin signed in to the newsroom can change X search settings.")
                authorize_search_settings()
        result = _run(operation, payload, actor, accounts, settings, ledger, search_grant_subject=search_grant_subject)
        if "settings" in result:   # who holds the command-line grant is the server's: it is never sent out
            result["settings"] = {key: value for key, value in result["settings"].items() if key != opportunity_search.GRANT_SUBJECT}
        return {"ok": True, **result}
    except KeyError as error:
        return {"ok": False, "error": "missing_field", "message": f"The request is missing {error.args[0]}."}
    except AnnouncementError as error:
        return {"ok": False, "error": error.code, "message": error.message}


def _run(operation: str, payload: dict[str, Any], actor: str, accounts: XAccounts, settings: AnnouncementSettings, ledger: Callable[[], Any] | None = None,
         *, search_grant_subject: str | None = None) -> dict[str, Any]:
    status = accounts.status
    table: dict[str, Callable[[], dict[str, Any]]] = {
        "announcementsSettings": lambda: {"settings": settings.read()},
        "announcementsXStatus": lambda: {"status": status()},
        "announcementsXUsage": lambda: {"usage": accounts.usage()},
        "announcementsXSpend": lambda: {"spent": _spent(ledger, payload["accountId"], payload["cycleStart"])},
        "announcementsSaveSettings": lambda: {"settings": settings.save(payload["settings"], status()["connection"], search_grant_subject=search_grant_subject)},
        "announcementsPause": lambda: {"settings": settings.manual_pause(bool(payload["paused"]), actor, payload.get("reason"))},
        "announcementsXSaveApp": lambda: {"status": accounts.save_app(payload["clientId"], payload["clientSecret"], actor)},
        "announcementsXBegin": lambda: accounts.begin(payload["redirectUri"],
            reference_reads=payload.get("referenceReads") is True,
            media_write=payload.get("mediaWrite") is True),
        "announcementsXComplete": lambda: {"status": accounts.complete(payload["code"], payload["state"], payload["redirectUri"], actor)},
        "announcementsXDisconnect": lambda: {"status": accounts.disconnect(actor), "settings": settings.read()},
    }
    return table[operation]()


def _spent(ledger: Callable[[], Any] | None, account_id: str, cycle_start: str) -> str | None:
    """What the account has spent on X in the cycle that starts on ``cycle_start``, from the spend ledger (the dollars as a decimal string, or None when nothing was charged)."""
    from datetime import date

    from ..spend_ledger import SpendError

    if ledger is None:
        raise AnnouncementError("not_configured", "This site's function has no spend ledger.")
    try:
        return ledger().spent(str(account_id), date.fromisoformat(str(cycle_start)))
    except (SpendError, ValueError) as error:
        raise AnnouncementError("spend_unreadable", str(error)) from error
