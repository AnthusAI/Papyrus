"""Steps for features_backend/site/edge-id-routes.feature.

Every viewer request goes through the real CloudFront Function source (it has no id route) (scripts/run-redirect-and-index-function.mjs runs
amplify/publication/redirect-and-index.js under Node); the Python twin is then asked the same question.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from behave import given, then, when

from papyrus_content.edge_routes import EdgeFlags, EdgeRule, route

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER = REPO_ROOT / "scripts" / "run-redirect-and-index-function.mjs"
GOLDEN = json.loads((REPO_ROOT / "features_backend/fixtures/edge-routes-golden.json").read_text(encoding="utf-8"))
# The golden file's rules: a pattern redirect, then the directory rules (/x to /x/, /x.html to /x/).
RULES = GOLDEN["rules"]
MARKDOWN = "text/markdown"


def _flags(context) -> dict[str, bool]:
    return {"negotiateMarkdown": True, "directoryTwins": True}


def _function(context, uri: str, accept: str | None = None) -> dict:
    request = {"flags": _flags(context), "rules": RULES, "uri": uri, "accept": accept}
    done = subprocess.run(["node", str(RUNNER)], input=json.dumps(request), capture_output=True, text=True, check=True)
    context.edge_asked = (uri, accept)
    context.edge_response = json.loads(done.stdout)
    return context.edge_response


@given("a site that publishes Markdown twins in directory style")
def step_directory_site(context):
    context.edge_asked = None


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
    flags = EdgeFlags(story_address_id=False, negotiate_markdown=True, directory_twins=True)
    twin = route(uri, rules=tuple(EdgeRule.from_wire(rule) for rule in RULES), flags=flags, accept=accept)
    response = context.edge_response
    if "statusCode" in response:
        assert (twin.status, twin.location) == (response["statusCode"], response["headers"]["location"]["value"])
    else:
        assert (twin.status, twin.uri) == (None, response["uri"])


@when("a reader requests a path of 600 characters")
def step_reader_requests_long(context):
    context.edge_long_path = "/articles/" + "a" * 589 + "/"
    assert len(context.edge_long_path) == 600
    _function(context, context.edge_long_path)


@then("the edge answers with no redirect")
def step_no_redirect(context):
    assert "statusCode" not in context.edge_response, f"expected no redirect, got {context.edge_response}"


@then("the edge function source has no KeyValueStore, no store lookup and no hashing")
def step_no_store_in_source(context):
    source = (REPO_ROOT / "amplify" / "publication" / "redirect-and-index.js").read_text(encoding="utf-8")
    for word in ("cloudfront", "kvs", "KeyValueStore", "storeKey", "crypto", "await"):
        assert word not in source, f"the edge function still mentions {word!r}"


@then("the edge function source has no id route")
def step_no_id_route(context):
    source = (REPO_ROOT / "amplify" / "publication" / "redirect-and-index.js").read_text(encoding="utf-8")
    for word in ("storyAddress", "idRoute", "publicIdPattern", "PAPYRUS_STORY_ADDRESS_ID"):
        assert word not in source, f"the viewer function still mentions {word!r}"


@when('the origin-request routing is asked for "{uri}"')
def step_origin_request(context, uri):
    flags = EdgeFlags(story_address_id=True, negotiate_markdown=False, directory_twins=True)
    context.origin_result = route(uri, rules=(), flags=flags)


@then('it serves "{uri}"')
def step_it_serves(context, uri):
    result = context.origin_result
    assert result.status is None, f"expected a page, got a redirect: {result}"
    assert result.uri == uri, f"the routing served {result.uri!r}, not {uri!r}"
