"""Share a Story by URL (features_backend/story-share-links.feature). Real code, a fixture site, an in-memory data API and S3."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import story_share_commands  # noqa: E402
from papyrus_content.operator_errors import OperatorError  # noqa: E402
from papyrus_content.projection.engine import project_all, reconcile  # noqa: E402
from papyrus_content.publishing import publish_item  # noqa: E402
from papyrus_content.story_reporting import move_story_stage, save_story_version  # noqa: E402
from papyrus_content.story_share_render import BAND_ATTRIBUTE  # noqa: E402
from papyrus_content.story_share_view import view_signed_in  # noqa: E402
from papyrus_content.story_shares import ANONYMOUS, ShareRefused, hash_token, list_shares, revoke_share, story_events  # noqa: E402
from procedures.newsroom.tests.test_story_shares import (  # noqa: E402
    EDITOR,
    LATER,
    MEDIA_BUCKET,
    NOW,
    READER,
    SITE_BUCKET,
    World,
    share,
    story,
)

UNAVAILABLE = {"state": "unavailable"}


def token_of(context, name="main"):
    return context.tokens[name]


@given("a site with a published Story, an editor and a bucket")
def site(context):
    context.w = World()
    context.add_cleanup(context.w.cleanup)
    context.tokens, context.refused = {}, None


@given('a draft Story "Lower fords" that is not published')
def draft(context):
    context.lineage = story(context.w, "lower-fords", "The river negotiates with the valley.\n")


@given("the editor shares the draft with anyone with the link")
@when("the editor shares the draft with anyone with the link")
def share_anyone(context):
    context.s3_writes_before = len(context.w.s3.writes)
    made = share(context.w, context.lineage)
    context.tokens["main"], context.share_id = made["token"], made["share"]["shareId"]


@given("the editor shares the draft with anyone with the link for 7 days")
def share_seven(context):
    made = share(context.w, context.lineage, days=7)
    context.tokens["main"], context.share_id = made["token"], made["share"]["shareId"]


@when("the editor shares the draft with only people signed in to the newsroom")
def share_signed_in(context):
    context.s3_writes_before = len(context.w.s3.writes)
    context.tokens["main"] = share(context.w, context.lineage, viewers="signed-in")["token"]


@then("the site's bucket holds the page only under drafts/<token>/ and every object is no-store")
def only_drafts(context):
    token = token_of(context)
    keys = context.w.s3.keys(SITE_BUCKET)
    assert keys == [f"drafts/{token}/index.html"]
    assert all(context.w.s3.objects[(SITE_BUCKET, key)]["CacheControl"] == "no-store" for key in keys)


@then("the page is the site's own public layout with the draft's text and links of the site's own")
def public_layout(context):
    page = context.w.page(token_of(context))
    assert 'class="markus-site-masthead"' in page and "The river negotiates with the valley." in page
    assert 'href="/essays/"' in page and "ledger.example.org" not in page


@then('the page carries a DRAFT band with an icon and the word DRAFT and the title starts with "DRAFT: "')
def band(context):
    page = context.w.page(token_of(context))
    start = page.index(BAND_ATTRIBUTE)
    band_html = page[start : page.index("</div>", start)]
    assert "<svg" in band_html and ">DRAFT<" in band_html and "<title>DRAFT: " in page


@then("the page asks not to be indexed and has no canonical address, analytics or consent banner")
def no_index(context):
    page = context.w.page(token_of(context))
    assert 'content="noindex, nofollow"' in page
    for absent in ('rel="canonical"', "og:url", "application/ld+json", "googletagmanager", "papyrus-consent"):
        assert absent not in page, absent


@then("nothing was written outside that folder")
def nothing_outside(context):
    token = token_of(context)
    assert all(key.startswith(f"drafts/{token}/") and bucket == SITE_BUCKET for _op, bucket, key in context.w.s3.writes)


@then("the site's bucket was not written to")
def bucket_untouched(context):
    assert context.w.s3.writes == [] and context.w.s3.keys(SITE_BUCKET) == []


@then("a signed-in editor is shown the draft in the public layout")
def editor_sees(context):
    answer = view_signed_in(context.w.client, token_of(context), EDITOR, projector=context.w.site.projector, now=NOW)
    assert answer["state"] == "ok" and BAND_ATTRIBUTE in answer["html"] and "The river negotiates with the valley." in answer["html"]


@then("a stranger, a guest and a signed-in reader without editor rights are all told the link is not available")
def others_refused(context):
    for viewer in (ANONYMOUS, READER):
        assert view_signed_in(context.w.client, token_of(context), viewer, projector=context.w.site.projector, now=NOW) == UNAVAILABLE


@given("the editor shares the current version, and also shares version 1 only")
def share_two(context):
    context.tokens["current"] = share(context.w, context.lineage)["token"]
    context.tokens["pinned"] = share(context.w, context.lineage, version=1)["token"]


@when("the editor saves a second version and the site draws the links again")
def second_version(context):
    save_story_version(context.w.client, context.lineage, front_matter_yaml="title: Lower fords\n", body_markus="A second version, written later.\n", actor="writer", change_reason="edit", now=LATER)
    context.w.pages.refresh_story(context.lineage, now=LATER)


@then("the page for the current version shows the second version")
def current_second(context):
    assert "A second version, written later." in context.w.page(context.tokens["current"])


@then("the page for version 1 still shows the first version only")
def pinned_first(context):
    page = context.w.page(context.tokens["pinned"])
    assert "The river negotiates with the valley." in page and "A second version" not in page


@when("a new version is saved and the redraw fails")
def redraw_fails(context):
    save_story_version(context.w.client, context.lineage, front_matter_yaml="title: Lower fords\n", body_markus="The new version.\n", actor="writer", change_reason="edit", now=LATER)
    context.original_put = context.w.s3.put_object
    context.w.s3.put_object = mock.Mock(side_effect=RuntimeError("S3 is down"))
    context.refresh = context.w.pages.refresh_story(context.lineage, now=LATER)


@then("the save was not held up and the link shows why it could not be updated")
def failure_visible(context):
    assert context.refresh == {"refreshed": 0, "failed": 1}  # returned, did not raise
    assert "RuntimeError" in list_shares(context.w.client, context.lineage, actor=EDITOR, now=LATER)[0]["renderError"]


@then("the old page is still on the site")
def old_page(context):
    assert "The river negotiates with the valley." in context.w.page(token_of(context))


@when("the next sweep runs after the problem is fixed")
def next_sweep(context):
    context.w.s3.put_object = context.original_put
    context.w.pages.sweep(now=LATER)


@then("the page shows the new version and the error is cleared")
def new_version_shown(context):
    assert "The new version." in context.w.page(token_of(context))
    assert list_shares(context.w.client, context.lineage, actor=EDITOR, now=LATER)[0]["renderError"] is None


@when("the editor makes links lasting 7, 30 and 90 days")
def lasting(context):
    context.made = {days: share(context.w, context.lineage, days=days)["share"]["expiresAt"] for days in (7, 30, 90)}


@then("each link ends exactly that many days after it was made")
def ends_after(context):
    assert context.made == {7: "2026-11-11T12:00:00Z", 30: "2026-12-04T12:00:00Z", 90: "2027-02-02T12:00:00Z"}


@then("a link with no expiry choice lasts 30 days")
def default_thirty(context):
    from papyrus_content.story_shares import create_share

    assert create_share(context.w.client, context.lineage, actor=EDITOR, now=NOW)["share"]["expiresAt"] == "2026-12-04T12:00:00Z"


@then("a link that lasts 365 days or forever is refused")
def never_refused(context):
    for bad in (365, None, "never", 0):
        try:
            share(context.w, context.lineage, days=bad)
        except ShareRefused:
            continue
        raise AssertionError(f"{bad!r} was accepted")


@when("a sweep runs one minute before the deadline")
def sweep_before(context):
    context.w.pages.sweep(now="2026-11-11T11:59:00Z")


@then("the page is still there")
def still_there(context):
    assert context.w.drafts(token_of(context))


@when("a sweep runs at the deadline")
def sweep_at(context):
    context.w.invalidations.clear()
    context.w.pages.sweep(now="2026-11-11T12:00:00Z")


@then("the page and its pictures are deleted, the edge is told, and the Story's record shows the link ended because it expired")
def expired_removed(context):
    assert context.w.drafts() == [] and context.w.invalidations
    ended = [event for event in story_events(context.w.client, context.lineage) if event["kind"] == "ended"]
    assert ended and ended[0]["reason"] == "expired"


@when("the editor revokes it")
def revokes(context):
    context.w.invalidations.clear()
    context.revoked = revoke_share(context.w.client, context.lineage, context.share_id, actor=EDITOR, now=NOW)
    context.state = context.w.pages.remove(context.revoked["row"])


@then("the page and its pictures are deleted from the site and the edge is asked to forget them")
def revoked_removed(context):
    assert context.state == "removed" and context.w.drafts() == []
    assert any(f"drafts/{token_of(context)}/index.html" in batch for batch in context.w.invalidations)


@then("if the edge cannot be told, the link says the page is being removed and the next sweep finishes it")
def edge_retry(context):
    other = share(context.w, context.lineage)
    row = revoke_share(context.w.client, context.lineage, other["share"]["shareId"], actor=EDITOR, now=NOW)["row"]
    context.w.invalidation_fails = True
    assert context.w.pages.remove(row) == "removing"
    context.w.invalidation_fails = False
    context.w.pages.sweep(now=LATER)
    assert context.w.client.tables["StoryShare"][hash_token(other["token"])]["pageState"] == "removed"


@when("the Story that was shared is published")
def published(context):
    publish_item(context.w.client, context.lineage, actor="editor", now=LATER)


@then("its links are ended and the next sweep removes the page")
def ended_then_swept(context):
    assert context.w.drafts(token_of(context)) and context.w.client.tables["StoryShare"][hash_token(token_of(context))]["status"] == "ended"
    context.w.pages.sweep(now=LATER)
    assert context.w.drafts() == []


@given("a second draft Story that is shared with anyone with the link")
def second_story(context):
    context.second = story(context.w, "second-draft", "Second.\n")
    context.tokens["second"] = share(context.w, context.second)["token"]


@when("the second Story is spiked")
def spiked(context):
    move_story_stage(context.w.client, context.second, "spiked", actor="editor", now=LATER)


@then("its link is ended and the next sweep removes the page")
def second_swept(context):
    assert context.w.client.tables["StoryShare"][hash_token(context.tokens["second"])]["status"] == "ended"
    context.w.pages.sweep(now=LATER)
    assert context.w.drafts(context.tokens["second"]) == []


@given("the draft has an uploaded picture and a rendition on the site")
def pictures(context):
    w = context.w
    w.client.tables["Item"][context.lineage]["bodyMarkus"] = "![A river](assets/lower-fords/river.png)\n\n![A rendition](/assets/responsive/x-640.webp)\n"
    w.client.tables.setdefault("MediaAsset", {})["m1"] = {"id": "m1", "itemId": context.lineage, "storagePath": "media/assets/lower-fords/river.png", "metadata": json.dumps({"srcPath": "assets/lower-fords/river.png"})}
    w.s3.seed(MEDIA_BUCKET, "media/assets/lower-fords/river.png", b"PNG", "image/png")
    w.s3.seed(SITE_BUCKET, "assets/responsive/x-640.webp", b"WEBP", "image/webp")


@then("both pictures are copies under the draft's own folder and the page names only those copies")
def copies(context):
    token, w = token_of(context), context.w
    pictures = [key for key in w.drafts(token) if "/img/" in key]
    page = w.page(token)
    assert len(pictures) == 2 and page.count(f"/drafts/{token}/img/") == 2
    assert "assets/lower-fords/river.png" not in page and "/assets/responsive/x-640.webp" not in page


@then("the media store and the site's own rendition were only read")
def only_read(context):
    writes = context.w.s3.writes
    assert not [entry for entry in writes if entry[1] == MEDIA_BUCKET] and ("put", SITE_BUCKET, "assets/responsive/x-640.webp") not in writes


@given("the editor shares the draft with anyone with the link and the page is in the site store")
def in_site_store(context):
    share_anyone(context)
    for key in context.w.drafts(token_of(context)):
        context.w.site.writer.put(key, context.w.s3.objects[(SITE_BUCKET, key)]["Body"])


@when("the site is reconciled and projected again")
def reconciled(context):
    context.before = {k: v for k, v in context.w.site.tree.items() if not k.startswith("drafts/")}
    reconcile(context.w.site.context)
    project_all(context.w.site.context)


@then("the draft page is still there and no listing, feed, sitemap, search index or Markdown twin mentions it")
def not_listed(context):
    token = token_of(context)
    assert all(context.w.site.writer.get(key) is not None for key in context.w.drafts(token))
    after = {k: v for k, v in context.w.site.tree.items() if not k.startswith("drafts/")}
    assert after == context.before
    for key, content in after.items():
        assert b"lower-fords" not in content.replace(b"/essays/lower-fords", b"") or b"drafts" not in content, key
        assert token.encode() not in content and b"/drafts/" not in content, key


@then("no folder listing page exists")
def no_listing_page(context):
    assert not [key for key in context.w.s3.keys(SITE_BUCKET) if key.startswith("drafts/") and key.count("/") == 1]


@when("a reader without editor rights tries to share the draft")
def reader_shares(context):
    try:
        share(context.w, context.lineage, actor=READER)
    except ShareRefused as refusal:
        context.refused = str(refusal)


@then("it is refused and no link or page exists")
def refused_none(context):
    assert context.refused and not context.w.client.tables.get("StoryShare") and context.w.s3.writes == []


@when("a stranger with no sign-in tries to list or revoke links")
def stranger_manages(context):
    context.refusals = []
    for attempt in (lambda: list_shares(context.w.client, context.lineage, actor=ANONYMOUS), lambda: revoke_share(context.w.client, context.lineage, "x", actor=ANONYMOUS)):
        try:
            attempt()
        except ShareRefused as refusal:
            context.refusals.append(str(refusal))


@then("it is refused too")
def refused_too(context):
    assert len(context.refusals) == 2


@then("the Story's record shows the link was made and revoked")
def story_record(context):
    assert [event["kind"] for event in story_events(context.w.client, context.lineage)] == ["created", "revoked"]


@then("the editor's list shows who made the link, who can view, what it shows and when it expires but no count of visits")
def editors_list(context):
    row = list_shares(context.w.client, context.lineage, actor=EDITOR, now=NOW)[0]
    assert row["createdBy"] == "Ed Itor" and row["viewers"] == "anyone" and row["version"] == "current" and row["expiresAt"]
    assert "openCount" not in row and "lastOpenedOn" not in row and token_of(context) not in json.dumps(row)


@when("an editor shares a draft on a site with no projection")
def no_projection(context):
    import importlib.util

    path = REPO_ROOT / "amplify/functions/content-actions/handler.py"
    spec = importlib.util.spec_from_file_location("content_actions_handler_feature", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    identity = {"sub": "s", "issuer": "https://idp.example", "claims": {"cognito:groups": ["editor"]}}
    with mock.patch.object(module, "create_authoring_client", return_value=(context.w.client, {})), mock.patch.object(module, "projection_configured", return_value=False):
        context.answer = module.handler({"fieldName": "createStoryShare", "arguments": {"input": json.dumps({"lineageId": context.lineage})}, "identity": identity}, None)


@then("it is refused and the reason is that sharing is not available on this site")
def no_projection_refused(context):
    assert context.answer["ok"] is False and "not available on this site" in context.answer["errors"][0]["message"]


@given("the draft has an editorial note, a review request, a message and a star rating")
def private_working(context):
    row = context.w.client.tables["Item"][context.lineage]
    row["metadata"] = json.dumps({"stageMoves": [{"note": "PRIVATE-NOTE"}]})
    row["starRating"] = 5
    context.w.client.tables.setdefault("Message", {})["m"] = {"id": "m", "content": "PRIVATE-MESSAGE"}
    context.w.client.tables.setdefault("ReviewRequest", {})["r"] = {"id": "r", "ask": "PRIVATE-REVIEW"}


@then("none of those appear in the page and none were read to make it")
def private_absent(context):
    page = context.w.page(token_of(context))
    assert not any(secret in page for secret in ("PRIVATE-NOTE", "PRIVATE-MESSAGE", "PRIVATE-REVIEW", "starRating"))
    assert not [call for call in context.w.client.calls if call[1] in ("Message", "ReviewRequest", "MessageThread")]


class Recorder:
    endpoint = "https://appsync.example/graphql"

    def __init__(self):
        self.calls = []

    def graphql(self, document, variables):
        self.calls.append(json.loads(variables["input"]))
        return {"createStoryShare": json.dumps({"ok": True, "path": "/newsroom/share/" + "T" * 43, "share": {"shareId": "a", "version": 2, "expiresAt": "x"}})}


def run_command(context, flags, signed_in=True):
    context.recorder, context.output, context.error = Recorder(), [], None
    with mock.patch("papyrus_content.user_auth_mode.user_auth_requested", return_value=signed_in), \
         mock.patch.object(story_share_commands, "create_authoring_client", return_value=(context.recorder, {})), \
         mock.patch.object(story_share_commands, "_origin", return_value="https://console.example.org"), \
         mock.patch("builtins.print", side_effect=lambda *args, **_: context.output.append(" ".join(str(arg) for arg in args))):
        try:
            story_share_commands.stories_share(flags)
        except (ValueError, OperatorError) as error:
            context.error = error


@when('an editor runs "stories share --story <lineage> --signed-in --expires 7 --version 2" while signed in')
def cli_share(context):
    run_command(context, ["--story", "lineage-1", "--signed-in", "--expires", "7", "--version", "2"])


@then("the newsroom is asked for a signed-in link on version 2 lasting 7 days and the URL is printed")
def cli_asked(context):
    assert context.recorder.calls == [{"lineageId": "lineage-1", "viewers": "signed-in", "expiresInDays": 7, "version": 2}]
    assert sum("https://console.example.org/newsroom/share/" in line for line in context.output) == 1


@when('an editor runs "stories share --story <lineage> --expires 365"')
def cli_never(context):
    run_command(context, ["--story", "lineage-1", "--expires", "365"])


@then("the command is refused before the newsroom is asked")
def cli_refused(context):
    assert isinstance(context.error, ValueError) and context.recorder.calls == []


@when('an editor runs "stories share --story <lineage> --dry-run"')
def cli_dry(context):
    run_command(context, ["--story", "lineage-1", "--dry-run"])


@then("the newsroom is not asked")
def cli_not_asked(context):
    assert context.recorder.calls == [] and context.error is None
