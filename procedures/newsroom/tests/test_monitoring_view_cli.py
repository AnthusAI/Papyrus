"""`papyrus monitors list|show`: read-only, signed-in, no AWS. Synthetic data, no network, no keychain."""
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

import pytest
from papyrus_content.cli_user_auth import AuthConfig, SiteSession
from procedures.newsroom.tests.test_cli_user_auth import MemoryStore, Provider

ENDPOINT = "https://abc.appsync-api.us-east-1.amazonaws.com/graphql"
AWS_VARIABLES = ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_REGION",
                 "AWS_DEFAULT_REGION", "AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE")

OVERVIEW = {
    "state": "ready", "asOf": "2026-01-02T03:04:05Z",
    "scope": {"mode": "publication", "publicationId": "pub-1", "site": "news.example.test", "canViewAll": False},
    "feeds": [{"id": "feed-a", "enabled": True, "lastStatus": "ok", "nextDueAt": "2026-01-02T04:00:00Z"}],
    "runs": [{"runId": "r1", "startedAt": "2026-01-02T03:00:00Z", "status": "ok", "new": 3, "revised": 1, "unchanged": 0, "errorCount": 0}],
    "routerRuns": [], "router": {"mode": "live", "feedback": True, "enabled": True},
    "usage": {"day": "2026-01-02", "decisionsToday": 4, "decisionsTotal": 40, "historyComplete": True},
    "items": [{"sourceId": "s-1", "revision": 1, "title": "A synthetic item", "routing": "routed", "relevance": []}],
    "emailSubmissions": [], "hiddenNotRelevant": 2, "cursors": {"items": "cursor-1"},
}
PAGE = {"list": "items", "rows": [{"sourceId": "s-2", "revision": 1, "title": "Older item", "routing": "decided", "relevance": []}], "cursor": None}


class FakeResponse:
    def __init__(self, status, body): self.status, self.reason, self._body = status, "", body
    def read(self): return self._body.encode()


class FakeConnection:
    """Stands in for the AppSync HTTPS connection; records every request."""
    def __init__(self, answer, log): self.answer, self.log = answer, log
    def request(self, method, path, body=None, headers=None): self.log.append((method, json.loads(body), dict(headers)))
    def getresponse(self): return self.answer(self.log[-1][1])
    def close(self): pass


def graphql_answer(field, value):
    return lambda request: FakeResponse(200, json.dumps({"data": {field: json.dumps(value)}}))


class Env:
    def __init__(self, tmp_path, monkeypatch, signed_in=True):
        for name in AWS_VARIABLES: monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("PAPYRUS_CLI_STATE_DIR", str(tmp_path / "state"))
        monkeypatch.setenv("PAPYRUS_GRAPHQL_ENDPOINT", ENDPOINT)
        monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
        self.config = AuthConfig(publication="https://news.example.test", issuer="https://cognito-idp.us-east-1.amazonaws.com/pool",
                                 client_id="native-client", oauth_domain="https://news.auth.us-east-1.amazoncognito.com",
                                 graphql_endpoint=ENDPOINT, callback_uri="http://127.0.0.1:5182/oauth/callback", refresh_lifetime_seconds=172800)
        clock = [1000.0]
        self.session = SiteSession(self.config, store=MemoryStore(), provider=Provider(clock), clock=lambda: clock[0], receive=lambda *a: "fixture-code")
        if signed_in:
            self.session.login()
            # `papyrus login` leaves its registry of signed-in sites here; without one nothing is signed in anywhere.
            (tmp_path / "state").mkdir(parents=True, exist_ok=True)
            (tmp_path / "state" / "user-session.json").write_text("{}")
        self.requests = []
        self.answer = graphql_answer("monitoringOverview", OVERVIEW)

    def run(self, argv, monkeypatch, group=("monitors",)):
        """Run through the real CLI entry point with boto3 unimportable and any IAM path failing the test."""
        from papyrus import cli
        for name in [m for m in sys.modules if m == "boto3" or m == "botocore" or m.startswith(("boto3.", "botocore."))]:
            monkeypatch.delitem(sys.modules, name)
        monkeypatch.setitem(sys.modules, "boto3", None)
        monkeypatch.setitem(sys.modules, "botocore", None)
        def forbidden(*a, **k): raise AssertionError("the IAM lane was used")
        out, err = StringIO(), StringIO()
        with patch("papyrus_content.cli_user_auth.session_for", return_value=self.session), \
             patch("papyrus_content.cli_user_auth.config_for_endpoint", return_value=self.config), \
             patch("papyrus_content.graphql_http.iam_signed_graphql_headers", forbidden), \
             patch("papyrus_content.graphql_http._aws_credentials", forbidden), \
             patch("http.client.HTTPSConnection", lambda *a, **k: FakeConnection(self.answer, self.requests)), \
             redirect_stdout(out), redirect_stderr(err):
            try:
                code = cli.main([*group, *argv])
            except SystemExit as stop:   # a command that exits with its status
                code = stop.code
        return code, out.getvalue(), err.getvalue()


