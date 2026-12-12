from features_backend.fixtures.tool_session import call_tool as configured_tool
import base64
import json
from types import SimpleNamespace

import pytest

from . import cli_user_auth, command_runner, mcp_tools, navigation_commands as navigation, site_document, site_selection
from .navigation_commands import SiteEntry, StaffNavigation, cli_site_entries, jwt_claims, role_from_claims, server_site_names, site_entry_for_server


def token(claims):
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part(claims)}.signature"


def test_role_comes_from_tenant_claims_for_the_bound_tenant():
    claims = {"papyrus_tenant_editor": "news-one", "papyrus_tenant_member": "news-one"}
    assert role_from_claims(claims, "news-one") == "editor"
    assert role_from_claims({"papyrus_tenant_admin": "news-one", "papyrus_tenant_editor": "news-one"}, "news-one") == "admin"
    assert role_from_claims(claims, "news-two") is None
    assert role_from_claims({"papyrus_tenant_editor": "news-one", "papyrus_tenant_member": "news-two"}, "news-one") is None   # two tenants: refused


def test_role_comes_from_cognito_groups_on_a_dedicated_site():
    assert role_from_claims({"cognito:groups": ["Member", "Editor"]}, None) == "editor"
    assert role_from_claims({"cognito:groups": "[curator member]"}, None) == "curator"
    assert role_from_claims({"cognito:groups": ["someone-else"]}, None) is None
    assert role_from_claims({}, None) is None
    assert role_from_claims({"cognito:groups": ["admin"]}, "news-one") == "admin"   # claims that name no tenant fall back to the groups


def test_a_malformed_token_gives_no_role():
    for bad in ("", "abc", "a.b.c", "a..c", "Bearer x", None, token([1, 2])):
        assert jwt_claims(bad) == {}
    assert jwt_claims("Bearer " + token({"cognito:groups": ["editor"]}))["cognito:groups"] == ["editor"]
    assert site_entry_for_server({}, "not a token", None).role is None


def test_server_entry_uses_tenant_then_host_then_site_id():
    environ = {"PAPYRUS_SITE_HOST": "News.Example.", "PAPYRUS_SITE_ID": "news-site", "PAPYRUS_PUBLICATION_NAME": "The News"}
    entry = site_entry_for_server(environ, token({"cognito:groups": ["editor"]}), None)
    assert (entry.id, entry.name, entry.domain, entry.role, entry.default) == ("news.example", "The News", "news.example", "editor", True)
    assert site_entry_for_server(environ, "", "news-one").id == "news-one"
    bare = site_entry_for_server({"PAPYRUS_SITE_ID": "news-site"}, "", None)
    assert (bare.id, bare.name, bare.domain) == ("news-site", "news-site", "")
    assert server_site_names(entry, environ) == {"news.example", "news-site"}
    assert server_site_names(site_entry_for_server({}, "", None), {}) == frozenset()


def test_cli_entries_list_every_registry_site_with_role_default_and_signed_out(monkeypatch):
    configs = [SimpleNamespace(publication=f"https://{host}", graphql_endpoint=f"https://{host}/graphql") for host in ("a.example", "b.example", "c.example")]

    class Session:
        def __init__(self, config):
            self.config = config

        def status(self):
            return {"signed_in": self.config.publication != "https://c.example"}

        def headers(self, endpoint):
            if self.config.publication == "https://b.example":
                raise cli_user_auth.AuthError("expired")
            return {"Authorization": token({"cognito:groups": ["admin"]})}

    monkeypatch.setattr(cli_user_auth, "load_registry", lambda: configs)
    monkeypatch.setattr(cli_user_auth, "session_for", Session)
    monkeypatch.setattr(site_document, "for_site", lambda origin: {"tenant_id": "alpha"} if origin == "https://a.example" else {})
    monkeypatch.setattr(site_selection, "choose", lambda: site_selection.Choice(configs[0], "x"))
    entries = cli_site_entries()
    assert [(e.id, e.domain, e.role, e.default, e.signed_in) for e in entries] == [
        ("alpha", "a.example", "admin", True, True), ("b.example", "b.example", None, False, False), ("c.example", "c.example", None, False, False)]
    monkeypatch.setattr(site_selection, "choose", lambda: (_ for _ in ()).throw(cli_user_auth.SiteRequired("many", ["a", "b"])))
    assert not any(entry.default for entry in cli_site_entries())


