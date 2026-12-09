"""Share a Story by URL (features_backend/story-share-links.feature, docs/story-share-links.md): the rules, the static pages, the reserved folder and the attacks.

A link for anyone is a static page under drafts/<token>/ in the site's bucket; a signed-in link is drawn by the newsroom for an editor or admin. These tests run the real code
against a fixture site, an in-memory data API and an in-memory S3."""

from __future__ import annotations

import hashlib
import json
import re

import pytest

from papyrus_content.projection.drafts import DraftStore, DraftStoreRefused, draft_prefix, is_draft_key, reserved_prefixes
from papyrus_content.projection.engine import reconcile
from papyrus_content.publishing import ItemFields, publish_item, save_item
from papyrus_content.story_reporting import move_story_stage, save_story_version
from papyrus_content.story_share_pages import DraftPages, page_url
from papyrus_content.story_share_render import BAND_ATTRIBUTE, DRAFT_TITLE_PREFIX
from papyrus_content.story_share_view import check_shareable, view_signed_in
from papyrus_content.story_shares import (
    ANONYMOUS,
    DEFAULT_EXPIRY_DAYS,
    EXPIRY_DAYS,
    MAX_SHARE_EVENTS,
    ShareRefused,
    Viewer,
    create_share,
    end_shares,
    hash_token,
    list_shares,
    new_token,
    resolve_share,
    revoke_share,
    story_events,
    viewer_from_identity,
    well_formed,
)
from procedures.newsroom.tests.fake_draft_s3 import FakeS3
from procedures.newsroom.tests.standard_frontend_support import FIXTURES, ProjectedSite, fixture_settings

EDITOR = Viewer(signed_in=True, groups=("editor",), sub="sub-editor", label="Ed Itor")
ADMIN = Viewer(signed_in=True, groups=("admin",), sub="sub-admin", label="Ad Min")
READER = Viewer(signed_in=True, groups=("reader",), sub="sub-reader", label="Rea Der")
NOW = "2026-11-04T12:00:00Z"
LATER = "2026-11-06T12:00:00Z"
UNAVAILABLE = {"state": "unavailable"}
SITE_BUCKET, MEDIA_BUCKET = "site-bucket", "media-bucket"


class World:
    """A fixture site, its S3, and the draft pages writer, with every edge invalidation recorded."""

    def __init__(self, settings: dict | None = None) -> None:
        self.site = ProjectedSite(settings=settings, content=FIXTURES / "sectioned" / "content") if settings else ProjectedSite("sectioned")
        self.s3, self.invalidations, self.invalidation_fails = FakeS3(), [], False
        root = self.site.projector.policy.root
        self.store = DraftStore(self.s3, SITE_BUCKET, root, self.invalidate)
        self.pages = DraftPages(self.site.client, self.site.projector, self.store, fetch_site=self.fetch(SITE_BUCKET), fetch_media=self.fetch(MEDIA_BUCKET))
        self.root = root

    def invalidate(self, keys):
        if self.invalidation_fails:
            raise RuntimeError("edge unavailable")
        self.invalidations.append(list(keys))
        return list(keys)

    def fetch(self, bucket):
        def read(key):
            found = self.s3.objects.get((bucket, key))
            return (found["Body"], found["ContentType"]) if found else None

        return read

    @property
    def client(self):
        return self.site.client

    def cleanup(self):
        self.site.cleanup()

    def drafts(self, token=None):
        return self.s3.keys(SITE_BUCKET, f"{self.root}drafts/" + (f"{token}/" if token else ""))

    def page(self, token):
        return self.s3.objects[(SITE_BUCKET, f"{self.root}drafts/{token}/index.html")]["Body"].decode()


@pytest.fixture()
def w():
    world = World()
    yield world
    world.cleanup()


def add_story(site, slug: str, body: str, *, section: str = "essays") -> str:
    item_id = f"item-{section}-{slug}"
    save_item(site.client, ItemFields(type="article", slug=slug, section=section, front_matter_yaml=f"title: Draft {slug}\ndate: 2026-11-01\n", body_markus=body, aliases=[], id=item_id), actor="writer", now=NOW)
    return item_id


def story(w, slug="hello", body="A draft sentence about rivers.\n"):
    return add_story(w.site, slug, body)


def share(w, lineage, *, viewers="anyone", version=None, days=30, actor=EDITOR, now=NOW):
    return create_share(w.client, lineage, viewers=viewers, version_number=version, expires_in_days=days, actor=actor, now=now, publisher=w.pages.as_publisher())


def row_of(w, token):
    return w.client.tables["StoryShare"][hash_token(token)]


def open_signed_in(w, token, viewer=EDITOR, now=NOW):
    return view_signed_in(w.client, token, viewer, projector=w.site.projector, now=now)


