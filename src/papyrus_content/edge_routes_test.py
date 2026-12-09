from __future__ import annotations

import json
from pathlib import Path

import pytest

from papyrus_content import edge_routes
from papyrus_content.edge_routes import EdgeFlags, EdgeRule, route

GOLDEN = json.loads((Path(__file__).resolve().parents[2] / "features_backend/fixtures/edge-routes-golden.json").read_text(encoding="utf-8"))
RULES = tuple(EdgeRule.from_wire(rule) for rule in GOLDEN["rules"])


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[case["name"] for case in GOLDEN["cases"]])
def test_the_python_twin_routes_every_golden_case_as_the_edge_function_does(case):
    flags = EdgeFlags(
        story_address_id=case["flags"]["storyAddressId"],
        negotiate_markdown=case["flags"]["negotiateMarkdown"],
        directory_twins=case["flags"]["directoryTwins"],
    )
    result = route(case["uri"], rules=RULES, flags=flags, accept=case["accept"])
    expected = case["expect"]
    if "redirect" in expected:
        assert (result.status, result.location) == (expected["redirect"]["status"], expected["redirect"]["location"])
    else:
        assert (result.status, result.uri) == (None, expected["uri"])


def test_the_edge_twin_has_no_redirect_store():
    assert not hasattr(edge_routes, "store_key")
    assert not hasattr(edge_routes, "RedirectLookup")
