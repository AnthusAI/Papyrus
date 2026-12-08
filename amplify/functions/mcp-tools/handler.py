"""Private site-tools invocation; only the CMS may invoke this function.

The CMS passes a principal already verified by its authentication service. The
function's invoke policy must not allow browser, guest, or general staff callers.
No principal, token, tenant or function name is read from tool arguments.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient
from papyrus_content.mcp_tools import UNIFIED_TOOLS, Principal, ReaderSteeringInvoke, StaffReads, ToolError, ToolForbidden, call_tool, list_tools
from papyrus_content.navigation_commands import server_site_names, site_entry_for_server
from papyrus_content.operator_errors import GraphQLRequestError
from papyrus_content.search_document.store import reader_from_environment
from papyrus_content.staff_groups import claim_groups, id_token_claims

#: The tools served from the search document (PPY-388a28); offered only where the site has the document's bucket.
DISCOVERY_TOOLS = frozenset({"stories_list", "stories_search", "references_list", "references_search"})


def id_token_groups(token: str) -> frozenset[str]:
    """The ``cognito:groups`` of the caller's ID token. The CMS verified the token before it reached this function, and only the site's compute role can
    invoke it, so the claims are read, not checked again. A token that is not a token has no groups."""
    return frozenset(claim_groups(id_token_claims(token).get("cognito:groups")))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class UserPoolClient(PapyrusGraphQLAuthoringClient):
    """One user-pool request per operation, with no credential or retry fallback."""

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
        try:
            with urllib.request.build_opener(_NoRedirect()).open(request, timeout=self.timeout_seconds) as response:
                result = json.load(response)
        except (urllib.error.URLError, ValueError, TimeoutError, OSError) as error:
            raise GraphQLRequestError("The site API request failed.") from error
        if result.get("errors"):
            messages = "; ".join(str(e.get("message") or "Site API error") for e in result["errors"])
            raise GraphQLRequestError(messages)
        if not isinstance(result.get("data"), dict):
            raise GraphQLRequestError("The site API returned no data.")
        return result["data"]


def _failure(code: str, message: str, *, unified: bool = False, usage: str = "") -> dict:
    if unified:
        envelope = {"ok": False, "error": {"code": code, "message": message, "usage": usage}}
        return {"isError": True, "content": [{"type": "text", "text": json.dumps(envelope)}], "structuredContent": envelope}
    return {"isError": True, "content": [{"type": "text", "text": message}],
            "structuredContent": {"code": code, "message": message}}


def usage(error: BaseException) -> str:
    """The command's usage line, attached by call_unified_tool to a failure that came from the site."""
    return getattr(error, "papyrus_usage", "")


