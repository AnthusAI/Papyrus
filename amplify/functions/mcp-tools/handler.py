"""Private site-tools invocation; only the CMS may invoke this function.

The CMS passes a principal already verified by its authentication service. The
function's invoke policy must not allow browser, guest, or general staff callers.
No principal, token, tenant or function name is read from tool arguments.
"""
from __future__ import annotations

import json
import os
import re
import time
from contextlib import nullcontext
import urllib.error
import urllib.request
from typing import Any

from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient
from papyrus_content.command_runner import Principal, StaffReads, ToolError, ToolForbidden
from papyrus_content.mcp_tools import UNIFIED_TOOLS, ReaderSteeringInvoke, call_tool, list_tools
from papyrus_content.hosted_commands import hosted_commands
from papyrus_content.navigation_commands import server_site_names, site_entry_for_server
from papyrus_content.operator_errors import GraphQLRequestError, GraphQLTimeoutError
from papyrus_content.search_document.store import reader_from_environment
from papyrus_content.images.round_wake import queue_from_environment
from papyrus_content.staff_visuals import IMAGE_ROUND_COMMANDS
from papyrus_content.staff_groups import claim_groups, id_token_claims, is_site_admin
from papyrus_content.tenancy import is_shared_stack
from papyrus_content.tenant_context import TenantContext, TenantContextRefusal, acting_for, build_tenant_context

def id_token_groups(token: str) -> frozenset[str]:
    """The ``cognito:groups`` of the caller's ID token. The CMS verified the token before it reached this function, and only the site's compute role can
    invoke it, so the claims are read, not checked again. A token that is not a token has no groups."""
    return frozenset(claim_groups(id_token_claims(token).get("cognito:groups")))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


#: What is kept of the function's own time limit to word an answer after the site did not give one (PPY-52a02a).
ANSWER_SECONDS = 2.0
TIMEOUT_MESSAGE = "The site did not answer in time. Repeat a read; before repeating a change, read the record again, because the change may have been made."


class UserPoolClient(PapyrusGraphQLAuthoringClient):
    """One user-pool request per operation, with no credential or retry fallback. ``deadline`` (a monotonic time) is when the call must stop waiting for the site: a
    function that is still waiting when its own limit ends is cut off, and the caller gets a bare "Internal error" with nothing to act on."""

    deadline: float | None = None
    person_session = True   # holds a person's own token: Delivery writes go through the announcements write door (PPY-fd1430)

    def __init__(self, endpoint: str, token: str, tenant: str | None):
        if not endpoint or not token:
            raise ValueError("Site endpoint and user identity are required.")
        super().__init__(endpoint=endpoint, header_factory=lambda _: {
            "content-type": "application/json", "Authorization": token,
        }, tenant_id=tenant, site_tenant=False)
        # The site's configured tenant is authoritative even when empty.
        self.tenant_id = tenant

    def graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._send_graphql(query, variables)

    def _send_graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = json.dumps({"query": query, "variables": variables or {}}).encode()
        request = urllib.request.Request(self.endpoint, data=payload, headers=self._request_headers(payload), method="POST")
        seconds = self.timeout_seconds if self.deadline is None else min(self.timeout_seconds, self.deadline - time.monotonic())
        if seconds <= 0:
            raise GraphQLTimeoutError(TIMEOUT_MESSAGE)
        try:
            with urllib.request.build_opener(_NoRedirect()).open(request, timeout=seconds) as response:
                result = json.load(response)
        except TimeoutError as error:
            raise GraphQLTimeoutError(TIMEOUT_MESSAGE) from error
        except (urllib.error.URLError, ValueError, OSError) as error:
            if isinstance(getattr(error, "reason", None), TimeoutError):
                raise GraphQLTimeoutError(TIMEOUT_MESSAGE) from error
            raise GraphQLRequestError("The site API request failed.") from error
        if result.get("errors"):
            messages = "; ".join(str(e.get("message") or "Site API error") for e in result["errors"])
            raise GraphQLRequestError(messages)
        if not isinstance(result.get("data"), dict):
            raise GraphQLRequestError("The site API returned no data.")
        return result["data"]


