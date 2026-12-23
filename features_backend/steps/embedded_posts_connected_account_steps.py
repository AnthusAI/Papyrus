"""Steps for the connected-account scenarios of features_backend/stories/embedded-posts.feature, through the save path's own ``with_tweet_snapshots``.

The invocation between the two functions is joined in memory, so the real reader, allowance and spend ledger run; only X itself and the ledger's table are fakes."""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from decimal import Decimal
from unittest import mock

from behave import given, then, when
from features_backend.steps.embedded_posts_steps import SYNDICATION, _snapshot

from papyrus_content import publishing, tweet_connected_account, tweet_rehost, tweet_snapshot
from papyrus_content.announcements.settings import DEFAULT_SETTINGS
from papyrus_content.announcements.spend import SpendLedger
from papyrus_content.announcements.x_post_read import x_post_read
from papyrus_content.markus_renderer.derive import derive_body

POST_AS_THE_PAID_SERVICE_GIVES_IT = {
    "data": {
        "id": "123456", "author_id": "11", "lang": "en", "created_at": "2026-03-21T20:50:14.000Z", "text": SYNDICATION["text"],
        "attachments": {"media_keys": ["3_1"]},
        "entities": {"urls": [
            {"url": "https://t.co/abc", "display_url": "nasa.gov/x", "expanded_url": "https://nasa.gov/x"},
            {"url": "https://t.co/pic", "display_url": "pic.x.com/pic", "expanded_url": "https://x.com/NASA/status/123456/photo/1", "media_key": "3_1"},
        ]},
    },
    "includes": {
        "users": [{"id": "11", "name": "NASA", "username": "NASA", "protected": False, "profile_image_url": "https://pbs.twimg.com/profile_images/1/a_normal.jpg"}],
        "media": [{"media_key": "3_1", "type": "photo", "url": "https://pbs.twimg.com/media/m.jpg", "alt_text": "A rocket"}],
    },
}


class ConditionRefused(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class SpendTable:
    def __init__(self):
        self.reserved_micro_usd = 0

    def update_item(self, *, ExpressionAttributeValues, **_):
        if self.reserved_micro_usd > ExpressionAttributeValues[":remaining"]:
            raise ConditionRefused()
        self.reserved_micro_usd += ExpressionAttributeValues[":charge"]
        return {"Attributes": {"microUsd": self.reserved_micro_usd}}


class SiteAccounts:
    def __init__(self, connection):
        self.connection = mock.Mock(get=lambda: connection)

    def access_token(self, *, expected_account_id=None):
        return "never-leaves-the-connection"


class ConnectionFunction:
    def __init__(self, context):
        self.context = context

    def invoke(self, *, FunctionName, InvocationType, Payload):
        context = self.context

        def read_from_x(post_id, token):
            context.paid_reads.append(post_id)
            return context.paid_answer

        answer = x_post_read(json.loads(Payload), SiteAccounts(context.site_connection), mock.Mock(read=lambda: {**DEFAULT_SETTINGS, "billingCycleDay": 1}),
                             lambda: SpendLedger(context.spend_table, "tenant"), fetch=read_from_x, clock=lambda: datetime(2026, 12, 23, tzinfo=timezone.utc))
        assert "never-leaves-the-connection" not in json.dumps(answer), answer
        return {"Payload": io.BytesIO(json.dumps(answer).encode())}


def _connect(context, connection):
    context.site_connection = connection
    context.spend_table = SpendTable()
    context.paid_reads = []
    context.paid_answer = json.loads(json.dumps(POST_AS_THE_PAID_SERVICE_GIVES_IT))


@given("X's public service refuses the post")
def public_service_refuses(context):
    context.public_refusal = tweet_snapshot.FetchFailed("X answered 403 for the post")


@given("X's public service says the post is gone")
def public_service_says_gone(context):
    context.public_refusal = tweet_snapshot.PostGone("the post is deleted, protected or not available")


@given("the site has a connected X account")
def site_has_account(context):
    _connect(context, {"accountId": "99", "status": "connected", "scopes": ["tweet.read", "users.read"]})


@given("the site has no connected X account")
def site_has_no_account(context):
    _connect(context, None)


@given('the site has a connected X account that reads the whole post "{text}"')
def account_reads_whole_post(context, text):
    site_has_account(context)
    context.paid_answer["data"]["note_post"] = {"text": text}


@given("the site's allowance for embedded posts is used up")
def allowance_used_up(context):
    context.spend_table.reserved_micro_usd = 1_000_000


@given("NASA has made its posts protected")
def posts_protected(context):
    context.paid_answer["includes"]["users"][0]["protected"] = True


@when("an editor saves the Story on the site")
@when("an editor saves the Story on the site again")
def editor_saves_on_the_site(context):
    def public_service(post_id):
        if getattr(context, "public_refusal", None):
            raise context.public_refusal
        return context.x_answer

    reader = tweet_connected_account.connected_account_fetcher({tweet_connected_account.READER_FUNCTION_ENV: "connection"}, lambda_client=ConnectionFunction(context))
    with mock.patch.object(tweet_snapshot, "fetch_syndication", public_service), \
            mock.patch.object(tweet_snapshot, "fetch_image", lambda address: (b"\x89PNG", "image/png")), \
            mock.patch.object(tweet_connected_account, "connected_account_fetcher", lambda: reader), \
            mock.patch.object(tweet_rehost, "site_rehoster", lambda: lambda source, data: None):
        context.saved_front = publishing.with_tweet_snapshots("title: T\n", context.body, context.saved_front)
    context.derived = derive_body(context.saved_front, context.body)


@then('the saved card holds the text "{text}" by "{author}" and the picture "{picture}"')
def saved_card_holds(context, text, author, picture):
    snapshot = _snapshot(context.saved_front)
    assert snapshot, context.saved_front
    assert (snapshot["text"], snapshot["author"]["name"], [item["alt"] for item in snapshot["media"]]) == (text, author, [picture]), snapshot
    assert snapshot["author"]["avatar"] and not snapshot.get("cutShort"), snapshot


@then("the site's account read the post {count:d} time and reserved ${dollars}")
def account_read_and_reserved(context, count, dollars):
    assert len(context.paid_reads) == count, context.paid_reads
    assert Decimal(context.spend_table.reserved_micro_usd) / 1_000_000 == Decimal(dollars), context.spend_table.reserved_micro_usd


@then("the site's account read nothing")
def account_read_nothing(context):
    assert context.paid_reads == [], context.paid_reads