def handler(event: dict, context: Any) -> dict:
    unified = isinstance(event, dict) and event.get("name") in UNIFIED_TOOLS
    try:
        if not isinstance(event, dict) or set(event) - {"operation", "principal", "name", "arguments"}:
            return _failure("invalid_request", "The request is malformed.")
        raw = event.get("principal")
        if not isinstance(raw, dict):
            return _failure("unauthorized", "A verified site identity is required.")
        kind = raw.get("kind")
        staff, reader = None, None
        if kind == "staff" and isinstance(raw.get("subject"), str) and raw["subject"] and isinstance(raw.get("idToken"), str) and raw["idToken"]:
            if set(raw) - {"kind", "subject", "idToken", "expiresAt"}:
                return _failure("invalid_request", "The identity is malformed.")
            principal = Principal("staff", raw["subject"], is_agent=True)
            endpoint = os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT", "")
            tenant = os.environ.get("PAPYRUS_TENANT_ID", "").strip() or None
            single_publication = os.environ.get("PAPYRUS_SINGLE_PUBLICATION_BACKEND") == "true"
            staff = StaffReads(UserPoolClient(endpoint, raw["idToken"], tenant), single_publication=single_publication)
            available = set(staff.available_tools)
            if tenant or os.environ.get("PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED") != "true":
                available.discard("stories_request-publish")
            if os.environ.get("PAPYRUS_MCP_STORY_DRAFT_ENABLED") != "true":
                available.discard("stories_save-draft")
            reference_decisions = os.environ.get("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT") == "true"
            if tenant:
                # A tenant-scoped backend offers the Reference tools (read, decide, rate) only when it declares one publication, and decisions also
                # need the switch (PPY-427b05, PPY-f02343). Nothing else that has no tenant key is offered.
                reference_decisions = reference_decisions and single_publication
                available -= {"references_show", "references_search", "references_list", "references_decide", "references_set-stars", "references_concept-get", "references_concept-search", "stories_evidence", "assignments_list", "assignments_show", "reviews_list", "reviews_show", "reviews_answer"}
                if single_publication:
                    available |= {"references_show", "references_search", "references_list"}
            if not reference_decisions:
                available -= {"references_decide", "references_set-stars"}
            elif tenant:
                available |= {"references_decide", "references_set-stars"}
            # --- references and knowledge (PPY-617c64, PPY-08bb30): knowledge and Reference-text rows carry no tenant key, and the Reference writes follow the decision switch ---
            knowledge_tools = {"knowledge_proposals-list", "knowledge_proposals-show", "knowledge_proposals-approve", "knowledge_proposals-reject", "knowledge_concepts-related",
                               "knowledge_concepts-adopt", "knowledge_sections-list", "knowledge_sections-show", "knowledge_sections-create", "knowledge_relations-list"}
            reference_writes = {"references_add", "references_clear-stars", "references_set-section", "references_link-concept", "references_unlink-concept", "references_link-reference"}
            available.discard("knowledge_concepts-merge")   # merging Concepts moves rows the editor's session cannot: it is a command-line operator action
            if tenant:
                available -= knowledge_tools | {"references_read-text"} | reference_writes
                if single_publication:
                    available |= {"references_read-text"}
            if not reference_decisions:
                available -= reference_writes
            elif tenant:
                available |= reference_writes
            # --- end references and knowledge ---
            # --- ranked discovery (PPY-388a28): the four tools read the site's search document; a site without its bucket offers none of them ---
            if not os.environ.get("PAPYRUS_SEARCH_DOCUMENT_BUCKET", "").strip():
                available -= DISCOVERY_TOOLS
            staff.groups = id_token_groups(raw["idToken"])
            staff.search_store = reader_from_environment()
            # --- end ranked discovery ---
            # --- PPY-50ce3b: the automation and distribution commands this function cannot serve ---
            # The pauses are read from S3 through the signed-in identity pool, and a Story's draft post needs the site's origin and a model key; neither is in this function.
            available -= {"procedures_list-pauses", "announcements_preview"}
            if tenant:
                available.discard("assignments_create")   # an Assignment has no tenant ownership key
            # --- end PPY-50ce3b ---
            # --- stories group (PPY-617c64, PPY-802c06): References and Concepts carry no tenant key, so a tenant-scoped backend does not link or unlink them ---
            if tenant:
                available -= {"stories_link-reference", "stories_unlink-reference", "stories_link-concept", "stories_unlink-concept"}
            # --- end stories group ---
            staff.available_tools = frozenset(available)
            staff.unified_tools = os.environ.get("PAPYRUS_MCP_UNIFIED_TOOLS") == "true"
            # --- images, figures, guidelines and system (PPY-9ee137, PPY-7f1d9e): who the site's admin is, and which of those commands this site can run ---
            from papyrus_content.staff_groups import is_site_admin
            from papyrus_content.staff_system import SYSTEM_TOOLS, configured_system_commands
            from papyrus_content.staff_visuals import HOSTED_UNAVAILABLE_TOOLS, VISUAL_TOOLS

            staff.site_admin = is_site_admin(id_token_claims(raw["idToken"]), tenant)
            available -= HOSTED_UNAVAILABLE_TOOLS
            if tenant and not single_publication:
                available -= VISUAL_TOOLS   # guideline and candidate rows need a one-publication backend
            available -= SYSTEM_TOOLS - configured_system_commands(os.environ)
            staff.available_tools = frozenset(available)
            # --- end images, figures, guidelines and system ---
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
            return {"tools": list_tools(principal, staff=staff, reader=reader)}
        if event.get("operation") != "call" or not isinstance(event.get("name"), str) or not isinstance(event.get("arguments"), dict):
            return _failure("invalid_request", "The request is malformed.")
        result = call_tool(principal, event["name"], event["arguments"], staff=staff, reader=reader)
        if result.get("ok") is False or (kind == "reader" and result.get("statusCode", 500) >= 400):
            return {"isError": True, "content": [{"type": "text", "text": json.dumps(result, default=str)}], "structuredContent": result}
        return {"content": [{"type": "text", "text": json.dumps(result, default=str)}], "structuredContent": result}
    except ToolForbidden as error:
        return _failure("forbidden", str(error), unified=unified, usage=usage(error))
    except PermissionError as error:
        return _failure("forbidden", "This identity cannot use that tool.", unified=unified, usage=usage(error))
    except ToolError as error:
        # The message was written in mcp_tools for an agent to read (it names the field or the record), never taken from a library or the site API.
        return _failure(error.code, error.message, unified=unified, usage=usage(error))
    except ValueError as error:
        if "stale_revision" in str(error) or "stale_version" in str(error):
            return _failure("stale_revision", "The record changed. Refresh the card and try again.", unified=unified, usage=usage(error))
        # Any other ValueError comes from code that does not promise its text is safe to show, so it is not echoed.
        return _failure("invalid_request", "The request could not be accepted. Run the command with --help." if unified else "The request could not be accepted. Check the tool's arguments against its input schema.", unified=unified, usage=usage(error))
    except GraphQLRequestError as error:
        if "stale_revision" in str(error) or "stale_version" in str(error):
            return _failure("stale_revision", "The record changed. Refresh the card and try again.", unified=unified, usage=usage(error))
        return _failure("site_error", "The site could not complete the request.", unified=unified, usage=usage(error))
    except Exception as error:
        return _failure("site_error", "The site could not complete the request.", unified=unified, usage=usage(error))
