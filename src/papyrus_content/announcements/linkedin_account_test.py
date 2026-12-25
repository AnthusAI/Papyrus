from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from papyrus_content.announcements.linkedin_account import ORGANIZATION, PERSON, LinkedInRefusedAnswer, access_token_name, callback_address, refresh_token_name
from papyrus_content.announcements.linkedin_fakes import SIXTY_DAYS, LinkedInWorld
from papyrus_content.announcements.x_account import CONNECTED, NEEDS_RECONNECTING, AnnouncementError

SITE = "mom"


@pytest.fixture
def world():
    return LinkedInWorld(SITE)


def connected_page(world, **token_changes):
    world.accounts.save_app("client-1", "secret-1", "ryan")
    world.accounts.set_author(ORGANIZATION, "5515715", "ryan")
    begun = world.accounts.begin("https://site.example/newsroom/cb")
    world.linkedin.tokens.update(token_changes)
    return world.accounts.complete("code-1", begun["state"], "https://site.example/newsroom/cb", "ryan")


def test_the_secret_is_stored_only_in_the_parameter_store_and_never_shown(world):
    status = world.accounts.save_app("client-1", "secret-1", "ryan")
    assert world.parameters.values["/papyrus/mom/announcements/linkedin/client-secret"] == "secret-1"
    assert "secret-1" not in json.dumps(status) and status["secretSaved"] is True and status["clientId"] == "client-1"


def test_both_keys_are_required(world):
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.save_app("client-1", "  ", "ryan")
    assert refused.value.code == "app_keys_missing"


def test_a_company_page_needs_its_numeric_id(world):
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.set_author(ORGANIZATION, "my-company", "ryan")
    assert refused.value.code == "organization_id_invalid"


def test_the_authorize_address_asks_for_the_company_page_permission(world):
    world.accounts.save_app("client-1", "secret-1", "ryan")
    world.accounts.set_author(ORGANIZATION, "5515715", "ryan")
    begun = world.accounts.begin("https://site.example/newsroom/cb")
    query = parse_qs(urlsplit(begun["authorizeUrl"]).query)
    assert query["scope"] == ["w_organization_social"] and query["client_id"] == ["client-1"] and query["state"] == [begun["state"]]


def test_a_member_asks_for_the_member_permission_and_is_identified_by_linkedin(world):
    world.accounts.save_app("client-1", "secret-1", "ryan")
    world.accounts.set_author(PERSON, None, "ryan")
    begun = world.accounts.begin("https://site.example/newsroom/cb")
    assert parse_qs(urlsplit(begun["authorizeUrl"]).query)["scope"] == ["w_member_social openid profile"]
    world.linkedin.tokens["scope"] = "w_member_social openid profile"
    status = world.accounts.complete("code-1", begun["state"], "https://site.example/newsroom/cb", "ryan")
    assert status["authorUrn"] == "urn:li:person:member-77"


def test_a_state_that_did_not_start_here_is_refused(world):
    world.accounts.save_app("client-1", "secret-1", "ryan")
    world.accounts.set_author(ORGANIZATION, "5515715", "ryan")
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.complete("code-1", "forged.state", "https://site.example/newsroom/cb", "ryan")
    assert refused.value.code == "state_mismatch"


def test_a_missing_permission_is_named(world):
    world.accounts.save_app("client-1", "secret-1", "ryan")
    world.accounts.set_author(ORGANIZATION, "5515715", "ryan")
    begun = world.accounts.begin("https://site.example/newsroom/cb")
    world.linkedin.tokens["scope"] = "r_liteprofile"
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.complete("code-1", begun["state"], "https://site.example/newsroom/cb", "ryan")
    assert refused.value.code == "scopes_missing" and "w_organization_social" in refused.value.message


def test_connecting_stores_the_token_and_reports_the_author_without_secrets(world):
    status = connected_page(world)
    assert status["connection"] == CONNECTED and status["authorUrn"] == "urn:li:organization:5515715" and status["accessDaysLeft"] == 60
    assert json.loads(world.parameters.values[access_token_name(SITE, "5515715")])["token"] == "access-1"
    assert "access-1" not in json.dumps(status)


def test_without_a_refresh_token_the_owner_is_warned_before_access_ends(world):
    connected_page(world)
    assert world.accounts.status()["warning"] is None
    world.clock.now += 55 * 86400
    status = world.accounts.status()
    assert status["accessDaysLeft"] == 5 and "sign in to LinkedIn again" in status["warning"] and status["refreshesItself"] is False


