"""Contract checks for the private CMS-to-site-tools boundary."""
from features_backend.fixtures.tool_session import connection_arguments
import os
import importlib.util
from pathlib import Path

from papyrus_content.command_registry import PARITY
from papyrus_content.hosted_commands import moved_reference_writes

MOVED_PARITY_WORDS = tuple(PARITY.declarations)

spec = importlib.util.spec_from_file_location("mcp_tools_handler", Path(__file__).with_name("handler.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_user_pool_client_uses_only_supplied_token(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, *args): return b'{"data":{"result":true}}'
    seen = []
    def urlopen(request, timeout):
        seen.append(request)
        return Response()
    class Opener:
        open = staticmethod(urlopen)
    monkeypatch.setattr(module.urllib.request, "build_opener", lambda *_: Opener())
    client = module.UserPoolClient("https://example.org/graphql", "verified-id-token", None)
    assert client.graphql("query { result }") == {"result": True}
    assert seen[0].get_header("Authorization") == "verified-id-token"
    assert len(seen) == 1


def test_public_arguments_cannot_choose_identity_or_tenant(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    event = {"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"},
             "name": "papyrus", "arguments": connection_arguments({"command": "stories show story", "tenant": "other", "role": "admin"})}
    result = module.handler(event, None)
    assert result["isError"] and result["structuredContent"]["error"]["code"] == "invalid_request"
    assert "Unknown input" in result["structuredContent"]["error"]["message"]


def test_missing_id_token_never_uses_access_or_iam():
    result = module.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "accessToken": "token"}}, None)
    assert result["structuredContent"]["code"] == "unauthorized"


def test_missing_reader_plugin_exposes_no_reader_actions(monkeypatch):
    monkeypatch.delenv("PAPYRUS_READER_STEERING_FUNCTION", raising=False)
    result = module.handler({"operation": "list", "principal": {"kind": "reader", "siteSubject": "ss1_" + "a" * 43}}, None)
    assert result == {"tools": []}


def test_reader_cannot_forge_staff_role():
    result = module.handler({"operation": "list", "principal": {"kind": "reader", "siteSubject": "ss1_" + "a" * 43, "role": "admin"}}, None)
    assert result["structuredContent"]["code"] == "invalid_request"


def test_stale_revision_is_a_stable_tool_error(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    def conflict(*args, **kwargs):
        raise module.GraphQLRequestError("stale_revision: changed")
    monkeypatch.setattr(module, "call_tool", conflict)
    result = module.handler({"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"},
                             "name": "papyrus_write", "arguments": connection_arguments({"command": "references approve r --version-id v --revision t"})}, None)
    assert result["isError"] and result["structuredContent"]["error"]["code"] == "stale_revision"


def test_graphql_redirect_is_never_followed():
    assert module._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://other.example") is None


def test_reader_identity_requires_verified_subject_format():
    result = module.handler({"operation": "list", "principal": {"kind": "reader", "siteSubject": "forged"}}, None)
    assert result["structuredContent"]["code"] == "unauthorized"