# ------------------------------------------------------------------ the token


def test_a_token_is_256_bits_and_the_record_is_named_by_its_hash(w):
    made = share(w, story(w))
    token = made["token"]
    assert well_formed(token) and len(token) == 43 and new_token() != new_token()  # 43 URL-safe characters carry 256 bits
    assert list(w.client.tables["StoryShare"]) == [hash_token(token)]
    assert hash_token(token) == hashlib.sha256(token.encode()).hexdigest()
    assert made["share"].get("token") is None and token not in json.dumps(made["share"])


def test_the_token_is_in_the_record_only_because_removal_needs_the_folder_name(w):
    made = share(w, story(w))
    row = row_of(w, made["token"])
    assert row["token"] == made["token"]
    assert made["token"] not in json.dumps(w.client.tables.get("Item", {}))  # nothing on the Story's own record carries it
    assert made["token"] not in json.dumps(story_events(w.client, row["storyLineageId"]))


# ------------------------------------------------------------------ the static page of a link for anyone


def test_a_link_for_anyone_is_a_static_page_in_the_reserved_folder_with_no_store(w):
    lineage = story(w)
    token = share(w, lineage)["token"]
    assert w.drafts(token) == [f"drafts/{token}/index.html"]
    stored = w.s3.objects[(SITE_BUCKET, f"drafts/{token}/index.html")]
    assert stored["CacheControl"] == "no-store" and stored["ContentType"] == "text/html; charset=utf-8"
    assert {(op, bucket) for op, bucket, _key in w.s3.writes} == {("put", SITE_BUCKET)}
    assert all(key.startswith(f"drafts/{token}/") for _op, _bucket, key in w.s3.writes)  # nothing outside the draft's own folder
    assert page_url(w.site.projector, token) == f"https://ledger.example.org/drafts/{token}/"


def test_the_static_page_is_the_public_layout_labelled_draft(w):
    token = share(w, story(w))["token"]
    page = w.page(token)
    assert "A draft sentence about rivers." in page and 'class="markus-site-masthead"' in page and "Example Ledger" in page
    assert f"<title>{DRAFT_TITLE_PREFIX}Draft hello" in page
    band = re.search(rf"<div class=\"papyrus-share-band\"[^>]*{BAND_ATTRIBUTE}>(.*?)</div>", page, re.S)
    assert band and "DRAFT" in band.group(1) and "<svg" in band.group(1)  # the word and an icon: never colour alone
    assert page.index("papyrus-share-band") < page.index('<main id="main">') and "var(--papyrus-ink" in page
    assert 'name="robots" content="noindex, nofollow"' in page and 'name="referrer" content="no-referrer"' in page
    for absent in ('rel="canonical"', "og:url", "application/ld+json", 'rel="alternate"', "markus-page-actions"):
        assert absent not in page
    assert 'href="/css/site-theme.css' in page and 'href="/essays/"' in page and "ledger.example.org" not in page  # on the site's own origin, links stay the site's own
    assert "Not published." in page and "Shared by link" in page


def test_the_static_page_has_no_analytics_and_no_consent_banner():
    settings = fixture_settings("sectioned")
    settings["chrome"] = {"ga_measurement_id": "G-ABCDE12345", "consent_mode": {}}
    world = World(settings)
    try:
        assert "googletagmanager" in world.site.text("about/index.html")  # the site's own public pages do carry analytics
        page = world.page(share(world, story(world, "tracked"))["token"])
        for forbidden in ("googletagmanager", "gtag(", "dataLayer", "papyrus-consent", "papyrusConsent"):
            assert forbidden not in page
    finally:
        world.cleanup()


def test_pictures_are_copied_into_the_drafts_folder_and_nothing_points_at_shared_paths(w):
    body = "![A river](assets/pictured/river.png)\n\n![A rendition](/assets/responsive/x-640.webp)\n\n![Far away](https://images.example.net/far.png)\n"
    lineage = story(w, "pictured", body)
    w.client.tables.setdefault("MediaAsset", {})["m1"] = {"id": "m1", "itemId": lineage, "type": "image", "role": "body", "sortKey": "1", "alt": "x", "storagePath": "media/assets/pictured/river.png", "metadata": json.dumps({"srcPath": "assets/pictured/river.png"})}
    w.s3.seed(MEDIA_BUCKET, "media/assets/pictured/river.png", b"PNG-ORIGINAL", "image/png")
    w.s3.seed(SITE_BUCKET, "assets/responsive/x-640.webp", b"WEBP-RENDITION", "image/webp")
    token = share(w, lineage)["token"]
    keys = w.drafts(token)
    pictures = [key for key in keys if "/img/" in key]
    assert len(pictures) == 2 and f"drafts/{token}/index.html" in keys
    assert {w.s3.objects[(SITE_BUCKET, key)]["Body"] for key in pictures} == {b"PNG-ORIGINAL", b"WEBP-RENDITION"}
    assert all(w.s3.objects[(SITE_BUCKET, key)]["CacheControl"] == "no-store" for key in keys)
    page = w.page(token)
    assert all(f'src="/drafts/{token}/img/' in page for _ in [0]) and page.count(f"/drafts/{token}/img/") == 2
    assert "assets/pictured/river.png" not in page and "/assets/responsive/x-640.webp" not in page  # neither the shared media path nor the shared rendition path
    assert 'src="https://images.example.net/far.png"' in page  # someone else's picture is left alone
    # the original in the media store and the rendition on the site are only read, never written or deleted
    assert not [entry for entry in w.s3.writes if entry[1] == MEDIA_BUCKET] and ("put", SITE_BUCKET, "assets/responsive/x-640.webp") not in w.s3.writes


