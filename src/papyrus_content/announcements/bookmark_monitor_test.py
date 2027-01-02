from datetime import datetime

import boto3
from moto import mock_aws

from ..ids import knowledge_corpus_id
from ..reference_creation_paths_test import Memory
from .bookmark_intake import deliver_bookmark_urls
from .bookmark_monitor import BookmarkBinding, BookmarkGrant, BookmarkMonitorSource
from ..monitoring_cloud import DynamoStore, pk, run_collection, run_web_collections
from .opportunity_runs import RunStore
from .x_saved_signals import read_page


@mock_aws
def test_existing_scheduler_imports_bookmark_without_preview_and_keeps_budgeted_backlog_separate():
    corpus = knowledge_corpus_id({"key": "news-research"}, "tenant")
    client = Memory(corpus)
    client.tenant_id = "tenant"
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="existing-table", BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
    store = RunStore(table, "tenant", lambda: datetime.fromisoformat("2026-12-07T00:00:00+00:00"))
    binding = BookmarkBinding("site", "pilot", "123", "mom", corpus, client.endpoint, "tenant")
    grant = BookmarkGrant("grant")
    monitor = "pilot"
    native_store = DynamoStore(table)
    table.put_item(Item={"pk": pk(monitor), "sk": "CONFIG", "sourceType": "x-bookmarks",
                         "siteId": "site", "accountId": "123", "intervalSeconds": 900})
    requests = []

    def fetch(consent, cursor):
        assert consent == "grant"
        requests.append(cursor)
        urls = ["https://example.org/three"] if cursor else ["https://example.org/one", "https://example.org/two"]
        return read_page({"data": [{"id": "1", "author_id": "9", "text": "secret membership",
                          "created_at": "2006-01-01T00:00:00Z",
                          "entities": {"urls": [{"expanded_url": url} for url in urls]}}],
                "includes": {"users": [{"id": "9", "protected": False}]},
                "meta": {} if cursor else {"next_token": "next"}})

    allowance = [True, True, False, True, True]
    adapter = BookmarkMonitorSource(binding, lambda: grant, lambda _: allowance.pop(0), lambda urls, now: len(deliver_bookmark_urls(client, binding, urls, now)), fetch,
                                    lambda now: deliver_bookmark_urls(client, binding, (), now))

    def source(monitor_id, *args):
        assert monitor_id == monitor
        return adapter(*args)
    first, = run_web_collections(native_store, [], now=10_000, bookmark_ids=[monitor], bookmark_source=source)
    assert first["status"] == "complete" and first["new"] == 2
    assert run_collection(native_store, monitor, now=10_010, bookmark_source=source)["status"] == "not_due"
    assert run_collection(native_store, monitor, now=11_000, bookmark_source=source)["status"] == "failed"
    result = run_collection(native_store, monitor, now=12_000, bookmark_source=source)
    assert result["new"] == 1 and not native_store.get_state(monitor).get("resume")
    assert requests == [None, None, None, "next"]
    from dataclasses import replace

    like_id = "likes"
    table.put_item(Item={"pk": pk(like_id), "sk": "CONFIG", "sourceType": "x-likes",
                         "siteId": "site", "accountId": "123", "intervalSeconds": 900})
    like_binding = replace(binding, monitor_id=like_id, source="x-likes")
    likes = replace(adapter, binding=like_binding, reserve=lambda _: True)
    like_result = run_collection(native_store, like_id, now=12_000, bookmark_source=lambda _, *args: likes(*args))
    assert like_result["new"] == 0 and like_result["unchanged"] == 2
    assert len(client.references()) == 3

    assert all(row["curationStatus"] == "accepted" for row in client.references())
    rows = str(table.scan()["Items"])
    assert "secret membership" not in rows and "DISC#" not in rows and "CANDIDATE" not in rows
    assert store.list_recent(None)["runs"] == []


def test_bookmark_urls_include_long_posts_and_exclude_private_posts_and_non_sources():
    from .x_saved_signals import read_page

    def entity(url):
        return {"expanded_url": url}

    links, cursor, read_count = read_page({
        "data": [
            {"id": "1", "author_id": "9", "text": "public", "entities": {
                "urls": [entity("https://example.org/one?utm_source=x"), entity("https://t.co/unresolved"),
                         {**entity("https://example.org/attachment"), "media_key": "photo"}]},
             "note_post": {"entities": {"urls": [entity("https://example.org/two"), entity("https://example.org/one")]}}},
            {"id": "2", "author_id": "8", "text": "protected", "entities": {"urls": [entity("https://example.org/private")]}},
        ],
        "includes": {"users": [{"id": "9", "protected": False}, {"id": "8", "protected": True}]},
        "meta": {"next_token": "next"},
    })
    assert links == ("https://example.org/one", "https://example.org/two")
    assert cursor == "next" and read_count == 2