def test_shared_backend_hides_unscoped_models(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    names = _available(monkeypatch, tenant="account-one")
    assert "stories show" in names
    assert not names.intersection({"references show", "stories evidence list", "knowledge concepts show", "assignments show", "reviews show"})


def test_story_save_discovery_requires_deployment_opt_in(monkeypatch):
    monkeypatch.delenv("PAPYRUS_MCP_STORY_DRAFT_ENABLED", raising=False)
    assert "stories save-revision" not in _available(monkeypatch)
    monkeypatch.setenv("PAPYRUS_MCP_STORY_DRAFT_ENABLED", "true")
    assert "stories save-revision" in _available(monkeypatch)


def test_save_result_preserves_post_save_check_status(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_MCP_STORY_DRAFT_ENABLED", "true")
    def saved(*args, **kwargs):
        return {"ok": True, "item": {"id": "story-v2"}, "editorialCheck": {"notChecked": "Check unavailable"}}
    monkeypatch.setattr(module, "call_tool", saved)
    result = module.handler({"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"},
                             "name": "papyrus_write", "arguments": connection_arguments({"command": "stories save-revision s --version-id v --reason r", "body": "x"})}, None)
    assert result["structuredContent"]["editorialCheck"]["notChecked"] == "Check unavailable"
    assert result["structuredContent"]["item"]["id"] == "story-v2"


def test_publish_request_needs_deployed_capability_and_unscoped_backend(monkeypatch):
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    monkeypatch.delenv("PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED", raising=False)
    assert "stories request-publish" not in _available(monkeypatch)
    monkeypatch.setenv("PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED", "true")
    assert "stories request-publish" in _available(monkeypatch)
    assert "stories publish" in _available(monkeypatch)   # the grammar's own gated publish verb is not the request
    assert "stories request-publish" not in _available(monkeypatch, tenant="tenant-one")


REFERENCE_COMMANDS = {"references show", "references search", "references list", "references approve", "references reject", "references set-rating"}


def _tenant_tools(monkeypatch, *, decisions, declared):
    monkeypatch.setenv("PAPYRUS_SEARCH_DOCUMENT_BUCKET", "bucket")   # the search commands are offered only on a site that has the document
    return _available(monkeypatch, tenant="account-one", decisions=decisions, declared=declared)


def test_tenant_backend_that_declares_one_publication_offers_the_reference_and_unkeyed_commands(monkeypatch):
    names = _tenant_tools(monkeypatch, decisions=True, declared=True)
    assert REFERENCE_COMMANDS <= names
    reference_words = {"references show", "references search", "references list", "references approve", "references reject", "references set-rating",
                       "references create", "references clear-rating", "references set-section", "references concepts link", "references concepts unlink", "references related link", "references text show", "references attach-pdf", "references uploads create"}
    assert not {name for name in names if name.startswith("references ")} - reference_words - set(MOVED_PARITY_WORDS)
    assert {"assignments list", "assignments show", "reviews list", "reviews show", "reviews answer", "knowledge concepts show", "knowledge concepts search", "stories evidence list"} <= names
    undeclared = _tenant_tools(monkeypatch, decisions=True, declared=False)
    assert not undeclared & {"assignments list", "assignments show", "reviews list", "reviews show", "reviews answer", "knowledge concepts show", "knowledge concepts search", "stories evidence list"}


def test_tenant_backend_that_declares_one_publication_without_the_switch_offers_reference_reads_only(monkeypatch):
    names = {name for name in _tenant_tools(monkeypatch, decisions=False, declared=True) if name.startswith("references ")}
    assert names - set(MOVED_PARITY_WORDS) == {"references show", "references search", "references list", "references text show"}
    assert not names & moved_reference_writes()


def test_tenant_backend_without_the_declaration_offers_no_reference_command(monkeypatch):
    for decisions in (True, False):
        assert not {name for name in _tenant_tools(monkeypatch, decisions=decisions, declared=False) if name.startswith("references ")}


def test_declaration_must_be_exactly_true(monkeypatch):
    monkeypatch.setenv("PAPYRUS_SINGLE_PUBLICATION_BACKEND", "True")
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    monkeypatch.setenv("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "true")
    seen = []
    monkeypatch.setattr(module, "list_tools", lambda principal, staff=None, reader=None: seen.append(staff) or [])
    module.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}, None)
    assert not {"references approve", "references reject"} & seen[0].available_commands


# --- references and knowledge (PPY-617c64, PPY-08bb30): the commands only the grammar reaches ---

KNOWLEDGE_COMMANDS = {"knowledge proposals list", "knowledge proposals show", "knowledge proposals approve", "knowledge proposals reject", "knowledge related list",
                      "knowledge concepts adopt", "knowledge sections list", "knowledge sections show", "knowledge sections create", "knowledge relations list",
                      "knowledge sections update", "knowledge sections list-concepts", "knowledge sections link-concept", "knowledge sections unlink-concept"}