def test_a_picture_that_cannot_be_found_is_left_as_written_and_a_non_image_is_never_copied(w):
    lineage = story(w, "odd", "![Gone](assets/odd/gone.png)\n\n![Sneaky](/assets/responsive/page.html)\n\n![Vector](/assets/vector.svg)\n")
    w.s3.seed(SITE_BUCKET, "assets/responsive/page.html", b"<script>alert(1)</script>", "text/html")
    w.s3.seed(SITE_BUCKET, "assets/vector.svg", b"<svg onload=alert(1)/>", "image/svg+xml")
    token = share(w, lineage)["token"]
    assert not [key for key in w.drafts(token) if "/img/" in key]
    assert b"alert(1)" not in b"".join(entry["Body"] for entry in w.s3.objects.values() if entry.get("CacheControl") == "no-store")


def test_nothing_can_be_written_outside_a_drafts_own_folder(w):
    token = new_token()
    store = w.store
    for name in ["../index.html", "/index.html", "img/../../x.html", "", "a//b", ".hidden", "img/..", "x\\y", "a b"]:
        with pytest.raises(DraftStoreRefused):
            store.put(token, name, b"x", "text/html")
    for bad_token in ["", "short", "../" * 15, "A" * 42, "A" * 44, "A" * 42 + "/", "é" * 43]:
        with pytest.raises(DraftStoreRefused):
            draft_prefix("", bad_token)
        with pytest.raises(DraftStoreRefused):
            store.put(bad_token, "index.html", b"x", "text/html")
    with pytest.raises(DraftStoreRefused):
        store._checked(f"drafts/{new_token()}/index.html", token)  # another draft's folder
    with pytest.raises(DraftStoreRefused):
        store._checked("index.html", token)
    assert w.s3.writes == []


def test_no_drafts_index_page_ever_exists_so_the_folder_cannot_be_listed(w):
    token = share(w, story(w))["token"]
    assert "drafts/index.html" not in w.s3.keys(SITE_BUCKET) and not [key for key in w.s3.keys(SITE_BUCKET) if key.startswith("drafts/") and key.count("/") == 1]
    assert [key for key in w.s3.keys(SITE_BUCKET)] == w.drafts(token)  # the only objects are the draft's own


# ------------------------------------------------------------------ the reserved folder and the projector


def test_a_reconcile_leaves_the_drafts_folder_alone(w):
    token = share(w, story(w))["token"]
    for key in w.drafts(token):
        w.site.writer.put(key, w.s3.objects[(SITE_BUCKET, key)]["Body"])  # the site store the projector reconciles holds the draft too
    assert w.site.projector.owns_page_key(f"drafts/{token}/index.html") is False
    dry = reconcile(w.site.context, dry_run=True)
    assert not [key for key in dry.orphan_pages if key.startswith("drafts/")]
    reconcile(w.site.context)
    assert all(w.site.writer.get(key) is not None for key in w.drafts(token))


def test_reconcile_would_have_deleted_a_draft_without_the_reservation(w):
    """The evidence for the reservation: any .html outside css/assets/_ is a page the projector owns, so an unreserved draft is an orphan."""
    key = f"drafts/{new_token()}/index.html"
    assert is_draft_key(key) and not w.site.projector.owns_page_key(key)
    assert key.endswith(".html") and not key.startswith(("css/", "assets/", "_"))


def test_no_listing_feed_sitemap_llms_search_index_or_markdown_twin_mentions_a_draft(w):
    lineage = story(w, "never-listed", "Hidden.\n")
    token = share(w, lineage)["token"]
    for key in w.drafts(token):
        w.site.writer.put(key, w.s3.objects[(SITE_BUCKET, key)]["Body"])
    from papyrus_content.projection.engine import project_all

    before = {k: v for k, v in w.site.tree.items() if not k.startswith("drafts/")}
    project_all(w.site.context)
    after = {k: v for k, v in w.site.tree.items() if not k.startswith("drafts/")}
    assert after == before
    for key, content in after.items():
        assert b"never-listed" not in content and token.encode() not in content and b"/drafts/" not in content, key
    assert not [key for key in after if key.endswith(".md") and "never-listed" in key]
    assert any(key.startswith("sitemap") for key in after) and "feed.xml" in after  # the outputs that exist were all checked above