@pytest.fixture
def env(tmp_path, monkeypatch): return Env(tmp_path, monkeypatch)


def test_list_uses_the_signed_in_token_and_no_aws(env, monkeypatch):
    code, out, err = env.run(["list"], monkeypatch)
    assert code == 0 and [line for line in err.splitlines() if not line.startswith("papyrus requests:")] == []
    method, body, headers = env.requests[0]
    assert body["variables"] == {"scope": "publication", "summary": True} and "monitoringOverview" in body["query"]
    assert headers["Authorization"] and "x-amz" not in " ".join(k.lower() for k in headers)
    result = json.loads(out)
    assert result["feeds"][0]["id"] == "feed-a" and result["usage"]["decisionsToday"] == 4 and result["router"]["mode"] == "live"
    assert not any(name.startswith("boto") for name in sys.modules if sys.modules[name] is not None)


def test_list_json_prints_the_result_in_the_ok_envelope_and_scope_all_is_sent(env, monkeypatch):
    code, out, _ = env.run(["list", "--json", "--scope", "all"], monkeypatch)
    printed = json.loads(out)
    assert code == 0 and printed["ok"] is True and printed["result"]["feeds"] == OVERVIEW["feeds"]
    assert env.requests[0][1]["variables"] == {"scope": "all", "summary": True}


def test_show_reads_one_feed_and_an_unknown_feed_is_not_found(env, monkeypatch):
    code, out, _ = env.run(["show", "feed-a"], monkeypatch)
    assert code == 0 and json.loads(out)["monitor"]["id"] == "feed-a"
    code, _, err = env.run(["show", "nope"], monkeypatch)
    assert code == 1 and "Monitor 'nope' was not found." in err


def test_a_section_sends_its_list_cursor_and_held_filter(env, monkeypatch):
    env.answer = graphql_answer("monitoringPage", PAGE)
    code, out, _ = env.run(["list", "--section", "email-submissions", "--cursor", "c-1", "--held"], monkeypatch)
    assert code == 0 and json.loads(out) == PAGE
    assert env.requests[0][1]["variables"] == {"list": "emailSubmissions", "cursor": "c-1", "filter": "held", "scope": "publication"}
    code, out, _ = env.run(["list", "--section", "items"], monkeypatch)
    assert code == 0 and json.loads(out)["rows"][0]["title"] == "Older item"
    assert env.requests[1][1]["variables"] == {"list": "items", "cursor": None, "filter": None, "scope": "publication"}


def test_held_only_applies_to_email_submissions(env, monkeypatch):
    code, _, err = env.run(["list", "--section", "items", "--held"], monkeypatch)
    assert code == 1 and "held" in err and "email-submissions" in err and env.requests == []


def test_signed_out_is_one_line_and_never_falls_back(tmp_path, monkeypatch):
    env = Env(tmp_path, monkeypatch, signed_in=False)
    code, out, err = env.run(["list"], monkeypatch)
    assert code != 0 and out == "" and env.requests == []
    assert "Traceback" not in err and "papyrus login" in err


