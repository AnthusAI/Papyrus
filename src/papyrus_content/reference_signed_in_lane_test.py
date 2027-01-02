"""The signed-in CLI lane and References: the site's own one-publication declaration (PPY-2602b8) and decisions made as the signed-in person (PPY-a14b5a)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from . import env, grammar_cli, site_document
from .mcp_reference_curation_test import AGENT, EDITOR, Site
from .command_runner import StaffReads, ToolForbidden
from .story_provenance import editing_as

VERB = SimpleNamespace(route="references:list")
REVISION = {"lineageId": "ref", "expectedCurrentVersionId": "ref-v1", "expectedRevision": "2026-12-07T10:00:00Z"}
CLAUDE = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": "Claude", "modelName": "m", "modelVersionStatus": "unavailable"}


def person(site, **flags):
    return StaffReads(site, decides_as_signed_in_person=True, **flags)


def names(site):
    return [name for name, _ in site.sent]


# --- PPY-a14b5a: the signed-in lane decides as the person, through the direct routes ---

def test_a_signed_in_agent_session_approves_through_the_persons_direct_route_with_a_via_label():
    site = Site()
    with editing_as(CLAUDE):
        answer = person(site).reference_approve(AGENT, decision="accept", **REVISION)
    assert names(site) == ["ReviewReference"] and answer["reference"]["curationStatus"] == "accepted"
    assert site.sent[0][1]["agentLabel"] == "Claude"
    assert "expectedRevision" not in site.sent[0][1]   # the agent route's condition is not part of the person's route


def test_a_signed_in_person_rejects_with_a_reason_and_no_via_label():
    site = Site()
    person(site).reference_reject(EDITOR, decision="reject", note="Off topic", reasonCode="out_of_scope", **REVISION)
    assert site.sent[0][1]["agentLabel"] is None and site.sent[0][1]["reasonCode"] == "out_of_scope"


def test_a_signed_in_agent_session_rates_through_set_reference_stars():
    site = Site(status="accepted")
    with editing_as(CLAUDE):
        answer = person(site).reference_set_rating(AGENT, stars=4, **REVISION)
    assert names(site) == ["SetReferenceStars"] and answer["reference"]["starRating"] == 4
    assert site.sent[0][1] == {"referenceId": "ref-v1", "stars": 4, "agentLabel": "Claude"}


def test_a_signed_in_session_clears_a_rating_by_sending_no_stars():
    site = Site(status="accepted", stars=3)
    person(site).reference_clear_rating(EDITOR, **REVISION)
    assert names(site) == ["SetReferenceStars"] and site.sent[0][1]["stars"] is None


def test_a_stale_card_is_still_refused_before_anything_is_sent():
    from .command_runner import StaleRevision

    site = Site()
    with pytest.raises(StaleRevision):
        person(site).reference_set_rating(EDITOR, stars=4, **{**REVISION, "expectedRevision": "2026-01-01T00:00:00Z"})
    assert site.sent == []


def test_the_hosted_agent_client_keeps_the_agent_routes():
    decided, rated = Site(), Site(status="accepted")
    StaffReads(decided).reference_approve(AGENT, decision="accept", **REVISION)
    StaffReads(rated).reference_set_rating(AGENT, stars=2, **REVISION)
    assert names(decided) == ["AgentReviewReference"] and names(rated) == ["AgentReferenceStars"]


# --- PPY-2602b8: the CLI takes the one-publication declaration from the site's own file, never from a flag ---

class TenantClient(Site):
    endpoint = "https://api.example.test/graphql"

    def __init__(self):
        super().__init__()
        self.tenant_id = "machines-on-machines"


def test_the_signed_in_cli_hands_the_sites_declaration_to_the_reference_scope(monkeypatch):
    asked = []
    monkeypatch.setattr(env, "site_single_publication", lambda endpoint=None: asked.append(endpoint) or True)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    staff = grammar_cli._staff(TenantClient(), VERB)
    assert staff.single_publication is True and staff.decides_as_signed_in_person is True and asked == [TenantClient.endpoint]
    staff._reference_scope()   # no refusal


def test_a_tenant_site_that_does_not_declare_still_refuses_references(monkeypatch):
    monkeypatch.setattr(env, "site_single_publication", lambda endpoint=None: False)
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    staff = grammar_cli._staff(TenantClient(), VERB)
    with pytest.raises(ToolForbidden, match="tenant ownership key"):
        staff._reference_scope()


def test_the_iam_lane_takes_the_named_sites_declaration_but_never_decides_as_a_signed_in_person(monkeypatch):
    # The declaration is the site's own public file; the site selection answers it for the site the operator named (`--site`, PAPYRUS_SITE) and False when none is named.
    asked = []
    monkeypatch.setattr(env, "site_single_publication", lambda endpoint=None: asked.append(endpoint) or True)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    staff = grammar_cli._staff(TenantClient(), VERB)
    assert staff.single_publication is True and asked == [TenantClient.endpoint]
    assert staff.decides_as_signed_in_person is False


def test_the_iam_lane_without_a_named_site_declares_nothing(monkeypatch):
    monkeypatch.setattr(env, "site_single_publication", lambda endpoint=None: False)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    staff = grammar_cli._staff(TenantClient(), VERB)
    assert staff.single_publication is False and staff.decides_as_signed_in_person is False


def test_an_untenanted_site_never_asks_for_a_declaration(monkeypatch):
    monkeypatch.setattr(env, "site_single_publication", lambda endpoint=None: pytest.fail("no tenant, nothing to declare"))
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    client = Site()
    staff = grammar_cli._staff(client, VERB)
    assert staff.single_publication is False
    staff._reference_scope()   # no tenant: nothing to refuse


@pytest.mark.parametrize("document, expected", [
    ({"tenant_id": "alpha", "single_publication": True}, {"tenant_id": "alpha", "single_publication": True}),
    ({"tenant_id": "alpha", "single_publication": False}, {"tenant_id": "alpha", "single_publication": False}),
    ({"tenant_id": "alpha", "single_publication": "true"}, {"tenant_id": "alpha"}),
    ({"tenant_id": "alpha", "single_publication": 1}, {"tenant_id": "alpha"}),
    ({"single_publication": True}, {}),
])
def test_the_site_file_carries_only_a_real_boolean_declaration_beside_a_tenant(document, expected):
    assert site_document.parse(json.dumps(document).encode()) == expected