def test_a_site_under_a_base_path_reserves_its_own_drafts_folder():
    settings = fixture_settings("sectioned")
    settings["urls"]["basePath"] = "/articles"
    world = World(settings)
    try:
        assert world.root == "articles/" and reserved_prefixes("articles/") == ("drafts/", "articles/drafts/")
        token = share(world, story(world))["token"]
        assert world.drafts(token) == [f"articles/drafts/{token}/index.html"]
        key = f"articles/drafts/{token}/index.html"
        world.site.writer.put(key, b"<html></html>")
        assert world.site.projector.owns_page_key(key) is False
        assert not [k for k in reconcile(world.site.context, dry_run=True).orphan_pages if "drafts/" in k]
        assert page_url(world.site.projector, token).endswith(f"/articles/drafts/{token}/")
    finally:
        world.cleanup()


def test_a_site_that_publishes_its_own_pages_under_drafts_cannot_share(w):
    class Squatter:
        policy = w.site.projector.policy
        environment = w.site.projector.environment

        def item_page_paths(self, summary):
            return ("drafts/page/index.html",)

    story(w, "squat")
    with pytest.raises(ShareRefused, match="reserve"):
        check_shareable(w.client, "item-essays-squat", None, projector=Squatter())


# ------------------------------------------------------------------ ending: revoke, expiry, publish, spike


def test_revoking_deletes_the_page_and_pictures_and_asks_the_edge_to_forget_them(w):
    lineage = story(w, "revoked", "![A](assets/revoked/a.png)\n")
    w.client.tables.setdefault("MediaAsset", {})["m"] = {"id": "m", "itemId": lineage, "storagePath": "media/assets/revoked/a.png", "metadata": json.dumps({"srcPath": "assets/revoked/a.png"})}
    w.s3.seed(MEDIA_BUCKET, "media/assets/revoked/a.png", b"PNG", "image/png")
    made = share(w, lineage)
    token = made["token"]
    assert len(w.drafts(token)) == 2
    result = revoke_share(w.client, lineage, made["share"]["shareId"], actor=EDITOR, now=NOW)
    assert result["changed"] and w.pages.remove(result["row"]) == "removed"
    assert w.drafts() == []
    flat = [path for batch in w.invalidations for path in batch]
    assert f"drafts/{token}/index.html" in flat and any("/img/" in path for path in flat)
    assert row_of(w, token)["pageState"] == "removed"
    assert resolve_share(w.client, token, EDITOR, now=NOW).state == "unavailable"


def test_an_edge_failure_after_the_delete_is_kept_and_the_next_sweep_finishes_it(w):
    made = share(w, story(w, "edge"))
    revoke_share(w.client, "item-essays-edge", made["share"]["shareId"], actor=EDITOR, now=NOW)
    w.invalidation_fails = True
    assert w.pages.remove(row_of(w, made["token"])) == "removing"
    assert w.drafts() == [] and "edge" in row_of(w, made["token"])["renderError"]
    assert list_shares(w.client, "item-essays-edge", actor=EDITOR, now=NOW)[0]["pageState"] == "removing"
    w.invalidation_fails = False
    assert w.pages.sweep(now=LATER)["removed"] == 1
    assert row_of(w, made["token"])["pageState"] == "removed" and row_of(w, made["token"])["renderError"] is None


def test_an_expired_link_is_removed_by_the_next_sweep_and_not_before(w):
    lineage = story(w, "expiring")
    token = share(w, lineage, days=7)["token"]
    assert w.pages.sweep(now="2026-11-10T12:00:00Z") == {"removed": 0, "refreshed": 0, "failed": 0}  # still inside seven days
    assert w.drafts(token)
    assert w.pages.sweep(now="2026-11-11T12:00:00Z")["removed"] == 1  # the first sweep after the deadline
    assert w.drafts() == [] and row_of(w, token)["status"] == "ended" and row_of(w, token)["endedReason"] == "expired"
    assert [event["kind"] for event in story_events(w.client, lineage)] == ["created", "ended"]
    assert w.pages.sweep(now="2026-11-11T12:05:00Z")["removed"] == 0  # and it is not removed twice


