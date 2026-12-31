from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.announcements import drafting  # noqa: E402
from papyrus_content.announcements.eligibility import StoryFacts  # noqa: E402
from papyrus_content.announcements.linkedin_account import ORGANIZATION, access_token_name  # noqa: E402
from papyrus_content.announcements.linkedin_fakes import SIXTY_DAYS, LinkedInWorld  # noqa: E402
from papyrus_content.announcements.post_shape import LINKEDIN_SHAPE, X_SHAPE  # noqa: E402
from papyrus_content.announcements.x_account import AnnouncementError  # noqa: E402

REDIRECT = "https://mom.example/newsroom/settings/announcements/linkedin/callback"
STORY = StoryFacts(lineage_id="L1", item_id="I1", version_number=1, story_type="article", section=None, published=True, retired=False, stars=4, title="Agents arrive",
                   dek="A look at what changed.", summary="Agents now run unattended.", body="Agents now run unattended.", path="/articles/1/agents")


def supports_everything(claim, cited, info=None):
    return {"verdict": "supported", "quotes": [claim], "explanation": "", "attribution_lost": False, "claim_is_only_about_source_limits": False}


@given('a site "{site}" with a fake LinkedIn and encrypted parameter storage')
def step_site(context, site):
    context.site_id = site
    context.world = LinkedInWorld(site)
    context.shown = []
    context.refusal = None


@given("the owner saved the LinkedIn app's keys")
def step_saved_keys(context):
    context.shown.append(context.world.accounts.save_app("client-1", "secret-1", "the owner"))


@given('the owner chose the company page "{page}" as the author')
def step_chose_page(context, page):
    context.shown.append(context.world.accounts.set_author(ORGANIZATION, page, "the owner"))


@when('the owner saves the LinkedIn app\'s client id "{client_id}" and client secret "{secret}"')
def step_save_keys(context, client_id, secret):
    context.shown.append(context.world.accounts.save_app(client_id, secret, "the owner"))


def connect(context, scope=None, refresh=False):
    world = context.world
    begun = world.accounts.begin(REDIRECT)
    context.asked_scope = parse_qs(urlsplit(begun["authorizeUrl"]).query)["scope"][0]
    world.linkedin.tokens["scope"] = scope or context.asked_scope
    if refresh:
        world.linkedin.tokens.update(refresh_token="refresh-1", refresh_token_expires_in=365 * 86400)
    try:
        context.shown.append(world.accounts.complete("code-1", begun["state"], REDIRECT, "the owner"))
    except AnnouncementError as refused:
        context.refusal = refused


@when("the owner connects LinkedIn and approves")
def step_connect(context):
    connect(context)


@when('the owner connects LinkedIn and LinkedIn grants only "{scope}"')
def step_connect_limited(context, scope):
    connect(context, scope=scope)


@given("a connected company page whose LinkedIn gave no refresh token")
def step_connected_without_refresh(context):
    step_saved_keys(context)
    step_chose_page(context, "5515715")
    connect(context)


@given("a connected company page whose LinkedIn gave a refresh token")
def step_connected_with_refresh(context):
    step_saved_keys(context)
    step_chose_page(context, "5515715")
    connect(context, refresh=True)


@when("{days:d} days pass")
def step_days_pass(context, days):
    context.world.clock.now += days * 86400


@when("a post asks for the access token")
def step_asks_for_token(context):
    context.world.linkedin.tokens = {"access_token": "access-2", "expires_in": SIXTY_DAYS, "scope": "w_organization_social"}
    try:
        context.token = context.world.accounts.access_token()
    except AnnouncementError as refused:
        context.refusal = refused


@then('the connection shows the client id "{client_id}" and says the secret is saved')
def step_shows_client_id(context, client_id):
    status = context.world.accounts.status()
    assert status["clientId"] == client_id and status["secretSaved"] is True, status


@then('no answer shown to the owner contains "{secret}"')
def step_no_secret(context, secret):
    assert secret not in json.dumps(context.shown) and secret not in json.dumps(context.world.accounts.status())


@then('the secret is stored at "{name}"')
def step_secret_stored(context, name):
    assert name in context.world.parameters.values, sorted(context.world.parameters.values)


@then('the permission asked for was "{scope}"')
def step_scope_asked(context, scope):
    assert context.asked_scope == scope, context.asked_scope


@then('the connection shows the author "{urn}" as connected')
def step_author_connected(context, urn):
    status = context.world.accounts.status()
    assert status["authorUrn"] == urn and status["connection"] == "connected", status


@then('the access token is stored at "{name}"')
def step_access_token_stored(context, name):
    assert name == access_token_name("mom", "5515715") and name in context.world.parameters.values


