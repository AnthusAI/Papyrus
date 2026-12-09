"""Steps for features_backend/site/edge-id-routes.feature.

Every request goes through the real CloudFront Function source (scripts/run-redirect-and-index-function.mjs runs
amplify/publication/redirect-and-index.js under Node); the Python twin is then asked the same question.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from behave import given, then, when

from papyrus_content.edge_routes import EdgeFlags, EdgeRule, route, store_key
from papyrus_content.projection.writers import KeyValueStoreRedirects

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER = REPO_ROOT / "scripts" / "run-redirect-and-index-function.mjs"
GOLDEN = json.loads((REPO_ROOT / "features_backend/fixtures/edge-routes-golden.json").read_text(encoding="utf-8"))
# The golden file's rules: a pattern redirect, then the directory rules (/x to /x/, /x.html to /x/).
RULES = GOLDEN["rules"]
MARKDOWN = "text/markdown"


class RecordingKeyValueStore:
    def __init__(self) -> None:
        self.puts: list[dict[str, str]] = []

    def describe_key_value_store(self, **_arguments):
        return {"ETag": "e"}

    def update_keys(self, **arguments):
        self.puts.extend(arguments.get("Puts", []))


def _flags(context) -> dict[str, bool]:
    return {"storyAddressId": context.edge_by_id, "negotiateMarkdown": True, "directoryTwins": True}


def _function(context, uri: str, accept: str | None = None) -> dict:
    request = {"flags": _flags(context), "rules": RULES, "store": context.edge_store, "uri": uri, "accept": accept}
    done = subprocess.run(["node", str(RUNNER)], input=json.dumps(request), capture_output=True, text=True, check=True)
    context.edge_asked = (uri, accept)
    context.edge_response = json.loads(done.stdout)
    return context.edge_response


@given("a site that publishes Markdown twins in directory style")
def step_directory_site(context):
    context.edge_store = {}
    context.edge_by_id = False


@given("the edge serves Story addresses by id")
def step_edge_by_id(context):
    context.edge_by_id = True


@given("the edge does not serve Story addresses by id")
def step_edge_not_by_id(context):
    context.edge_by_id = False


@given('the edge store holds "{path}" for "{target}"')
def step_store_holds(context, path, target):
    context.edge_store[store_key(path)] = target


@when('a reader requests "{uri}"')
def step_reader_requests(context, uri):
    _function(context, uri)


@when('an agent requests "{uri}" asking for Markdown')
def step_agent_requests(context, uri):
    _function(context, uri, MARKDOWN)


@then('the edge serves "{uri}"')
def step_edge_serves(context, uri):
    response = context.edge_response
    assert "statusCode" not in response, f"expected a page, got a redirect: {response}"
    assert response["uri"] == uri, f"the edge served {response['uri']!r}, not {uri!r}"


@then('the edge redirects permanently to "{target}"')
def step_edge_redirects(context, target):
    response = context.edge_response
    assert response.get("statusCode") == 301, f"expected a 301, got {response}"
    assert response["headers"]["location"]["value"] == target


@then("the Python twin answers the same")
def step_twin_answers_the_same(context):
    uri, accept = context.edge_asked
    store = {key: target for key, target in context.edge_store.items()}
    flags = EdgeFlags(story_address_id=context.edge_by_id, negotiate_markdown=True, directory_twins=True)
    twin = route(uri, store=store, rules=tuple(EdgeRule.from_wire(rule) for rule in RULES), flags=flags, accept=accept)
    response = context.edge_response
    if "statusCode" in response:
        assert (twin.status, twin.location) == (response["statusCode"], response["headers"]["location"]["value"])
    else:
        assert (twin.status, twin.uri) == (None, response["uri"])


@when('the redirect writer saves a redirect for a path of 600 characters to "{target}"')
def step_writer_saves_long(context, target):
    context.edge_long_path = "/articles/" + "a" * 589 + "/"
    assert len(context.edge_long_path) == 600
    kvs = RecordingKeyValueStore()
    KeyValueStoreRedirects("arn:aws:cloudfront::0:key-value-store/x", kvs).put_all({context.edge_long_path: target})
    context.edge_written = kvs.puts
    context.edge_store = {entry["Key"]: entry["Value"] for entry in kvs.puts}


@then('the store key written is "h:" and 64 hex characters, never the path')
def step_key_is_hashed(context):
    assert len(context.edge_written) == 1
    key = context.edge_written[0]["Key"]
    assert re.fullmatch(r"h:[0-9a-f]{64}", key), key
    assert key != context.edge_long_path


@then('the edge redirects that path permanently to "{target}"')
def step_edge_redirects_long(context, target):
    _function(context, context.edge_long_path)
    step_edge_redirects(context, target)


@then("the edge store key for a short path is the path itself")
def step_short_key(context):
    assert store_key("/articles/short/") == "/articles/short/"