def test_publishing_ends_the_link_and_the_sweep_removes_the_page(w):
    lineage = story(w, "goes-live")
    token = share(w, lineage)["token"]
    other = share(w, lineage)["token"]
    publish_item(w.client, lineage, actor="editor", now=LATER)  # publishing itself ends the links
    assert [row["state"] for row in list_shares(w.client, lineage, actor=EDITOR, now=LATER)] == ["ended", "ended"]
    assert end_shares(w.client, lineage, "published", now=LATER) == 0
    assert w.drafts(token) and w.drafts(other)  # the pages are still there until the function removes them
    assert w.pages.remove_story(lineage) == 2
    assert w.drafts() == []
    assert [event["kind"] for event in story_events(w.client, lineage)].count("ended") == 2


def test_a_story_published_by_a_path_that_ran_no_hook_still_loses_its_page(w):
    lineage = story(w, "no-hook")
    token = share(w, lineage)["token"]
    w.client.tables.setdefault("PublishedItem", {})[f"published-{lineage}"] = {"id": f"published-{lineage}", "publishedAt": LATER, "sourceItemId": lineage, "type": "article", "status": "published"}
    assert w.pages.sweep(now=LATER)["removed"] == 1 and w.drafts() == []
    assert row_of(w, token)["endedReason"] == "published"


def test_spiking_ends_the_link_and_the_page_goes(w):
    lineage = story(w, "spiked")
    token = share(w, lineage)["token"]
    move_story_stage(w.client, lineage, "spiked", actor="editor", now=LATER)
    assert w.drafts(token) and row_of(w, token)["status"] == "ended"
    assert w.pages.sweep(now=LATER)["removed"] == 1 and w.drafts() == []
    with pytest.raises(ShareRefused):
        share(w, lineage)


def test_a_story_that_was_spiked_with_no_hook_loses_its_page_at_the_sweep(w):
    lineage = story(w, "quiet-spike")
    share(w, lineage)
    w.client.tables["Item"][lineage]["stage"] = "spiked"
    assert w.pages.sweep(now=LATER)["removed"] == 1 and w.drafts() == []


def test_a_later_draft_of_a_published_story_can_be_shared_but_the_published_version_cannot(w):
    lineage = "item-essays-fords"
    with pytest.raises(ShareRefused):
        share(w, lineage, version=w.client.tables["Item"][lineage]["versionNumber"])
    save_story_version(w.client, lineage, front_matter_yaml="title: Fords again\ndate: 2026-01-01\n", body_markus="A newer draft of a live story.\n", actor="writer", change_reason="edit", now=LATER)
    token = share(w, lineage, now=LATER)["token"]
    assert "A newer draft of a live story." in w.page(token)


def test_a_failed_page_write_leaves_no_link_and_no_partial_page(w):
    original = w.s3.put_object

    def flaky(**arguments):
        if arguments["Key"].endswith("index.html"):
            raise RuntimeError("S3 refused")
        return original(**arguments)

    w.s3.put_object = flaky
    lineage_pictured = story(w, "breaks-pictured", "![A](assets/p/a.png)\n")
    w.client.tables.setdefault("MediaAsset", {})["m"] = {"id": "m", "itemId": lineage_pictured, "storagePath": "media/assets/p/a.png", "metadata": json.dumps({"srcPath": "assets/p/a.png"})}
    w.s3.seed(MEDIA_BUCKET, "media/assets/p/a.png", b"PNG", "image/png")
    with pytest.raises(RuntimeError):
        share(w, lineage_pictured)
    assert not w.client.tables.get("StoryShare") and w.drafts() == [] and story_events(w.client, lineage_pictured) == []


# ------------------------------------------------------------------ current and pinned versions


def test_a_current_link_is_redrawn_after_a_save_and_a_pinned_link_stays_put(w):
    lineage = story(w, "versions", "First words.\n")
    following, pinned = share(w, lineage)["token"], share(w, lineage, version=1)["token"]
    assert "First words." in w.page(following) and "follows new versions" in w.page(following) and "Version 1" in w.page(pinned)
    save_story_version(w.client, lineage, front_matter_yaml="title: Draft versions\ndate: 2026-11-01\n", body_markus="Second words.\n", actor="writer", change_reason="edit", now=LATER)
    assert w.pages.refresh_story(lineage, now=LATER) == {"refreshed": 1, "failed": 0}
    assert "Second words." in w.page(following) and "First words." not in w.page(following) and "Version 2" in w.page(following)
    assert "First words." in w.page(pinned) and "Second words." not in w.page(pinned) and "follows new versions" not in w.page(pinned)
    assert row_of(w, following)["renderedVersionNumber"] == 2 and row_of(w, pinned)["renderedVersionNumber"] == 1