REFERENCE_WRITES = {"references create", "references clear-rating", "references set-section", "references concepts link", "references concepts unlink"}


def _available(monkeypatch, *, tenant=None, decisions=False, declared=False):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    for name, value in (("PAPYRUS_TENANT_ID", tenant), ("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "true" if decisions else None), ("PAPYRUS_SINGLE_PUBLICATION_BACKEND", "true" if declared else None)):
        monkeypatch.setenv(name, value) if value else monkeypatch.delenv(name, raising=False)
    seen = []
    monkeypatch.setattr(module, "list_tools", lambda principal, staff=None, reader=None: seen.append(staff) or [])
    module.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}, None)
    return set(seen[0].available_commands)


def test_knowledge_tools_are_withheld_on_a_tenant_backend_unless_it_declares_one_publication(monkeypatch):
    assert KNOWLEDGE_COMMANDS <= _available(monkeypatch)
    for decisions, declared in ((False, False), (True, False)):
        names = _available(monkeypatch, tenant="account-one", decisions=decisions, declared=declared)
        assert not names & KNOWLEDGE_COMMANDS, (decisions, declared)
    for decisions in (False, True):
        assert KNOWLEDGE_COMMANDS <= _available(monkeypatch, tenant="account-one", decisions=decisions, declared=True)
    assert "references text show" not in _available(monkeypatch, tenant="account-one", decisions=True, declared=False)
    assert "references text show" in _available(monkeypatch, tenant="account-one", decisions=False, declared=True)


def test_reference_curation_writes_follow_the_reference_decision_switch(monkeypatch):
    assert not REFERENCE_WRITES & _available(monkeypatch)                      # the switch is off: no write
    assert REFERENCE_WRITES <= _available(monkeypatch, decisions=True)
    assert not REFERENCE_WRITES & _available(monkeypatch, tenant="account-one", decisions=True, declared=False)
    assert REFERENCE_WRITES <= _available(monkeypatch, tenant="account-one", decisions=True, declared=True)
    assert not REFERENCE_WRITES & _available(monkeypatch, tenant="account-one", decisions=False, declared=True)


def test_merge_and_change_kind_are_offered_to_a_signed_in_editor(monkeypatch):
    # A merge or a kind change runs on a signed-in editor's session (a person's, or an agent's in it): the site's function checks the editor and does the write.
    for tenant, decisions, declared in ((None, False, False), (None, True, False), ("account-one", True, True)):
        offered = _available(monkeypatch, tenant=tenant, decisions=decisions, declared=declared)
        assert {"knowledge concepts merge", "knowledge concepts change-kind"} <= offered