def test_likes_and_bookmarks_use_distinct_scopes_and_never_export_post_or_token():
    from types import SimpleNamespace
    from .reference_reads import saved_reference_read

    row = {"accountId": "123", "status": "connected", "connectedAt": "consent",
           "scopes": ["tweet.read", "users.read", "bookmark.read"]}
    accounts = SimpleNamespace(site_id="site", connection=SimpleNamespace(get=lambda: row),
                               access_token=lambda **_: "token")
    event = {"siteId": "site", "accountId": "123", "source": "x-likes"}
    assert saved_reference_read(event, accounts) == {"consentId": None}
    row["scopes"].append("like.read")
    assert saved_reference_read(event, accounts) == {"consentId": "consent"}

    def fetch(account, token, cursor, *, source):
        assert (account, token, cursor, source) == ("123", "token", None, "x-likes")
        return {"data": [{"id": "1", "author_id": "9", "text": "private", "entities": {"urls": [
            {"expanded_url": "https://example.org/one"}]}}],
            "includes": {"users": [{"id": "9", "protected": False}]}}

    assert saved_reference_read({**event, "consentId": "consent"}, accounts, fetch=fetch) == {
        "urls": ["https://example.org/one"], "postsRead": 1, "nextCursor": None,
    }
    assert saved_reference_read({**event, "fieldName": "present"}, accounts)["error"] == "forbidden"


def test_existing_connect_flow_requests_both_read_scopes_without_dropping_posting(monkeypatch):
    from types import SimpleNamespace
    from urllib.parse import parse_qs, urlsplit

    import pytest

    from . import x_account
    from .x_account import AnnouncementError, XAccounts

    accounts = object.__new__(XAccounts)
    accounts._app = lambda: ("client", "secret")
    accounts.endpoints = SimpleNamespace(authorize_url="https://x.com/i/oauth2/authorize",
                                         token_url="https://api.x.com/2/oauth2/token")
    accounts.connection = SimpleNamespace(get=lambda: {"scopes": x_account.SCOPES})
    redirect = "https://example.org/callback"
    old = accounts.begin(redirect)
    new = accounts.begin(redirect, reference_reads=True)
    assert set(parse_qs(urlsplit(old["authorizeUrl"]).query)["scope"][0].split()) == set(x_account.SCOPES)
    assert set(parse_qs(urlsplit(new["authorizeUrl"]).query)["scope"][0].split()) == {
        *x_account.SCOPES, "bookmark.read", "like.read",
    }
    monkeypatch.setattr(x_account, "_post_form", lambda *_: {
        "scope": " ".join((*x_account.SCOPES, "bookmark.read")), "access_token": "test", "refresh_token": "test"})
    with pytest.raises(AnnouncementError, match="like.read"):
        accounts.complete("code", new["state"], redirect, "editor")


@mock_aws
def test_existing_tick_dispatches_web_and_every_x_monitor_of_the_roster(monkeypatch):
    from .. import monitoring_cloud
    from ..monitor_settings import Roster

    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="monitoring", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
    roster = Roster(table)
    for monitor_id, source in (("bookmarks-mom", "x-bookmarks"), ("likes-mom", "x-likes"), ("hn", "hn-rss")):
        table.put_item(Item={"pk": f"MONITOR#{monitor_id}", "sk": "CONFIG", "sourceType": source})
        roster.register(monitor_id, source, None)
    monkeypatch.setenv("TABLE_NAME", "monitoring")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    seen = {}

    def collect(_store, ids, *, bookmark_ids, **_):
        seen.update(ids=ids, bookmark_ids=bookmark_ids)
        return []

    monkeypatch.setattr(monitoring_cloud, "run_web_collections", collect)
    assert monitoring_cloud.handler({"sourceType": "web-search", "monitorIds": ["old-web-monitor"]}, None) == []
    assert seen == {"ids": ["old-web-monitor"], "bookmark_ids": ("bookmarks-mom", "likes-mom")}


def test_a_saved_posts_monitor_with_no_binding_in_its_record_is_refused_in_words_with_no_other_place_read():
    import pytest

    from .bookmark_monitor_runtime import binding_of
    from .x_account import AnnouncementError

    with pytest.raises(AnnouncementError, match="papyrus monitors migrate"):
        binding_of("likes-mom", {"sourceType": "x-likes"})


def test_x_wire_query_uses_author_expansion_not_an_unsupported_post_field(monkeypatch):
    from io import BytesIO
    from urllib.parse import parse_qs, urlsplit

    from . import x_saved_signals

    class Opener:
        def open(self, request, *, timeout):
            url = urlsplit(request.full_url)
            assert url.netloc == "api.x.com"
            assert url.path == expected
            query = parse_qs(url.query)
            assert query["expansions"] == ["author_id"]
            assert query["user.fields"] == ["protected,withheld"]
            assert query["post.fields"] == ["entities,note_post,withheld"]
            return BytesIO(b'{"data": [{"id": "7", "text": "public", "author_id": "9", "entities": {"urls": '
                           b'[{"expanded_url": "https://example.org/one"}]}}], '
                           b'"includes": {"users": [{"id": "9", "protected": false}]}}')

    monkeypatch.setattr(x_saved_signals, "build_opener", lambda *_: Opener())
    for source, suffix in [("x-bookmarks", "bookmarks"), ("x-likes", "liked_tweets")]:
        expected = f"/2/users/123/{suffix}"
        assert x_saved_signals.read_page(x_saved_signals.bookmark_page("123", "token", None, source=source))[0] == (
            "https://example.org/one",
        )
