import json

import boto3
from moto import mock_aws

from .monitor_migration import apply, plan, shown
from .monitor_settings import Roster

SAVED = json.dumps({"likes-mom": {"binding": {"site_id": "s", "account_id": "123", "publication": "p", "corpus_id": "knowledge-corpus-p", "endpoint": "https://x.example/graphql",
                                               "tenant_id": "t", "source": "x-likes"}, "connectionFunction": "conn", "postPrice": "0.005", "userPrice": "0.010", "cycleDay": 3, "cycleCap": "0.30"}})
FILE = "# roster\nhn\nlikes-mom\nrouter-only\n"


@mock_aws
def test_the_move_is_a_dry_run_first_idempotent_and_prints_no_account():
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
    roster = Roster(table)
    table.put_item(Item={"pk": "MONITOR#hn", "sk": "CONFIG", "sourceType": "hn-rss", "intervalSeconds": 900, "enabled": True})
    table.put_item(Item={"pk": "MONITOR#likes-mom", "sk": "CONFIG", "sourceType": "x-likes", "siteId": "s", "accountId": "123", "intervalSeconds": 900, "enabled": True})
    first = plan(roster, monitors_txt=FILE, saved_posts=SAVED)
    text = "\n".join(shown(first))
    assert "123" not in text and "x.example" not in text and "router-only: roster skipped" in text
    assert roster.ids() == []   # a plan writes nothing
    assert apply(roster, first) == {"applied": ["hn", "likes-mom", "likes-mom"]}
    assert roster.ids() == ["hn", "likes-mom"]
    stored = roster.get("likes-mom", "CONFIG")
    assert stored["binding"]["accountId"] == "123" and stored["xRead"] == {"connectionFunction": "conn", "cycleCap": "0.30", "cycleDay": 3, "postPrice": "0.005", "userPrice": "0.010"}
    second = plan(roster, monitors_txt=FILE, saved_posts=SAVED)
    assert {a["state"] for a in second["actions"]} <= {"unchanged", "skipped"} and apply(roster, second) == {"applied": []}


@mock_aws
def test_an_entry_with_nowhere_to_go_stops_the_whole_move_and_lists_every_problem():
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
    roster = Roster(table)
    result = plan(roster, monitors_txt="", saved_posts=json.dumps({"a": {}, "b": {}}))
    assert len(result["problems"]) == 2
    try:
        apply(roster, result)
        raise AssertionError("applied")
    except ValueError as error:
        assert "not applied" in str(error)