def test_a_failed_redraw_never_raises_keeps_the_old_page_and_is_visible_and_the_sweep_retries(w, capsys):
    lineage = story(w, "fails", "First words.\n")
    token = share(w, lineage)["token"]
    save_story_version(w.client, lineage, front_matter_yaml="title: Draft fails\ndate: 2026-11-01\n", body_markus="Second words.\n", actor="writer", change_reason="edit", now=LATER)
    original = w.s3.put_object
    w.s3.put_object = lambda **_: (_ for _ in ()).throw(RuntimeError(f"S3 is down for {token}"))
    assert w.pages.refresh_story(lineage, now=LATER) == {"refreshed": 0, "failed": 1}  # a save never waits on this and never fails on it
    assert "First words." in w.page(token)  # the page that worked stays up
    listed = list_shares(w.client, lineage, actor=EDITOR, now=LATER)[0]
    assert "RuntimeError" in listed["renderError"] and listed["shows"] == 1  # visible, with the version it still shows
    assert w.pages.sweep(now=LATER)["failed"] == 1
    assert token not in capsys.readouterr().out.replace(token + "\"", "")  # the log line carries the share id, never the token
    w.s3.put_object = original
    assert w.pages.sweep(now=LATER)["refreshed"] == 1
    assert "Second words." in w.page(token) and row_of(w, token)["renderError"] is None


def test_the_sweep_catches_a_save_made_by_any_path(w):
    lineage = story(w, "any-path", "First words.\n")
    token = share(w, lineage)["token"]
    w.client.tables["Item"][lineage]["bodyMarkus"] = "Edited in place.\n"
    w.client.tables["Item"][lineage]["contentHash"] = "changed"
    assert w.pages.sweep(now=LATER)["refreshed"] == 1 and "Edited in place." in w.page(token)
    assert w.pages.sweep(now=LATER)["refreshed"] == 0  # an up-to-date page is not drawn again


def test_a_pinned_link_is_never_redrawn_by_the_sweep(w):
    lineage = story(w, "pin", "First words.\n")
    token = share(w, lineage, version=1)["token"]
    save_story_version(w.client, lineage, front_matter_yaml="title: Draft pin\n", body_markus="Second.\n", actor="w", change_reason="e", now=LATER)
    before = w.page(token)
    assert w.pages.sweep(now=LATER) == {"removed": 0, "refreshed": 0, "failed": 0} and w.page(token) == before


def test_a_pinned_link_cannot_name_a_version_the_story_does_not_have(w):
    lineage = story(w, "short")
    with pytest.raises(ShareRefused):
        share(w, lineage, version=7)
    with pytest.raises(ShareRefused):
        create_share(w.client, "no-such-story", actor=EDITOR, now=NOW)


# ------------------------------------------------------------------ expiry choices and who may make links


def test_expiry_is_a_choice_of_7_30_or_90_days_with_30_the_default(w):
    lineage = story(w, "expiry")
    assert EXPIRY_DAYS == (7, 30, 90) and DEFAULT_EXPIRY_DAYS == 30
    for days, expires in ((7, "2026-11-11T12:00:00Z"), (30, "2026-12-04T12:00:00Z"), (90, "2027-02-02T12:00:00Z")):
        assert share(w, lineage, days=days)["share"]["expiresAt"] == expires
    assert create_share(w.client, lineage, actor=EDITOR, now=NOW)["share"]["expiresAt"] == "2026-12-04T12:00:00Z"
    for bad in (0, 1, 31, 365, None, "30", -7, 10**9):
        with pytest.raises(ShareRefused):
            share(w, lineage, days=bad)


def test_only_an_editor_or_admin_can_make_list_or_revoke(w):
    lineage = story(w, "roles")
    for who in (ANONYMOUS, READER, Viewer(signed_in=True, groups=(), sub="s")):
        with pytest.raises(ShareRefused):
            share(w, lineage, actor=who)
        with pytest.raises(ShareRefused):
            list_shares(w.client, lineage, actor=who)
        with pytest.raises(ShareRefused):
            revoke_share(w.client, lineage, "anything", actor=who)
    assert not w.client.tables.get("StoryShare") and w.drafts() == []
    made = share(w, lineage, actor=ADMIN)
    with pytest.raises(ShareRefused):
        revoke_share(w.client, lineage, made["share"]["shareId"], actor=READER)
    assert w.drafts(made["token"])


def test_the_viewer_comes_only_from_the_backend_identity():
    assert viewer_from_identity(None) == ANONYMOUS
    assert viewer_from_identity({"cognitoIdentityId": "guest", "userArn": "arn"}) == ANONYMOUS
    assert viewer_from_identity({"sub": "s", "issuer": "https://idp", "groups": ["editor"]}).is_staff
    assert viewer_from_identity({"sub": "s", "issuer": "https://idp", "claims": {"cognito:groups": "[admin Google_1]"}}).is_staff
    assert not viewer_from_identity({"sub": "s", "issuer": "https://idp", "groups": ["reader"]}).is_staff
    assert not viewer_from_identity({"sub": "s", "groups": ["editor"]}).signed_in


