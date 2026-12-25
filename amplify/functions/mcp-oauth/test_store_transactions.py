"""Rotation transaction evidence against moto's DynamoDB, which enforces TransactWriteItems conditions.

This is separate from the in-memory grant tests: it runs the real DynamoGrantStore through boto3 against an emulated table,
so a failed condition must cancel the whole transaction, including the spent-hash write."""
import importlib.util
import os
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

folder = Path(__file__).parent
spec = importlib.util.spec_from_file_location("mcp_store_tx", folder / "store.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Kms:
    def __init__(self): self.keys = {}
    def generate_data_key(self, *, EncryptionContext, **kwargs):
        data_key, blob = os.urandom(32), os.urandom(32)
        self.keys[blob] = (data_key, EncryptionContext.copy())
        return {"Plaintext": data_key, "CiphertextBlob": blob}
    def decrypt(self, *, CiphertextBlob, EncryptionContext, **kwargs):
        key, expected = self.keys[CiphertextBlob]
        if expected != EncryptionContext: raise ValueError("context mismatch")
        return {"Plaintext": key}


@pytest.fixture
def store():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(TableName="grants", BillingMode="PAY_PER_REQUEST",
                            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
                            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}])
        yield module.DynamoGrantStore(client, Kms(), "grants", "key", "https://site.example"), client


def row(version, expires=9000):
    return {"version": version, "expires": expires, "principal": {"idToken": "fixture"}}


def test_rotation_commits_grant_and_spent_hash_together(store):
    grants, client = store
    assert grants.create("g", row(0))
    assert grants.rotate("g", 0, row(1), "h1")
    assert grants.get("g")["version"] == 1
    assert grants.is_spent("g", "h1") and not grants.is_spent("g", "other")
    spent = client.get_item(TableName="grants", Key={"pk": {"S": "spent#g#h1"}}, ConsistentRead=True)["Item"]
    assert spent["expiresAt"]["N"] == "9000"


def test_stale_version_cancels_the_whole_transaction(store):
    grants, _ = store
    assert grants.create("g", row(0))
    assert grants.rotate("g", 0, row(1), "h1")
    assert not grants.rotate("g", 0, row(1), "h2")
    assert grants.get("g")["version"] == 1
    assert not grants.is_spent("g", "h2")


def test_a_spent_hash_cannot_be_written_twice_and_leaves_the_grant_unchanged(store):
    grants, _ = store
    assert grants.create("g", row(0))
    assert grants.rotate("g", 0, row(1), "h1")
    assert not grants.rotate("g", 1, row(2), "h1")
    assert grants.get("g")["version"] == 1


def test_concurrent_rotation_at_one_version_has_one_winner(store):
    grants, client = store
    from concurrent.futures import ThreadPoolExecutor
    from threading import Lock
    assert grants.create("g", row(0))
    # DynamoDB applies each transaction as a whole. moto does not: it copies the table while another thread writes to it, and raises. The callers still race.
    transact, one_at_a_time = client.transact_write_items, Lock()
    def whole_transaction(**request):
        with one_at_a_time:
            return transact(**request)
    client.transact_write_items = whole_transaction
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda n: grants.rotate("g", 0, row(1), f"h{n}"), range(4)))
    assert sum(results) == 1
    assert sum(grants.is_spent("g", f"h{n}") for n in range(4)) == 1


def test_conditional_replace_and_expiry_attribute(store):
    grants, client = store
    assert grants.create("g", row(0, expires=5000))
    assert not grants.create("g", row(0))
    assert not grants.replace("g", 3, row(4))
    assert grants.replace("g", 0, row(1, expires=5000))
    assert client.get_item(TableName="grants", Key={"pk": {"S": "g"}})["Item"]["expiresAt"]["N"] == "5000"