@then('the connection is refused saying LinkedIn did not grant "{scope}"')
def step_refused_scope(context, scope):
    assert context.refusal is not None and context.refusal.code == "scopes_missing" and scope in context.refusal.message, context.refusal


@then("the connection says {days:d} days of access are left")
def step_days_left(context, days):
    assert context.world.accounts.status()["accessDaysLeft"] == days


@then("the connection warns the owner to sign in to LinkedIn again")
def step_warns(context):
    assert "sign in to LinkedIn again" in (context.world.accounts.status()["warning"] or "")


@then("the request is refused saying the connection needs to be made again")
def step_needs_again(context):
    assert context.refusal is not None and context.refusal.code == "needs_reconnecting", context.refusal


@then("announcements are paused as disconnected")
def step_paused(context):
    assert context.world.pauses.reasons == ["disconnected"]


@then("the post gets a new access token")
def step_new_token(context):
    assert context.token == "access-2"


@when("a draft for LinkedIn is prepared")
def step_prepare_draft(context):
    context.system, _ = drafting.prompt(STORY, "Voice: plain.", shape=LINKEDIN_SHAPE)
    context.link = LINKEDIN_SHAPE.tagged_link("https://mom.example/articles/1/agents")


@then("the model is told the post must be at most {limit:d} characters")
def step_told_limit(context, limit):
    assert f"be at most {limit} characters" in context.system, context.system


@then('the draft\'s link carries "{tag}"')
def step_link_tag(context, tag):
    assert tag in context.link, context.link


@when("a draft of {length:d} characters is checked for LinkedIn and for X")
def step_checked_both(context, length):
    words = ("Agents now run unattended. " * 30)[:length].strip()
    context.checks = {}
    for shape in (LINKEDIN_SHAPE, X_SHAPE):
        draft = drafting.draft_announcement(STORY, shape.tagged_link("https://mom.example/articles/1/agents"), guidelines="Voice: plain.",
                                            llm=lambda system, user, schema: {"text": words, "hashtags": []}, judge=supports_everything, shape=shape)
        context.checks[shape.channel] = {check["name"]: check["passed"] for check in draft.checks}


@then("its length check passes on LinkedIn")
def step_passes_linkedin(context):
    assert context.checks["linkedin"]["length"] is True


@then("its length check fails on X")
def step_fails_x(context):
    assert context.checks["x"]["length"] is False


def function_answer(context, operation, groups, payload):
    from papyrus_content.announcements.linkedin_actions import handle_linkedin

    return handle_linkedin(operation, payload, groups, "someone", context.world.accounts)


@when("an editor asks the function to save the LinkedIn app keys")
def step_editor_saves(context):
    context.function_answer = function_answer(context, "announcementsLinkedInSaveApp", ["editor"], {"clientId": "client-1", "clientSecret": "secret-1"})


@then('the function refuses with "{message}"')
def step_function_refuses(context, message):
    assert context.function_answer["ok"] is False and context.function_answer["message"] == message, context.function_answer


@then("an editor can read the LinkedIn connection through the function")
def step_editor_reads(context):
    assert function_answer(context, "announcementsLinkedInStatus", ["editor"], {})["ok"] is True


@when('an admin asks the function to save the LinkedIn app keys "{client_id}" and "{client_secret}"')
def step_admin_saves(context, client_id, client_secret):
    context.function_answer = function_answer(context, "announcementsLinkedInSaveApp", ["admin"], {"clientId": client_id, "clientSecret": client_secret})


@then('the function\'s answer holds no "{secret}"')
def step_answer_no_secret(context, secret):
    assert context.function_answer["ok"] is True and secret not in json.dumps(context.function_answer), context.function_answer


def linkedin_world_for_the_wake(context, mode, connected, page):
    from dataclasses import replace

    from papyrus_content.announcements.linkedin_settings import connection_of, settings_of
    from features_backend.steps import announcements_steps as steps

    context.linkedin_status = {"mode": mode, "modeSince": "", "paused": False,
                               **({"connection": "connected", "authorType": "organization", "authorId": page, "authorUrn": f"urn:li:organization:{page}"} if connected
                                  else {"connection": "not_connected"})}
    context.other_channel_services = (replace(steps.xservices(context), settings=lambda: settings_of(context.functions.read(), context.linkedin_status),
                                              connection=lambda: connection_of(context.linkedin_status), shape=LINKEDIN_SHAPE, activity=None, hashtags=None),)


@given('LinkedIn is connected as the company page "{page}" and its mode is {mode}')
def step_linkedin_for_wake(context, page, mode):
    linkedin_world_for_the_wake(context, mode, True, page)