def test_sites_list_returns_the_cards():
    staff = StaffNavigation()
    staff.sites = (SiteEntry("alpha", "Alpha", "a.example", "editor", True),)
    assert staff.sites_list(None) == {"count": 1, "sites": [{"id": "alpha", "name": "Alpha", "domain": "a.example", "role": "editor", "default": True, "signedIn": True}]}


class Server(StaffNavigation):
    def __init__(self, answer):
        self.answer = answer

    class client:   # noqa: N801
        pass

    def make(self):
        answer = self.answer

        class Client:
            def graphql(self, query, variables=None):
                if isinstance(answer, Exception):
                    raise answer
                return {"todayOverview": answer if isinstance(answer, str) else json.dumps(answer)}
        self.client = Client()
        return self


OVERVIEW = {"state": "ready", "attention": [], "rows": [{"title": "Editing", "runs": [{"runId": "r1"}]}]}


def test_today_strips_runs_unless_asked():
    staff = Server(OVERVIEW).make()
    assert staff.today(None) == {"state": "ready", "attention": [], "attentionCount": 0, "rows": [{"title": "Editing"}]}
    assert staff.today(None, runs=True) == {**OVERVIEW, "attentionCount": 0}


def test_today_maps_forbidden_bad_request_and_unavailable():
    from .operator_errors import GraphQLRequestError

    with pytest.raises(command_runner.ToolForbidden, match="Today is for editors and admins."):
        Server({"error": "forbidden"}).make().today(None)
    with pytest.raises(command_runner.ToolForbidden):
        Server(GraphQLRequestError("no", status_code=403)).make().today(None)
    with pytest.raises(command_runner.InvalidArgument, match="'x' is not a date"):
        Server({"error": "bad_request", "message": "'x' is not a date."}).make().today(None, day="x")
    with pytest.raises(command_runner.InvalidArgument, match="Give --day as YYYY-MM-DD"):
        Server({"error": "bad_request"}).make().today(None)
    for answer in ({"state": "unavailable"}, "not json", {"error": "other"}):
        with pytest.raises(command_runner.Unavailable, match="Today is unavailable for this site right now.") as caught:
            Server(answer).make().today(None)
        assert caught.value.code == "unavailable"
    with pytest.raises(GraphQLRequestError):
        Server(GraphQLRequestError("boom", status_code=500)).make().today(None)


def test_the_commands_have_no_tool_of_their_own_and_are_refused_by_name():
    principal = command_runner.Principal("staff", "x", is_agent=True)
    staff = command_runner.StaffReads(object())
    assert {tool["name"] for tool in mcp_tools.list_tools(principal, staff=staff)} == {"papyrus", "papyrus_write"}
    for name in ("sites_list", "today_show"):
        with pytest.raises(command_runner.ToolForbidden, match="Tool is unavailable to this identity. This server offers papyrus and papyrus_write."):
            configured_tool(principal, name, {}, staff=staff)
    staff.sites = (SiteEntry("alpha", "Alpha", "a.example", None, True),)
    assert command_runner.run_command(principal, "sites list", {}, staff=staff)["count"] == 1


def test_today_shows_the_first_page_of_attention_and_says_how_to_read_the_rest():
    many = {"state": "ready", "rows": [], "attention": [{"id": f"item-{number}"} for number in range(176)]}
    first = Server(many).make().today(None)
    assert [item["id"] for item in first["attention"]] == [f"item-{number}" for number in range(10)]
    assert first["attentionCount"] == 176 and first["attentionNextToken"] == "10"
    assert len(json.dumps(first)) < 2000
    second = Server(many).make().today(None, attentionLimit=100, attentionNextToken=first["attentionNextToken"])
    assert len(second["attention"]) == 100 and second["attention"][0]["id"] == "item-10" and second["attentionNextToken"] == "110"
    last = Server(many).make().today(None, attentionLimit=200, attentionNextToken="110")
    assert len(last["attention"]) == 66 and last["attentionCount"] == 176 and "attentionNextToken" not in last


def test_today_refuses_a_next_token_it_did_not_give():
    with pytest.raises(command_runner.InvalidArgument, match="attentionNextToken"):
        Server(OVERVIEW).make().today(None, attentionNextToken="abc")
