from __future__ import annotations

import json
from pathlib import Path

import pytest

from papyrus_content.edge_routes import EdgeFlags, EdgeRule, route, store_key
from papyrus_content.projection.writers import KeyValueStoreRedirects

GOLDEN = json.loads((Path(__file__).resolve().parents[2] / "features_backend/fixtures/edge-routes-golden.json").read_text(encoding="utf-8"))
RULES = tuple(EdgeRule.from_wire(rule) for rule in GOLDEN["rules"])


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[case["name"] for case in GOLDEN["cases"]])
def test_the_python_twin_routes_every_golden_case_as_the_edge_function_does(case):
    flags = EdgeFlags(
        story_address_id=case["flags"]["storyAddressId"],
        negotiate_markdown=case["flags"]["negotiateMarkdown"],
        directory_twins=case["flags"]["directoryTwins"],
    )
    store = {store_key(path): target for path, target in case["store"].items()}
    result = route(case["uri"], store=store, rules=RULES, flags=flags, accept=case["accept"])
    expected = case["expect"]
    if "redirect" in expected:
        assert (result.status, result.location) == (expected["redirect"]["status"], expected["redirect"]["location"])
    else:
        assert (result.status, result.uri) == (None, expected["uri"])


def test_a_key_longer_than_512_bytes_is_hashed_and_a_short_one_is_not():
    for path, hashed in GOLDEN["hashes"].items():
        assert store_key(path) == hashed
    assert store_key("/articles/short/") == "/articles/short/"
    assert store_key("/" + "x" * 511) == "/" + "x" * 511
    assert store_key("/" + "x" * 512).startswith("h:")


class RecordingStore:
    def __init__(self):
        self.puts, self.deletes, self.gets = [], [], []

    def describe_key_value_store(self, **_):
        return {"ETag": "e"}

    def update_keys(self, **arguments):
        self.puts.extend(arguments.get("Puts", []))
        self.deletes.extend(arguments.get("Deletes", []))

    def get_key(self, **arguments):
        self.gets.append(arguments["Key"])
        return {"Value": "/x/"}


def test_the_redirect_writer_hashes_a_long_key_the_way_the_edge_function_looks_it_up():
    long_path = next(path for path in GOLDEN["hashes"] if path.startswith("/articles/"))
    kvs = RecordingStore()
    writer = KeyValueStoreRedirects("arn:aws:cloudfront::0:key-value-store/x", kvs)
    writer.put_all({long_path: "/articles/short/", "/old/": "/new/"})
    writer.delete_all([long_path])
    writer.get(long_path)
    assert kvs.puts == [{"Key": GOLDEN["hashes"][long_path], "Value": "/articles/short/"}, {"Key": "/old/", "Value": "/new/"}]
    assert kvs.deletes == [{"Key": GOLDEN["hashes"][long_path]}]
    assert kvs.gets == [GOLDEN["hashes"][long_path]]