# ------------------------------------------------------------------ the signed-in kind


def test_a_signed_in_link_stores_no_page_and_only_an_editor_or_admin_opens_it(w):
    lineage = story(w, "members", "Members only.\n")
    token = share(w, lineage, viewers="signed-in")["token"]
    assert w.drafts() == [] and w.s3.writes == []  # nothing is written to the site
    assert row_of(w, token)["pageState"] == "none"
    answer = open_signed_in(w, token, EDITOR)
    page = answer["html"]
    assert answer["state"] == "ok" and "Members only." in page and BAND_ATTRIBUTE in page and "signed-in newsroom members only" in page
    assert 'href="https://ledger.example.org/essays/"' in page and 'href="https://ledger.example.org/css/site-theme.css' in page  # served on the console's origin: the site's own addresses
    assert open_signed_in(w, token, ADMIN)["state"] == "ok"
    for who in (ANONYMOUS, READER, Viewer(signed_in=True, groups=(), sub="x")):
        assert open_signed_in(w, token, who) == UNAVAILABLE


def test_a_signed_in_links_pictures_use_the_public_site_and_the_consoles_own_media_route(w):
    lineage = story(w, "signed-pictures", "![A](assets/sp/a.png)\n\n![B](/assets/responsive/x-640.webp)\n")
    w.client.tables.setdefault("MediaAsset", {})["m"] = {"id": "m", "itemId": lineage, "storagePath": "media/assets/sp/a.png", "metadata": json.dumps({"srcPath": "assets/sp/a.png"})}
    page = open_signed_in(w, share(w, lineage, viewers="signed-in")["token"])["html"]
    assert 'src="/api/media/media/assets/sp/a.png"' in page and 'src="https://ledger.example.org/assets/responsive/x-640.webp"' in page


@pytest.mark.parametrize("token", ["", " ", "x", "a" * 42, "a" * 44, "a" * 43 + "\n", "../" * 20, "%2e%2e%2f" * 5, "a" * 10_000, None, 5, {"$ne": ""}, "é" * 43, "a" * 42 + "/", "ａ" * 43])
def test_a_wrong_or_tricky_token_opens_nothing(w, token):
    share(w, story(w), viewers="signed-in")
    assert open_signed_in(w, token) == UNAVAILABLE


def test_unknown_expired_revoked_and_ended_signed_in_links_are_indistinguishable(w):
    lineage = story(w, "same")
    expiring, revoked, ended = (share(w, lineage, viewers="signed-in", days=7), share(w, lineage, viewers="signed-in"), share(w, lineage, viewers="signed-in"))
    revoke_share(w.client, lineage, revoked["share"]["shareId"], actor=EDITOR, now=NOW)
    answers = [open_signed_in(w, new_token()), open_signed_in(w, revoked["token"]), open_signed_in(w, expiring["token"], now="2026-11-12T12:00:00Z")]
    assert answers == [UNAVAILABLE] * 3
    assert open_signed_in(w, expiring["token"], now="2026-11-10T12:00:00Z")["state"] == "ok"
    move_story_stage(w.client, lineage, "spiked", actor="e", now=LATER)
    assert open_signed_in(w, ended["token"], now=LATER) == UNAVAILABLE


def test_a_signed_in_link_for_one_story_never_shows_another_and_a_link_for_anyone_is_not_opened_here(w):
    mine, other = story(w, "mine", "Mine only.\n"), story(w, "other", "Other draft body.\n")
    token = share(w, mine, viewers="signed-in")["token"]
    page = open_signed_in(w, token)["html"]
    assert "Mine only." in page and "Other draft body." not in page
    assert open_signed_in(w, share(w, other, viewers="anyone")["token"]) == UNAVAILABLE  # a static link has nothing to open through the newsroom


def test_opens_are_recorded_for_a_signed_in_link_by_day_and_never_for_a_static_one(w):
    lineage = story(w, "opens")
    static, closed = share(w, lineage), share(w, lineage, viewers="signed-in")
    open_signed_in(w, closed["token"])
    open_signed_in(w, closed["token"])
    events = story_events(w.client, lineage)
    assert [event["kind"] for event in events] == ["created", "created", "opened"]  # once a day per link
    assert set(events[2]) == {"at", "kind", "shareId"} and events[2]["at"] == "2026-11-04" and events[2]["shareId"] == closed["share"]["shareId"]
    listed = {row["viewers"]: row for row in list_shares(w.client, lineage, actor=EDITOR, now=NOW)}
    assert listed["signed-in"]["openCount"] == 2 and listed["signed-in"]["lastOpenedOn"] == "2026-11-04"
    assert "openCount" not in listed["anyone"] and "lastOpenedOn" not in listed["anyone"]  # a static page has no server to count a visit
    stored = json.dumps(w.client.tables["StoryShare"])
    for personal in ("ip", "address", "agent", "referer", "cookie"):
        assert personal not in set(re.findall(r"[a-z]+", stored.lower())) - {"createdby"}, personal
    assert static["token"] not in json.dumps(events)


