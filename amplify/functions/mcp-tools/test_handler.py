"""Contract checks for the private CMS-to-site-tools boundary."""
import importlib.util
from pathlib import Path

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
             "name": "stories_show", "arguments": {"lineageId": "story", "tenant": "other", "role": "admin"}}
    result = module.handler(event, None)
    assert result["isError"] and result["structuredContent"]["code"] == "invalid_argument"
    assert "Unknown argument" in result["structuredContent"]["message"]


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
                             "name": "references_decide", "arguments": {}}, None)
    assert result["isError"] and result["structuredContent"]["code"] == "stale_revision"


def test_graphql_redirect_is_never_followed():
    assert module._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://other.example") is None


def test_reader_identity_requires_verified_subject_format():
    result = module.handler({"operation": "list", "principal": {"kind": "reader", "siteSubject": "forged"}}, None)
    assert result["structuredContent"]["code"] == "unauthorized"


def test_shared_backend_hides_unscoped_models(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    result = module.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}, None)
    names = {tool["name"] for tool in result["tools"]}
    assert "stories_show" in names
    assert not names.intersection({"references_show", "stories_evidence", "references_concept-get", "assignments_show", "reviews_show"})


def test_story_save_discovery_requires_deployment_opt_in(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.delenv("PAPYRUS_MCP_STORY_DRAFT_ENABLED", raising=False)
    event = {"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}
    assert "stories_save-draft" not in {t["name"] for t in module.handler(event, None)["tools"]}
    monkeypatch.setenv("PAPYRUS_MCP_STORY_DRAFT_ENABLED", "true")
    assert "stories_save-draft" in {t["name"] for t in module.handler(event, None)["tools"]}


def test_save_result_preserves_post_save_check_status(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_MCP_STORY_DRAFT_ENABLED", "true")
    def saved(*args, **kwargs):
        return {"ok": True, "item": {"id": "story-v2"}, "editorialCheck": {"notChecked": "Check unavailable"}}
    monkeypatch.setattr(module, "call_tool", saved)
    result = module.handler({"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"},
                             "name": "stories_save-draft", "arguments": {}}, None)
    assert result["structuredContent"]["editorialCheck"]["notChecked"] == "Check unavailable"
    assert result["structuredContent"]["item"]["id"] == "story-v2"


def test_publish_request_needs_deployed_capability_and_unscoped_backend(monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    monkeypatch.delenv("PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED", raising=False)
    event = {"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}
    names = lambda: {t["name"] for t in module.handler(event, None)["tools"]}
    assert "stories_request-publish" not in names()
    monkeypatch.setenv("PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED", "true")
    assert "stories_request-publish" in names()
    assert "stories_publish" not in names()
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "tenant-one")
    assert "stories_request-publish" not in names()


def _tenant_tools(monkeypatch, *, decisions, declared):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    for name, on in (("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", decisions), ("PAPYRUS_SINGLE_PUBLICATION_BACKEND", declared)):
        monkeypatch.setenv(name, "true") if on else monkeypatch.delenv(name, raising=False)
    result = module.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}, None)
    return {tool["name"] for tool in result["tools"]}


def test_tenant_backend_that_declares_one_publication_offers_reference_reads_decision_and_rating_only(monkeypatch):
    names = _tenant_tools(monkeypatch, decisions=True, declared=True)
    assert {"references_show", "references_search", "references_decide", "references_set-stars"} <= names
    assert not {name for name in names if name.startswith("references_")} - {"references_show", "references_search", "references_decide", "references_set-stars"}
    assert not names & {"assignments_list", "assignments_show", "reviews_list", "reviews_show", "reviews_answer", "references_concept-get", "references_concept-search", "stories_evidence"}


def test_tenant_backend_that_declares_one_publication_without_the_switch_offers_reference_reads_only(monkeypatch):
    names = {name for name in _tenant_tools(monkeypatch, decisions=False, declared=True) if name.startswith("references_")}
    assert names == {"references_show", "references_search"}


def test_tenant_backend_without_the_declaration_offers_no_reference_tool(monkeypatch):
    for decisions in (True, False):
        assert not {name for name in _tenant_tools(monkeypatch, decisions=decisions, declared=False) if name.startswith("references_")}


def test_declaration_must_be_exactly_true(monkeypatch):
    monkeypatch.setenv("PAPYRUS_SINGLE_PUBLICATION_BACKEND", "True")
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "account-one")
    monkeypatch.setenv("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "true")
    names = {tool["name"] for tool in module.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}, None)["tools"]}
    assert "references_decide" not in names


def _failure_of(monkeypatch, error):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", "https://example.org/graphql")
    def raises(*args, **kwargs):
        raise error
    monkeypatch.setattr(module, "call_tool", raises)
    result = module.handler({"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}, "name": "stories_show", "arguments": {"lineageId": "x"}}, None)
    assert result["isError"]
    return result["structuredContent"]


def test_errors_carry_distinct_safe_codes_and_messages(monkeypatch):
    from papyrus_content.mcp_tools import InvalidArgument, NotFound, StaleRevision, ToolForbidden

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