def test_an_expired_token_with_no_refresh_token_needs_signing_in_again_and_pauses(world):
    connected_page(world)
    world.clock.now += SIXTY_DAYS + 1
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.access_token()
    assert refused.value.code == "needs_reconnecting"
    assert world.connection.row["status"] == NEEDS_RECONNECTING and world.pauses.reasons == ["disconnected"]


def test_an_expired_token_is_refreshed_when_linkedin_issued_a_refresh_token(world):
    connected_page(world, refresh_token="refresh-1", refresh_token_expires_in=365 * 86400)
    assert world.parameters.values[refresh_token_name(SITE, "5515715")] == "refresh-1"
    assert world.accounts.status()["refreshesItself"] is True
    world.clock.now += SIXTY_DAYS + 1
    world.linkedin.tokens = {"access_token": "access-2", "expires_in": SIXTY_DAYS, "scope": "w_organization_social"}
    assert world.accounts.access_token() == "access-2"
    assert world.linkedin.form_calls[-1]["grant_type"] == "refresh_token"


def test_a_refused_refresh_needs_signing_in_again(world):
    connected_page(world, refresh_token="refresh-1", refresh_token_expires_in=365 * 86400)
    world.clock.now += SIXTY_DAYS + 1
    world.linkedin.refusal = LinkedInRefusedAnswer(400, json.dumps({"error_description": "The refresh token has expired"}))
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.access_token()
    assert "expired" in refused.value.message and world.connection.row["status"] == NEEDS_RECONNECTING


def test_disconnecting_forgets_the_tokens_and_pauses(world):
    connected_page(world, refresh_token="refresh-1")
    status = world.accounts.disconnect("ryan")
    assert status["connection"] == "not_connected" and access_token_name(SITE, "5515715") not in world.parameters.values
    assert refresh_token_name(SITE, "5515715") not in world.parameters.values and world.pauses.reasons == ["disconnected"]


def test_the_callback_address_the_owner_registers_at_linkedin():
    assert callback_address("https://site.example/", "/newsroom") == "https://site.example/newsroom/settings/announcements/linkedin/callback"


def test_mode_is_off_until_chosen_and_needs_a_connection():
    world = LinkedInWorld()
    assert world.accounts.status()["mode"] == "off"
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.set_mode("dry_run", "ryan")
    assert refused.value.code == "account_needed"
    assert world.accounts.set_mode("off", "ryan")["mode"] == "off"


def test_linkedin_running_out_of_access_pauses_only_linkedin():
    from .linkedin_account import ConnectionRowPauses

    world = LinkedInWorld()
    pauses = ConnectionRowPauses(world.connection)
    pauses.pause("disconnected", "The LinkedIn author was disconnected.", "ryan", "2026-12-24T00:00:00Z")
    assert world.accounts.status()["paused"] is True
    pauses.resume_if("disconnected")
    assert world.accounts.status()["paused"] is False


def connected_world():
    world = LinkedInWorld()
    world.accounts.save_app("client-1", "secret-1", "ryan")
    world.accounts.set_author(ORGANIZATION, "5515715", "ryan")
    begun = world.accounts.begin("https://mom.example/callback")
    world.accounts.complete("code-1", begun["state"], "https://mom.example/callback", "ryan")
    return world


def test_on_is_refused_until_the_site_has_a_sender_and_says_why():
    from .linkedin_account import sender_installed_name

    world = connected_world()
    with pytest.raises(AnnouncementError) as refused:
        world.accounts.set_mode("on", "ryan")
    assert refused.value.code == "sender_missing"
    assert world.accounts.set_mode("dry_run", "ryan")["mode"] == "dry_run"
    world.parameters.put(sender_installed_name("mom"), "installed")
    assert world.accounts.set_mode("on", "ryan")["mode"] == "on"


def test_the_time_a_mode_began_moves_only_when_the_mode_changes():
    world = connected_world()
    first = world.accounts.set_mode("dry_run", "ryan")["modeSince"]
    world.clock.now += 100
    assert world.accounts.set_mode("dry_run", "ryan")["modeSince"] == first
    assert world.accounts.set_mode("off", "ryan")["modeSince"] != first