def _failure(code: str, message: str, *, unified: bool = False, usage: str = "", hints: list | None = None) -> dict:
    if unified:
        envelope = {"ok": False, "error": {"code": code, "message": message, "usage": usage}, **({"hints": hints} if hints else {})}
        return {"isError": True, "content": [{"type": "text", "text": json.dumps(envelope)}], "structuredContent": envelope}
    return {"isError": True, "content": [{"type": "text", "text": message}],
            "structuredContent": {"code": code, "message": message}}


def _log_site_error(error: BaseException) -> None:
    """The cause of a site_error goes to the function's log, never to the caller. Without it a missing grant looks the same as any other failure (``announcements lists show`` failed on the hosted tools for days, unexplained)."""
    import traceback

    print(json.dumps({"siteError": type(error).__name__, "detail": str(error)[:500], "trace": traceback.format_exc()[-1500:]}))


_STALE_DETAIL = re.compile(r"stale_(?:version|revision): (Expected [^\n\"]*)")
_STALE_FALLBACK = "The record changed since you read it. Read it again (papyrus <noun> show <id>) and retry with the version id or revision it shows."


def _stale_message(error: BaseException) -> str:
    """The expected and actual version and the command to read again, when the site's own refusal carries them; otherwise a message an agent can act on."""
    found = _STALE_DETAIL.search(str(error))
    return found.group(1) if found else _STALE_FALLBACK


def answer_deadline(context: Any) -> float | None:
    """When a call must stop waiting for the site so there is time left to say so; None where the host gives no limit (a test, a local run)."""
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    return time.monotonic() + remaining() / 1000 - ANSWER_SECONDS if callable(remaining) else None


def usage(error: BaseException) -> str:
    """The command's usage line, attached by call_unified_tool to a failure that came from the site."""
    return getattr(error, "papyrus_usage", "")


def shared_stack_tenant(id_token: str) -> TenantContext | None:
    """The tenant a staff call acts for on a shared stack: the one its session's tenant claims name (docs/multi-tenancy.md), never the environment or the
    arguments. A session with no tenant claim, or claims naming two tenants, is refused. None on a dedicated stack, which keeps its fixed tenant."""
    if not is_shared_stack():
        return None
    return build_tenant_context({"claims": id_token_claims(id_token)})


def scope(acting: TenantContext | None):
    """Runs the call for its tenant on a shared stack, so everything below it (the search document, a deleted Story's removal) reads ``current_tenant_context``."""
    return acting_for(acting) if acting is not None else nullcontext()