@pytest.mark.parametrize("answer,scope,words", [
    (lambda r: FakeResponse(200, json.dumps({"data": {"monitoringOverview": json.dumps({"error": "forbidden"})}})), "all", "admins"),
    (lambda r: FakeResponse(200, json.dumps({"data": None, "errors": [{"message": "Not Authorized to access monitoringOverview", "errorType": "Unauthorized"}]})), "publication", "editors and admins"),
    (lambda r: FakeResponse(401, "denied"), "publication", "editors and admins"),
])
def test_non_staff_and_non_admin_are_refused(env, monkeypatch, answer, scope, words):
    env.answer = answer
    code, out, err = env.run(["list", "--scope", scope], monkeypatch)
    assert code == 1 and out == "" and "Traceback" not in err and words in err


def test_unavailable_and_server_failures_are_one_line(env, monkeypatch):
    env.answer = lambda r: FakeResponse(200, json.dumps({"data": {"monitoringOverview": json.dumps({"state": "unavailable"})}}))
    code, out, _ = env.run(["list"], monkeypatch)
    assert code == 0 and json.loads(out)["state"] == "unavailable"
    env.answer = lambda r: FakeResponse(500, "boom")
    code, _, err = env.run(["list"], monkeypatch)
    assert code == 1 and "Traceback" not in err


def test_the_command_line_names_the_login_session_when_aws_credentials_are_asked_for(env, monkeypatch):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    code, _, err = env.run(["list"], monkeypatch)
    assert code == 1 and "papyrus login session" in err and env.requests == []


def test_the_module_imports_no_aws_library():
    import papyrus_content.monitoring_view_cli as module
    lines = [line.strip() for line in open(module.__file__) if line.strip().startswith(("import ", "from "))]
    assert not [line for line in lines if "boto" in line]


def test_a_section_reads_this_sites_cyclotron_classifier_status(env, monkeypatch):
    status = {"list": "cyclotronStatus", "cursor": None, "rows": [
        {"monitorId": "hn", "publicationId": "anth-us", "output": "anth-us-relevance", "asOf": "2026-11-02T10:00:00.000Z",
         "status": {"cyclotron": {"refits": 0}, "alignment": {"accuracy": None, "labels": 0}, "lastChange": None}},
        {"monitorId": "hn", "publicationId": "anth-us", "output": "anth-us-topic", "asOf": "2026-11-01T10:00:00.000Z",
         "status": {"cyclotron": {"refits": 2}, "alignment": {"accuracy": 0.834, "labels": 41}, "lastChange": {"at": "2026-10-30T14:05:00.000Z"}}}]}
    env.answer = graphql_answer("monitoringPage", status)
    code, out, _ = env.run(["list", "--section", "classifier-status"], monkeypatch)
    assert code == 0
    assert env.requests[0][1]["variables"] == {"list": "cyclotronStatus", "cursor": None, "filter": None, "scope": "publication"}
    rows = json.loads(out)["rows"]
    assert [row["output"] for row in rows] == ["anth-us-relevance", "anth-us-topic"] and rows[1]["status"]["alignment"]["labels"] == 41


AUTO_ACCEPT = [{"monitorId": "hn", "publicationId": "pub-1", "state": "active", "votes": 40, "bar": 0.9398, "accepted": 1, "olderPending": 7,
                "next": {"target": 0.93, "atVotes": 53, "moreVotes": 13},
                "summary": "40 editor votes, bar 94%; at 53 votes it reaches 93% (13 more). No editor has voted yet, so there is no wait to learn."}]


def test_list_carries_the_sites_automatic_acceptance_status_as_the_view_serves_it(env, monkeypatch):
    env.answer = graphql_answer("monitoringOverview", {**OVERVIEW, "autoAccept": AUTO_ACCEPT})
    code, out, _ = env.run(["list"], monkeypatch)
    assert code == 0 and json.loads(out)["autoAccept"] == AUTO_ACCEPT


def test_the_overview_command_prints_each_publications_status_sentence():
    from papyrus_content.monitoring_view_cli import summarize_overview
    text = summarize_overview({**OVERVIEW, "autoAccept": AUTO_ACCEPT})
    assert "Automatic acceptance:" in text and "pub-1  active  40 editor votes, bar 94%; at 53 votes it reaches 93% (13 more)." in text
    assert "Automatic acceptance:" not in summarize_overview(OVERVIEW)