@given("LinkedIn is not connected and its mode is {mode}")
def step_linkedin_not_connected(context, mode):
    linkedin_world_for_the_wake(context, mode, False, "")


def rows_on(context, channel):
    return [dict(row) for row in context.backend.rows("Delivery") if row["channel"] == channel]


@then('the Announcement has a Delivery on the channel "{channel}" at all')
def step_has_delivery(context, channel):
    assert rows_on(context, channel), f"no {channel} Delivery; the wake said {getattr(context.last, 'notes', None)} {context.failure!r}"


@then('the Announcement has no Delivery on the channel "{channel}"')
def step_has_no_delivery(context, channel):
    assert not rows_on(context, channel), rows_on(context, channel)


@then('the Announcement has a Delivery for the account "{account}" on the channel "{channel}"')
def step_has_delivery_for_account(context, account, channel):
    rows = rows_on(context, channel)
    assert rows and rows[0].get("accountId") == account, (rows, getattr(context.last, "notes", None), context.failure)


@then('the LinkedIn Delivery\'s link carries "{fragment}"')
def step_link_carries(context, fragment):
    row = rows_on(context, "linkedin")[0]
    assert fragment in context.deliveries.text(row), context.deliveries.text(row)


@given('LinkedIn\'s mode began at "{moment}"')
def step_mode_began(context, moment):
    context.linkedin_status["modeSince"] = moment


@given("LinkedIn is paused")
def step_linkedin_paused(context):
    context.linkedin_status["paused"] = True


class FakeLinkedInSender:
    def __init__(self):
        self.submitted = []

    def submit(self, *, account_id, event_id, text, url, title="", description="", image=None, image_required=False):
        self.submitted.append({"accountId": account_id, "eventId": event_id, "text": text, "title": title, "description": description, "url": url})

    def delivery(self, event_id):
        from papyrus_content.announcements.channel import SENT, DeliveryView

        known = [entry for entry in self.submitted if entry["eventId"] == event_id]
        return DeliveryView(status=SENT, post_id="urn:li:share:7001", cost="0", reason=None, attempts=1, withdrawn_by=None, withdrawn_at=None, posts=(), ambiguous=False) if known else None


def send_due_on_linkedin(context, sender):
    from papyrus_content.announcements.channel import ChannelNotAvailable
    from papyrus_content.announcements.link_guard import VerifiedShare
    from papyrus_content.announcements.linkedin_delivery import send_due_linkedin

    context.sender = sender
    context.send_refusal = None
    patcher = patch("papyrus_content.announcements.linkedin_delivery.copy_edit_for", lambda client: lambda row, posts: [])
    patcher.start()
    context.add_cleanup(patcher.stop)
    try:
        context.sent_on_linkedin = send_due_linkedin(
            context.deliveries, lambda: context.linkedin_status, sender, context.now,
            link_guard=lambda row, text: VerifiedShare(canonical_url="https://mom.example/articles/1/agents", image={"url": "https://mom.example/share.jpg", "sha256": "0" * 64, "contentType": "image/jpeg", "size": 1000}, title="Agents are here", description="A look at what changed."))
    except ChannelNotAvailable as refused:
        context.send_refusal = refused


@when("the deliver side sends what is due on LinkedIn")
def step_send_due_linkedin(context):
    send_due_on_linkedin(context, FakeLinkedInSender())


@when("the deliver side sends what is due on LinkedIn at a site with no LinkedIn sender")
def step_send_due_without_sender(context):
    send_due_on_linkedin(context, None)


@then("LinkedIn was handed exactly one post as the company page with the Story's title")
def step_one_post(context):
    assert len(context.sender.submitted) == 1, context.sender.submitted
    handed = context.sender.submitted[0]
    assert handed["accountId"] == "urn:li:organization:5515715" and handed["title"] == "Agents are here" and "utm_source=linkedin" in handed["text"], handed


@then("the LinkedIn Delivery is sent and points at its post")
def step_delivery_sent(context):
    row = context.deliveries.get(rows_on(context, "linkedin")[0]["id"])
    assert row["state"] == "sent", row["state"]
    assert "linkedin.com/feed/update/urn:li:share:7001" in str(row.get("url") or row.get("providerUrl") or row), row


@then("LinkedIn was handed nothing")
def step_handed_nothing(context):
    assert getattr(context, "sender", None) is None or context.sender.submitted == [], context.sender.submitted


@then('the send is refused saying "{words}"')
def step_refused_saying(context, words):
    assert context.send_refusal is not None and words in str(context.send_refusal), context.send_refusal