# ------------------------------------------------------------------ the list and the record on the Story


def test_the_list_gives_the_address_back_to_an_editor_only_while_the_link_is_active(w):
    lineage = story(w, "listing")
    made = share(w, lineage)
    closed = share(w, lineage, viewers="signed-in")
    def locate(row):
        return {"url": page_url(w.site.projector, row["token"])} if row["viewers"] == "anyone" else {"path": f"/newsroom/share/{row['token']}"}

    rows = {row["viewers"]: row for row in list_shares(w.client, lineage, actor=EDITOR, now=NOW, locate=locate)}
    assert rows["anyone"]["url"] == f"https://ledger.example.org/drafts/{made['token']}/" and rows["signed-in"]["path"] == f"/newsroom/share/{closed['token']}"
    assert rows["anyone"]["createdBy"] == "Ed Itor" and rows["anyone"]["version"] == "current" and rows["anyone"]["shows"] == 1 and rows["anyone"]["pageState"] == "live"
    revoke_share(w.client, lineage, made["share"]["shareId"], actor=EDITOR, now=NOW)
    ended = {row["viewers"]: row for row in list_shares(w.client, lineage, actor=EDITOR, now=NOW, locate=locate)}
    assert "url" not in ended["anyone"]  # an ended link has no address to copy
    assert {row["viewers"]: row["state"] for row in list_shares(w.client, lineage, actor=EDITOR, now="2027-03-01T00:00:00Z")}["signed-in"] == "expired"
    with pytest.raises(ShareRefused):
        list_shares(w.client, lineage, actor=READER, locate=locate)


def test_creating_and_revoking_are_recorded_on_the_story_and_the_list_is_bounded(w):
    lineage = story(w, "recorded")
    made = share(w, lineage)
    revoke_share(w.client, lineage, made["share"]["shareId"], actor=EDITOR, now=LATER)
    events = story_events(w.client, lineage)
    assert [event["kind"] for event in events] == ["created", "revoked"]
    assert events[0]["by"] == "Ed Itor" and events[0]["viewers"] == "anyone" and events[0]["version"] == "current"
    for index in range(MAX_SHARE_EVENTS + 20):
        share(w, lineage, now=f"2026-11-04T12:{index % 60:02d}:{index // 60:02d}Z")
    assert len(story_events(w.client, lineage)) == MAX_SHARE_EVENTS


def test_revoking_twice_changes_nothing_and_a_link_of_one_story_cannot_be_revoked_through_another(w):
    lineage, other = story(w, "twice"), story(w, "elsewhere")
    made = share(w, lineage)
    assert revoke_share(w.client, lineage, made["share"]["shareId"], actor=EDITOR, now=NOW)["changed"] is True
    assert revoke_share(w.client, lineage, made["share"]["shareId"], actor=EDITOR, now=NOW)["changed"] is False
    for story_id, share_id in ((lineage, "nonexistent"), (other, made["share"]["shareId"])):
        with pytest.raises(ShareRefused):
            revoke_share(w.client, story_id, share_id, actor=EDITOR, now=NOW)


def test_the_page_never_reads_notes_messages_reviews_or_stars(w):
    lineage = story(w, "private", "Public words.\n")
    row = w.client.tables["Item"][lineage]
    row["metadata"] = json.dumps({"stageMoves": [{"note": "EDITORIAL-NOTE-SECRET"}], "shareEvents": []})
    row["editorial"] = json.dumps({"notes": "EDITORIAL-NOTE-SECRET"})
    row["starRating"] = 5
    w.client.tables.setdefault("Message", {})["m1"] = {"id": "m1", "content": "MESSAGE-SECRET"}
    w.client.tables.setdefault("ReviewRequest", {})["r1"] = {"id": "r1", "ask": "REVIEW-SECRET"}
    calls_before = len(w.client.calls)
    page = w.page(share(w, lineage)["token"]) + open_signed_in(w, share(w, lineage, viewers="signed-in")["token"])["html"]
    for secret in ("EDITORIAL-NOTE-SECRET", "MESSAGE-SECRET", "REVIEW-SECRET", "starRating", "stageMoves"):
        assert secret not in page
    assert not [call for call in w.client.calls[calls_before:] if call[1] in ("Message", "ReviewRequest", "MessageThread", "ModelAttachment")]