def _failure_of(monkeypatch, error):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    def raises(*args, **kwargs):
        raise error
    monkeypatch.setattr(module, "call_tool", raises)
    result = module.handler({"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}, "name": "papyrus", "arguments": connection_arguments({"command": "stories show x"})}, None)
    assert result["isError"]
    return {key: value for key, value in result["structuredContent"]["error"].items() if key != "usage"}


def test_errors_carry_distinct_safe_codes_and_messages(monkeypatch):
    from papyrus_content.command_runner import InvalidArgument, NotFound, StaleRevision, ToolForbidden

    assert _failure_of(monkeypatch, NotFound("Story 'x' was not found.")) == {"code": "not_found", "message": "Story 'x' was not found."}
    assert _failure_of(monkeypatch, InvalidArgument("Invalid argument: limit (a whole number from 1 to 100).", field="limit"))["code"] == "invalid_argument"
    stale = _failure_of(monkeypatch, StaleRevision("The Story changed."))
    assert stale["code"] == "stale_revision" and stale["message"] == "The Story changed."
    assert _failure_of(monkeypatch, ToolForbidden("Reviews lack a tenant ownership key."))["code"] == "forbidden"
    assert _failure_of(monkeypatch, PermissionError("internal path detail"))["message"] == "This identity cannot use that tool."


def test_an_unvetted_error_text_is_never_echoed(monkeypatch):
    leaked = _failure_of(monkeypatch, ValueError("arn:aws:iam::123456789012:role/secret failed\nTraceback (most recent call last)"))
    assert leaked["code"] == "invalid_request"
    assert "arn:" not in leaked["message"] and "Traceback" not in leaked["message"]
    assert _failure_of(monkeypatch, RuntimeError("token=abc"))["message"] == "The site could not complete the request."


# --- the papyrus and papyrus_write tools (PPY-b46a52) -------------------------------------------------------------------------------------------------

STAFF_EVENT = {"kind": "staff", "subject": "editor", "idToken": "token"}


def unified_call(name, **arguments):
    return module.handler({"operation": "call", "principal": STAFF_EVENT, "name": name, "arguments": connection_arguments(arguments)}, None)


def listed(monkeypatch=None):
    return [tool["name"] for tool in module.handler({"operation": "list", "principal": STAFF_EVENT}, None)["tools"]]


def test_staff_list_is_papyrus_and_papyrus_write_with_no_flag(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    assert listed() == ["papyrus", "papyrus_write"]
    on = unified_call("papyrus", command="help")
    assert "isError" not in on and on["structuredContent"]["ok"] is True
    assert on["structuredContent"]["result"]["text"].startswith("Papyrus: one command per call.")
    assert "_meta" not in on


def test_a_removed_named_tool_is_forbidden_and_names_the_two_tools(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    result = module.handler({"operation": "call", "principal": STAFF_EVENT, "name": "stories_show", "arguments": connection_arguments({"lineageId": "s"})}, None)
    assert result["isError"] and result["structuredContent"]["code"] == "forbidden"
    assert "papyrus and papyrus_write" in result["structuredContent"]["message"]


def test_a_verb_that_names_a_view_returns_the_view_and_its_commands_in_meta(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    monkeypatch.setattr(module.StaffReads, "story_get", lambda self, principal, **arguments: {"story": {"lineageId": "s1"}})
    monkeypatch.setattr(module.StaffReads, "reference_get", lambda self, principal, **arguments: {"reference": {"lineageId": "r1"}})
    for command in ("stories show s1", "references show r1"):
        answer = unified_call("papyrus", command=command)
        offered = answer["_meta"]["papyrus"]["availableCommands"]
        assert answer["_meta"]["papyrus"]["view"] == ("story" if command.startswith("stories") else "reference")
        assert {"stories show", "references show", "reviews list"} <= set(offered) and all(isinstance(word, str) and word for word in offered)
    assert "_meta" not in unified_call("papyrus", command="help")


def test_papyrus_obeys_the_tenant_gating(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    monkeypatch.delenv("PAPYRUS_SINGLE_PUBLICATION_BACKEND", raising=False)
    refused = unified_call("papyrus", command="references search budget")
    assert refused["structuredContent"]["error"]["code"] == "unavailable"
    layer_1 = unified_call("papyrus", command="help")["structuredContent"]["result"]["text"]
    assert "stories" in layer_1 and "references" not in layer_1 and "assignments" not in layer_1


def test_unified_runtime_errors_use_the_envelope_with_the_usage_line(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "true")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)

    def conflict(self, principal, **arguments):
        raise module.GraphQLRequestError("stale_revision: changed")

    monkeypatch.setattr(module.StaffReads, "reference_approve", conflict)
    result = unified_call("papyrus_write", command="references approve r1 --version-id v1 --revision t1")
    assert result["isError"]
    error = result["structuredContent"]["error"]
    assert error["code"] == "stale_revision"
    assert error["usage"].startswith("papyrus references approve <id> --version-id VALUE --revision VALUE")
    assert result["structuredContent"]["ok"] is False
    named = module.handler({"operation": "call", "principal": STAFF_EVENT, "name": "references_decide", "arguments": connection_arguments({})}, None)
    assert set(named["structuredContent"]) == {"code", "message"} and named["structuredContent"]["code"] == "forbidden"


def test_unified_generic_errors_point_at_help(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")

    def broken(self, principal, **arguments):
        raise ValueError("secret detail")

    monkeypatch.setattr(module.StaffReads, "story_get", broken)
    error = unified_call("papyrus", command="stories show s1")["structuredContent"]["error"]
    assert error["code"] == "invalid_request" and error["message"] == "The request could not be accepted. Run the command with --help."
    assert "secret" not in str(error) and error["usage"].startswith("papyrus stories show <id>")


def test_site_entry_and_site_names_come_from_one_source(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_SITE_HOST", "News.Example.")
    monkeypatch.setenv("PAPYRUS_SITE_ID", "news-site")
    monkeypatch.setenv("PAPYRUS_PUBLICATION_NAME", "The News")
    seen = []
    monkeypatch.setattr(module.StaffReads, "sites_list", lambda self, principal: seen.append((self.sites, self.site_names)) or {"sites": [], "count": 0})
    assert unified_call("papyrus", command="sites list")["structuredContent"]["ok"] is True
    sites, names = seen[0]
    assert [(entry.id, entry.name, entry.domain, entry.default) for entry in sites] == [("news.example", "The News", "news.example", True)]
    assert names == {"news.example", "news-site"} == module.server_site_names(sites[0], os.environ)
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "news-one")
    unified_call("papyrus", command="sites list")
    assert seen[1][0][0].id == "news-one" and seen[1][1] == {"news-one", "news.example", "news-site"}


def test_site_names_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_SITE_HOST", "News.Example.")
    monkeypatch.setenv("PAPYRUS_SITE_ID", "news-site")
    assert unified_call("papyrus", command="help", site="news.example")["structuredContent"]["ok"] is True
    assert unified_call("papyrus", command="help --site news-site")["structuredContent"]["ok"] is True
    other = unified_call("papyrus", command="help", site="other.example")["structuredContent"]["error"]
    assert other["code"] == "unknown_site"
    monkeypatch.delenv("PAPYRUS_SITE_HOST")
    monkeypatch.delenv("PAPYRUS_SITE_ID")
    assert unified_call("papyrus", command="help", site="news.example")["structuredContent"]["error"]["message"] == "This server serves one site; omit --site."


# --- ranked discovery (PPY-388a28) ---------------------------------------------------------------------------------------------------------------

def _jwt(claims):
    import base64
    import json

    encode = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
    return f"{encode({'alg': 'none'})}.{encode(claims)}.signature"


def test_discovery_tools_are_offered_without_the_search_document_bucket(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    monkeypatch.delenv("PAPYRUS_SEARCH_DOCUMENT_BUCKET", raising=False)
    assert {"stories list", "stories search", "references list", "references search"} <= _available(monkeypatch)
    for command in ("stories list", "stories search school", "references list", "references search school"):   # offered, and still for an editor or admin (the token here names no group)
        assert unified_call("papyrus", command=command)["structuredContent"]["error"]["code"] == "forbidden"
    monkeypatch.setenv("PAPYRUS_SEARCH_DOCUMENT_BUCKET", "bucket")
    assert {"stories search", "references search"} <= _available(monkeypatch)


def test_groups_come_from_the_id_token(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_SEARCH_DOCUMENT_BUCKET", "bucket")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    assert module.id_token_groups(_jwt({"cognito:groups": ["editor", "reader"]})) == {"editor", "reader"}
    assert module.id_token_groups(_jwt({"cognito:groups": "[admin]"})) == {"admin"}
    assert module.id_token_groups(_jwt({})) == frozenset() and module.id_token_groups("not a token") == frozenset()
    seen = []
    monkeypatch.setattr(module.StaffReads, "story_list", lambda self, principal, **arguments: seen.append(set(self.groups)) or {"stories": []})
    event = {"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": _jwt({"cognito:groups": ["editor"]})}, "name": "papyrus",
             "arguments": connection_arguments({"command": "stories list"})}
    assert module.handler(event, None)["structuredContent"] == {"ok": True, "result": {"stories": []}} and seen == [{"editor"}]


def test_a_caller_without_the_editor_or_admin_group_is_refused(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_SEARCH_DOCUMENT_BUCKET", "bucket")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)

    class Reader:
        def built(self):
            return {"counts": {}}

        def entries(self, kind):
            return []

        def document_updated_at(self, kind):
            return None
    monkeypatch.setattr(module, "reader_from_environment", lambda: Reader())
    monkeypatch.setattr(module.StaffReads, "_reference_scope", lambda self: None)
    import papyrus_content.mcp_discovery as discovery
    monkeypatch.setattr(discovery, "primary_language_of", lambda client: "en")
    event = {"operation": "call", "principal": {"kind": "staff", "subject": "someone", "idToken": _jwt({"cognito:groups": ["reader"]})}, "name": "papyrus",
             "arguments": connection_arguments({"command": "stories list"})}
    answer = module.handler(event, None)
    assert answer["isError"] and answer["structuredContent"]["error"]["code"] == "forbidden" and "editors and admins" in answer["structuredContent"]["error"]["message"]


def test_tenant_gating_covers_references_list(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_SEARCH_DOCUMENT_BUCKET", "bucket")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    monkeypatch.delenv("PAPYRUS_SINGLE_PUBLICATION_BACKEND", raising=False)
    monkeypatch.setattr(module.StaffReads, "reference_list", lambda self, principal, **arguments: {"references": []})
    assert unified_call("papyrus", command="references list")["structuredContent"]["error"]["code"] == "unavailable"
    monkeypatch.setenv("PAPYRUS_SINGLE_PUBLICATION_BACKEND", "true")
    assert unified_call("papyrus", command="references list")["structuredContent"] == {"ok": True, "result": {"references": []}}
# --- automation and distribution commands (PPY-50ce3b) ---

def test_pauses_and_the_runbook_and_a_story_preview_are_offered(monkeypatch):
    """The pauses and the runbook read the agent policy document with this function's own role (PPY-7b05f7); a Story's preview is answered by the site's own announcements read door (it needs the site's origin and a model key, which only the site's functions hold)."""
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    assert unified_call("papyrus", command="announcements preview story-1")["structuredContent"]["error"]["code"] != "unavailable"
    procedures = unified_call("papyrus", command="procedures --help")["structuredContent"]["result"]["text"]
    announcements = unified_call("papyrus", command="announcements --help")["structuredContent"]["result"]["text"]
    assert "runs list" in procedures and "pauses list" in procedures and "runbook show" in procedures
    assert "deliveries preview" in announcements and "scheduled list" in announcements and any(line.strip().startswith("preview ") for line in announcements.splitlines())


def test_the_rating_commands_are_offered(monkeypatch):
    """suggest-rating and confirm-rating read only the hosted publication and the Story, so the function needs no grant for them (PPY-e509d3)."""
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    stories = unified_call("papyrus", command="stories --help")["structuredContent"]["result"]["text"]
    assert "rating suggest" in stories and "rating confirm" in stories
    assert "backfill-reference-links" not in stories
    assert "raise-rating-review" in stories


def test_assignment_create_is_not_offered_on_a_tenant_site(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    assert unified_call("papyrus_write", command="assignments create story-1 --kind research --title Mill")["structuredContent"]["error"]["code"] == "unavailable"
    monkeypatch.delenv("PAPYRUS_TENANT_ID")
    help_text = unified_call("papyrus", command="assignments --help")["structuredContent"]["result"]["text"]
    assert "create" in help_text


# --- images, figures, guidelines and system (PPY-9ee137, PPY-7f1d9e) ------------------------------------------------------------------------------------

def _token(claims):
    import base64
    import json

    part = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")   # noqa: E731
    return f"{part({'alg': 'none'})}.{part(claims)}.signature"


def _unified_with(monkeypatch, claims, command, *, tool="papyrus", **environment):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    for name in ("PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_CMS_AMPLIFY_APP_ID", "PAPYRUS_MONITORING_TABLE_PARAMETER"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    principal = {"kind": "staff", "subject": "someone", "idToken": _token(claims)}
    return module.handler({"operation": "call", "principal": principal, "name": tool, "arguments": connection_arguments({"command": command})}, None)


def test_site_admin_comes_from_the_id_token_groups(monkeypatch):
    seen = []
    monkeypatch.setattr(module.StaffReads, "system_config_show", lambda self, principal: seen.append(self.site_admin) or {"site": {}})
    admin = _unified_with(monkeypatch, {"cognito:groups": ["admin"]}, "system config show")
    assert admin["structuredContent"]["ok"] is True and seen == [True]
    editor = _unified_with(monkeypatch, {"cognito:groups": ["editor"]}, "system config show")
    assert editor["structuredContent"]["error"]["code"] == "forbidden" and "admin group" in editor["structuredContent"]["error"]["message"] and seen == [True]
    other_tenant = _unified_with(monkeypatch, {"cognito:groups": ["admin"], "papyrus_tenant_admin": "elsewhere"}, "system config show", PAPYRUS_TENANT_ID="news")
    assert other_tenant["structuredContent"]["error"]["code"] == "forbidden"
    assert _unified_with(monkeypatch, {"cognito:groups": ["admin"], "papyrus_tenant_admin": "news"}, "system config show", PAPYRUS_TENANT_ID="news")["structuredContent"]["ok"] is True


def test_system_tools_are_offered_only_when_configured(monkeypatch):
    claims = {"cognito:groups": ["admin"]}
    unconfigured = _unified_with(monkeypatch, claims, "system deployments show")
    assert unconfigured["structuredContent"]["error"]["code"] == "unavailable"
    assert _unified_with(monkeypatch, claims, "system costs show")["structuredContent"]["error"]["code"] == "unavailable"
    help_text = _unified_with(monkeypatch, claims, "system --help")["structuredContent"]["result"]["text"]
    assert "config show" in help_text and "corpora show" in help_text and "deployments show" not in help_text and "costs show" not in help_text
    configured = _unified_with(monkeypatch, claims, "system --help", PAPYRUS_CMS_AMPLIFY_APP_ID="app", PAPYRUS_TENANT_ID="news", PAPYRUS_MONITORING_TABLE_PARAMETER="/p")
    assert "deployments show" in configured["structuredContent"]["result"]["text"] and "costs show" in configured["structuredContent"]["result"]["text"]


def test_visual_tools_need_a_single_publication_on_a_tenant_backend(monkeypatch):
    claims = {"cognito:groups": ["editor"]}
    shared = _unified_with(monkeypatch, claims, "guidelines show --kind writing", PAPYRUS_TENANT_ID="account-one")
    assert shared["structuredContent"]["error"]["code"] == "unavailable"
    assert _unified_with(monkeypatch, claims, "images capabilities show", PAPYRUS_TENANT_ID="account-one")["structuredContent"]["error"]["code"] == "unavailable"
    seen = []
    monkeypatch.setattr(module.StaffReads, "guideline_show", lambda self, principal, **arguments: seen.append(arguments) or {"kind": "writing"})
    single = _unified_with(monkeypatch, claims, "guidelines show --kind writing", PAPYRUS_TENANT_ID="account-one", PAPYRUS_SINGLE_PUBLICATION_BACKEND="true")
    assert single["structuredContent"]["ok"] is True and seen == [{"kind": "writing"}]
    untenanted = _unified_with(monkeypatch, claims, "guidelines show --kind writing")
    assert untenanted["structuredContent"]["ok"] is True
    local_only = _unified_with(monkeypatch, claims, "images generate --use cover --brief x", tool="papyrus_write")
    assert local_only["structuredContent"]["error"]["code"] == "unavailable"


def test_connection_provenance_cannot_supply_the_signed_in_identity(monkeypatch):
    from features_backend.fixtures.tool_session import AGENT

    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.test/graphql")
    event = {"operation": "call", "name": "papyrus",
             "principal": {"kind": "staff", "subject": "staff-1", "idToken": _jwt({"cognito:groups": ["editor"]})},
             "arguments": {"command": "sites list", "provenance": {**AGENT, "actorSub": "impersonated"}}}
    answer = module.handler(event, None)["structuredContent"]
    assert answer["error"]["code"] == "invalid_provenance"
    event["arguments"]["provenance"] = AGENT
    assert module.handler(event, None)["structuredContent"]["ok"]


# --- a shared stack: the session's tenant, never the environment, chooses the search document (PPY-a1861c) ---

def _shared_list(monkeypatch, claims):
    from papyrus_content.search_document import store
    from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

    monkeypatch.setenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, "shared")
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_SEARCH_DOCUMENT_BUCKET", "bucket")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "from-the-environment")
    monkeypatch.setattr(store, "_READERS", {})
    monkeypatch.setattr(module, "id_token_claims", lambda token: claims)
    seen = []
    monkeypatch.setattr(module, "list_tools", lambda principal, staff=None, reader=None: seen.append(staff) or [])
    result = module.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}, None)
    return result, (seen[0] if seen else None)


def test_a_shared_stack_reads_the_session_tenants_document_and_offers_search(monkeypatch):
    _, alpha = _shared_list(monkeypatch, {"papyrus_tenant_editor": "alpha"})
    assert alpha.client.tenant_id == "alpha" and alpha.groups == frozenset({"editor"})
    assert alpha.search_store.tenant == "alpha" and alpha.search_store.prefix == "search/v1/alpha/"
    assert {"stories search", "references search"} <= set(alpha.available_commands)
    _, beta = _shared_list(monkeypatch, {"papyrus_tenant_admin": "beta"})
    assert beta.search_store.prefix == "search/v1/beta/" and beta.search_store is not alpha.search_store


def test_a_shared_stack_refuses_a_session_with_no_tenant(monkeypatch):
    result, staff = _shared_list(monkeypatch, {"cognito:groups": ["editor"]})
    assert staff is None and result["structuredContent"]["code"] == "forbidden"


def test_a_stale_refusal_carries_the_expected_and_actual_version_and_never_says_card(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    detail = "Expected s-v1 to be the Story's current version, but the Story's current version is s-v2 (that version is superseded). Run `papyrus stories show s` to read it again, then retry with --version-id s-v2."

    def conflict(*args, **kwargs):
        raise module.GraphQLRequestError(f"stale_version: {detail}")

    monkeypatch.setattr(module, "call_tool", conflict)
    request = {"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}, "name": "papyrus_write",
               "arguments": connection_arguments({"command": "stories save-revision s --version-id s-v1 --reason r"})}
    assert module.handler(request, None)["structuredContent"]["error"]["message"] == detail

    def bare(*args, **kwargs):
        raise module.GraphQLRequestError("stale_revision: changed")

    monkeypatch.setattr(module, "call_tool", bare)
    message = module.handler(request, None)["structuredContent"]["error"]["message"]
    assert "card" not in message.lower() and "Read it again" in message


def test_an_unexpected_failure_is_answered_as_site_error_and_its_cause_is_logged(monkeypatch, capsys):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    def refused(*args, **kwargs):
        raise RuntimeError("AccessDenied: s3:GetObject on tenants/news/site/lists/3.json")
    monkeypatch.setattr(module, "call_tool", refused)
    result = module.handler({"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"},
                             "name": "papyrus", "arguments": connection_arguments({"command": "announcements lists show"})}, None)
    assert result["structuredContent"]["error"]["code"] == "site_error"
    assert "AccessDenied" not in str(result), "the caller is not told the cause"
    assert "AccessDenied: s3:GetObject" in capsys.readouterr().out, "the function's log is"