def handler(event: dict, context: Any) -> dict:
    unified = isinstance(event, dict) and event.get("name") in UNIFIED_TOOLS
    try:
        if not isinstance(event, dict) or set(event) - {"operation", "principal", "name", "arguments"}:
            return _failure("invalid_request", "The request is malformed.")
        raw = event.get("principal")
        if not isinstance(raw, dict):
            return _failure("unauthorized", "A verified site identity is required.")
        kind = raw.get("kind")
        staff, reader, acting = None, None, None
        if kind == "staff" and isinstance(raw.get("subject"), str) and raw["subject"] and isinstance(raw.get("idToken"), str) and raw["idToken"]:
            if set(raw) - {"kind", "subject", "idToken", "expiresAt"}:
                return _failure("invalid_request", "The identity is malformed.")
            principal = Principal("staff", raw["subject"], is_agent=True)
            endpoint = os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT", "")
            acting = shared_stack_tenant(raw["idToken"])
            if acting is None:
                tenant = os.environ.get("PAPYRUS_TENANT_ID", "").strip() or None
                single_publication = os.environ.get("PAPYRUS_SINGLE_PUBLICATION_BACKEND") == "true"
            else:   # a shared stack serves several publications and never declares one
                tenant, single_publication = acting.tenant_id, False
            client = UserPoolClient(endpoint, raw["idToken"], tenant)
            deadline = answer_deadline(context)
            if deadline is not None:
                client.deadline = deadline
            staff = StaffReads(client, single_publication=single_publication)
            staff.available_commands = hosted_commands(os.environ, tenant=tenant, single_publication=single_publication)
            if IMAGE_ROUND_COMMANDS <= staff.available_commands:   # `images generate`: the round is recorded here and made by the site's background runner (images/round_wake.py)
                staff.image_rounds = queue_from_environment(os.environ)
            # A shared stack's roles are the session's tenant claims (Cognito groups give nothing there); a dedicated stack keeps its groups.
            staff.groups = id_token_groups(raw["idToken"]) if acting is None else frozenset(acting.roles)
            with scope(acting):
                staff.search_store = reader_from_environment()   # on a shared stack, the document of the session's tenant and no other
            staff.search_document_not_wired = staff.search_store is None
            # Who the site's admin is: the system reads need it.
            staff.site_admin = is_site_admin(id_token_claims(raw["idToken"]), tenant)
            # --- CLI front end (PPY-6326a5 slice): the one site this server serves, for `sites list` and the names --site may use (its id and host) ---
            entry = site_entry_for_server(os.environ, raw["idToken"], tenant)
            staff.sites = (entry,)
            staff.site_names = server_site_names(entry, os.environ)
        elif kind == "reader" and isinstance(raw.get("siteSubject"), str) and re.fullmatch(r"ss1_[A-Za-z0-9_-]{43}", raw["siteSubject"]):
            if set(raw) - {"kind", "siteSubject", "expiresAt"}:
                return _failure("invalid_request", "The identity is malformed.")
            principal = Principal("reader", raw["siteSubject"], site_subject=raw["siteSubject"])
            function_name = os.environ.get("PAPYRUS_READER_STEERING_FUNCTION", "").strip()
            publication = os.environ.get("PAPYRUS_PUBLICATION_ID", "").strip()
            if function_name and publication:
                import boto3
                reader = ReaderSteeringInvoke(boto3.client("lambda"), function_name, publication)
        else:
            return _failure("unauthorized", "A verified site identity is required.")
        if event.get("operation") == "list" and set(event) <= {"operation", "principal"}:
            with scope(acting):
                return {"tools": list_tools(principal, staff=staff, reader=reader)}
        if event.get("operation") != "call" or not isinstance(event.get("name"), str) or not isinstance(event.get("arguments"), dict):
            return _failure("invalid_request", "The request is malformed.")
        meta: dict = {}
        with scope(acting):
            result = call_tool(principal, event["name"], event["arguments"], staff=staff, reader=reader, meta=meta)
        extra = {"_meta": meta} if meta else {}
        if result.get("ok") is False or (kind == "reader" and result.get("statusCode", 500) >= 400):
            return {"isError": True, "content": [{"type": "text", "text": json.dumps(result, default=str)}], "structuredContent": result, **extra}
        return {"content": [{"type": "text", "text": json.dumps(result, default=str)}], "structuredContent": result, **extra}
    except ToolForbidden as error:
        return _failure("forbidden", str(error), unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
    except TenantContextRefusal:
        return _failure("forbidden", "This session acts for no publication on this site.", unified=unified)
    except PermissionError as error:
        return _failure("forbidden", "This identity cannot use that tool.", unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
    except ToolError as error:
        # The message was written in mcp_tools for an agent to read (it names the field or the record), never taken from a library or the site API.
        return _failure(error.code, error.message, unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
    except ValueError as error:
        if "stale_revision" in str(error) or "stale_version" in str(error):
            return _failure("stale_revision", _stale_message(error), unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
        # Any other ValueError comes from code that does not promise its text is safe to show, so it is not echoed.
        return _failure("invalid_request", "The request could not be accepted. Run the command with --help." if unified else "The request could not be accepted. Check the tool's arguments against its input schema.", unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
    except GraphQLTimeoutError as error:
        _log_site_error(error)
        return _failure("site_timeout", TIMEOUT_MESSAGE, unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
    except GraphQLRequestError as error:
        if "stale_revision" in str(error) or "stale_version" in str(error):
            return _failure("stale_revision", _stale_message(error), unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
        _log_site_error(error)
        return _failure("site_error", "The site could not complete the request.", unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
    except Exception as error:
        _log_site_error(error)
        return _failure("site_error", "The site could not complete the request.", unified=unified, usage=usage(error), hints=getattr(error, "papyrus_hints", None))
