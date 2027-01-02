"""The site's linkedin queue over moto and a fake LinkedIn: the connection's row and token parameters read as the real runtime reads them, and nothing here reaches LinkedIn."""

from __future__ import annotations

import json
import time

import boto3
import pytest
from caducus.notify.fakes import FakeLinkedInHttp, LINKEDIN_TOKEN

from papyrus_content.announcements.channel import SENT, WITHDRAWN
from papyrus_content.notifications import handler as notifications_handler
from papyrus_content.notifications import runtime as runtime_module

from .runtime_test import KEY, OPERATORS, aws, create_table, environment, receive  # noqa: F401  (aws is a fixture)

AUTHOR_ID = "5515715"
AUTHOR_URN = f"urn:li:organization:{AUTHOR_ID}"
POST_WORDS = "A look at secrets https://alpha.example.test/a?utm_source=linkedin"


def prepare(mode: str) -> dict[str, str]:
    create_table()
    dynamodb = boto3.client("dynamodb")
    dynamodb.create_table(TableName="x-connection", BillingMode="PAY_PER_REQUEST", AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}], KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}])
    sqs, ssm = boto3.client("sqs"), boto3.client("ssm")
    queue_url = sqs.create_queue(QueueName="email")["QueueUrl"]
    linkedin_queue_url = sqs.create_queue(QueueName="linkedin")["QueueUrl"]
    ssm.put_parameter(Name=OPERATORS, Type="StringList", Value="operator@alpha.example.test")
    ssm.put_parameter(Name=KEY, Type="SecureString", Value="secret-for-the-test")
    boto3.resource("dynamodb").Table("x-connection").put_item(Item={"id": "linkedin", "status": "connected", "authorType": "organization", "authorId": AUTHOR_ID, "clientId": "app", "mode": mode})
    ssm.put_parameter(Name=f"/papyrus/alpha/announcements/linkedin/{AUTHOR_ID}/access-token", Type="SecureString", Value=json.dumps({"token": LINKEDIN_TOKEN, "expiresAt": time.time() + 3600}))
    return {**environment(queue_url), "LINKEDIN_QUEUE_URL": linkedin_queue_url, "LINKEDIN_CONNECTION_TABLE": "x-connection", "LINKEDIN_REFRESH_LEASE_SECONDS": "28"}


def build(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]):
    fake = FakeLinkedInHttp()
    monkeypatch.setattr(runtime_module, "UrllibHttp", lambda timeout=20: fake)
    return runtime_module.build_runtime(env), fake


def submit(rt) -> None:
    rt.linkedin_broadcaster.submit(account_id=AUTHOR_URN, event_id="delivery:d1:a1", text=POST_WORDS, url="https://alpha.example.test/a?utm_source=linkedin",
                                   title="A look at secrets", description="What changed.")


def test_the_linkedin_queue_posts_once_as_the_page_and_the_post_can_be_withdrawn(aws: None, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    env = prepare("on")
    rt, fake = build(monkeypatch, env)
    assert rt.linkedin_broadcaster is not None and rt.broadcaster is None
    submit(rt)
    submit(rt)  # the same event again
    (message,) = receive(env["LINKEDIN_QUEUE_URL"])
    body = {"Records": [{"messageId": "1", "body": json.dumps(message)}]}
    assert notifications_handler.linkedin_with(rt, body) == {"batchItemFailures": []}
    assert notifications_handler.linkedin_with(rt, body) == {"batchItemFailures": []}  # a message delivered twice posts nothing more
    assert len(fake.created_posts) == 1 and fake.created_posts[0]["author"] == AUTHOR_URN
    assert fake.created_posts[0]["content"]["article"]["title"] == "A look at secrets"
    view = rt.linkedin_broadcaster.delivery("delivery:d1:a1")
    assert view.status == SENT and view.post_id.startswith("urn:li:share:")
    withdrawn = rt.linkedin_broadcaster.withdraw("delivery:d1:a1", by="ada")
    assert (withdrawn.status, withdrawn.withdrawn_by) == (WITHDRAWN, "ada") and len(fake.deleted) == 1


@pytest.mark.parametrize("mode", ["off", "dry_run"])
def test_a_site_whose_linkedin_mode_is_not_on_posts_nothing(aws: None, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:  # noqa: F811
    env = prepare(mode)
    rt, fake = build(monkeypatch, env)
    submit(rt)
    (message,) = receive(env["LINKEDIN_QUEUE_URL"])
    notifications_handler.linkedin_with(rt, {"Records": [{"messageId": "1", "body": json.dumps(message)}]})
    assert fake.created_posts == []
    assert rt.linkedin_broadcaster.delivery("delivery:d1:a1").status != SENT


def test_the_broadcast_function_answers_for_linkedin_and_says_when_no_sender_is_installed(aws: None, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    env = prepare("on")
    rt, _ = build(monkeypatch, env)
    answer = notifications_handler.broadcast_with(rt, {"operation": "submit", "channel": "linkedin", "accountId": AUTHOR_URN, "eventId": "delivery:d2:a1", "text": POST_WORDS,
                                                       "url": "https://alpha.example.test/a?utm_source=linkedin", "title": "T", "description": "D"})
    assert answer == {"ok": True}
    assert notifications_handler.broadcast_with(rt, {"operation": "delivery", "channel": "linkedin", "eventId": "delivery:d2:a1"})["delivery"]["status"] == "queued"
    rt.linkedin_broadcaster = None
    refused = notifications_handler.broadcast_with(rt, {"operation": "submit", "channel": "linkedin", "accountId": AUTHOR_URN, "eventId": "delivery:d3:a1", "text": "t", "url": "u"})
    assert refused["ok"] is False and "no LinkedIn sender" in refused["message"]
