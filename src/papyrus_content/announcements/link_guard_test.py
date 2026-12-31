import hashlib
from types import SimpleNamespace

import pytest

from papyrus_content.announcements import public_paths
from papyrus_content.announcements.link_guard import LinkGuardRejected, Resource, verify_delivery
from papyrus_content.announcements.post import tagged_link
from papyrus_content.announcements.attempts import HandoffBlocked
from papyrus_content.announcements.x_runner import _GuardedTransport

ORIGIN = "https://news.example"
SLUG = "who-benefits-from-an-ai-cryptography-scare"
CANONICAL = f"{ORIGIN}/articles/{SLUG}/"
STALE = f"{ORIGIN}/security/{SLUG}.html"
IMAGE = f"{ORIGIN}/assets/{SLUG}/crypto-scare-cover.jpg"
IMAGE_BYTES = b"\xff\xd8\xffPapyrus test JPEG bytes"
SITEMAP = f"<urlset><url><loc>{CANONICAL}</loc></url></urlset>"
PAGE = f'''<html><head><link rel="canonical" href="{CANONICAL}">
<meta property="og:image" content="{IMAGE}"></head><body>Story</body></html>'''.encode()
ROW = {"id": "delivery-1", "announcementId": "announcement-1", "channel": "x", "accountId": "mom"}


class Client:
    def list_by_index(self, index, partition, **_):
        assert index == "semanticRelationsBySubjectState"
        assert partition == "announcement#announcement-1#current"
        return [{"predicate": "announces", "objectLineageId": "story-lineage"}]


def story_loader(*_, **__):
    # Deliberately return the obsolete rebuilt path. The gate must choose the URL actually published in the sitemap.
    return SimpleNamespace(slug=SLUG, path=f"/security/{SLUG}.html")


def success_fetches(page_status=200):
    page_reads, image_reads = [], []

    def page(url, origin, limit):
        page_reads.append((url, origin, limit))
        return Resource(page_status, url, "text/html; charset=utf-8", PAGE if page_status == 200 else b"")

    def image(url, origin, limit):
        image_reads.append((url, origin, limit))
        return Resource(200, url, "image/jpeg", IMAGE_BYTES)

    return page, image, page_reads, image_reads


@pytest.fixture(autouse=True)
def clear_sitemap_cache():
    public_paths._cache.clear()


def verify(text, *, page_fetch, image_fetch, sitemap_fetch=lambda _: SITEMAP):
    return verify_delivery(Client(), ROW, text, site_origin=ORIGIN, fetch_page=page_fetch, fetch_image=image_fetch,
                           fetch_sitemap=sitemap_fetch, story_loader=story_loader)


def test_stale_security_url_is_rejected_even_when_the_sitemap_has_the_published_article_route():
    page, image, page_reads, image_reads = success_fetches()
    text = "The finding.\n\n" + tagged_link(STALE)
    with pytest.raises(LinkGuardRejected, match="not the Story's canonical published URL"):
        verify(text, page_fetch=page, image_fetch=image)
    assert page_reads == [] and image_reads == []


def test_exact_canonical_link_that_returns_404_is_rejected_before_provider_handoff():
    page, image, page_reads, image_reads = success_fetches(page_status=404)
    text = "The finding.\n\n" + tagged_link(CANONICAL)
    with pytest.raises(LinkGuardRejected, match="HTTP 404"):
        verify(text, page_fetch=page, image_fetch=image)
    assert len(page_reads) == 1 and image_reads == []


def test_a_page_with_wrong_canonical_target_or_missing_image_is_rejected():
    page, image, _, image_reads = success_fetches()
    def bad_page(url, origin, limit):
        return Resource(200, url, "text/html", b'<link rel="canonical" href="https://news.example/articles/some-other-story/">')

    with pytest.raises(LinkGuardRejected, match="canonical tag"):
        verify("A post.\n\n" + tagged_link(CANONICAL), page_fetch=bad_page, image_fetch=image)
    assert image_reads == []


def test_a_page_with_no_share_image_passes_the_checks_but_is_not_handed_to_x():
    def no_image(url, origin, limit):
        return Resource(200, url, "text/html", f'<link rel="canonical" href="{CANONICAL}">'.encode())

    _, image, _, image_reads = success_fetches()
    share = verify("A post.\n\n" + tagged_link(CANONICAL), page_fetch=no_image, image_fetch=image)
    assert share.canonical_url == CANONICAL and share.image is None
    assert image_reads == []

    class Transport:
        submitted = None

        def submit(self, row, text, event_id):
            self.submitted = dict(row)

    transport = Transport()
    with pytest.raises(HandoffBlocked, match="no share image"):
        _GuardedTransport(transport, guard=lambda row, text: share, require_image=lambda: False, before_submit=lambda row: None).submit(ROW, "A post.\n\n" + tagged_link(CANONICAL), "event-2")
    assert transport.submitted is None


def test_valid_page_and_jpeg_return_exact_metadata_for_the_native_image_transport():
    page, image, page_reads, image_reads = success_fetches()
    share = verify("The finding.\n\n" + tagged_link(CANONICAL), page_fetch=page, image_fetch=image)
    assert share.canonical_url == CANONICAL
    assert share.image == {"url": IMAGE, "sha256": hashlib.sha256(IMAGE_BYTES).hexdigest(), "contentType": "image/jpeg", "size": len(IMAGE_BYTES)}
    assert page_reads == [(tagged_link(CANONICAL), ORIGIN, 1_000_000)]
    assert image_reads == [(IMAGE, ORIGIN, 5_000_000)]   # X's own limit for a card's picture: a 3 MB cover was refused at 2 MB (MoM, 2026-12-15)

    class Transport:
        def __init__(self):
            self.submitted = None

        def submit(self, row, text, event_id):
            self.submitted = (dict(row), text, event_id)

        def delivery(self, event_id):
            return None

    transport = Transport()
    image_transport = _GuardedTransport(transport, guard=lambda row, text: share, require_image=lambda: True, before_submit=lambda row: None)
    image_transport.submit(ROW, "The finding.\n\n" + tagged_link(CANONICAL), "event-1")
    assert transport.submitted[0]["shareImage"] == share.image
    assert transport.submitted[0]["shareImageRequired"] is True
    assert "body" not in transport.submitted[0]["shareImage"]


def test_unverified_sitemap_fails_closed_without_fetching_an_external_target():
    page, image, page_reads, image_reads = success_fetches()
    text = "The finding.\n\n" + tagged_link(CANONICAL)
    with pytest.raises(LinkGuardRejected, match="could not be resolved uniquely"):
        verify(text, page_fetch=page, image_fetch=image, sitemap_fetch=lambda _: "unavailable")
    assert page_reads == [] and image_reads == []



def test_the_verified_url_must_also_be_the_link_the_provider_extracts():
    page, image, page_reads, image_reads = success_fetches()
    text = tagged_link(CANONICAL) + "\nhttps://another-site.example/other"
    with pytest.raises(LinkGuardRejected, match="not the Story's canonical published URL"):
        verify(text, page_fetch=page, image_fetch=image)
    assert page_reads == image_reads == []


def test_a_threads_cover_picture_is_found_as_the_pages_share_image_by_its_alt_text():
    """PPY-cea7f5: a thread may carry the Story's own picture (its cover). The page shows it as its share image (og:image, described by og:image:alt), not as a body <img> with that alt."""
    from papyrus_content.announcements.link_guard import _PageTags, verify_illustrations

    tags = _PageTags()
    tags.feed(f'<meta property="og:image" content="{IMAGE}"><meta property="og:image:alt" content="Enchanted  brooms carry water"><img src="/x.png" alt="">')
    fetched = []

    def fetch(url, origin, limit):
        fetched.append(url)
        return Resource(200, url, "image/jpeg", IMAGE_BYTES)

    described = verify_illustrations(tags, [{"src": "assets/cover.jpg", "alt": "Enchanted brooms carry water"}], CANONICAL, ORIGIN, fetch)
    assert fetched == [IMAGE] and described[0]["sha256"] == hashlib.sha256(IMAGE_BYTES).hexdigest()
    with pytest.raises(LinkGuardRejected):
        verify_illustrations(tags, [{"src": "assets/other.jpg", "alt": "A picture the page does not show"}], CANONICAL, ORIGIN, fetch)


def test_a_thread_whose_lead_post_has_no_picture_is_not_handed_to_x(monkeypatch):
    from papyrus_content.announcements import thread, x_runner

    posts = [thread.Post(thread.LEAD, "The finding, in words only."), thread.Post(thread.LINK_POST, "The full essay:\n\n" + tagged_link(CANONICAL))]
    monkeypatch.setattr(x_runner.thread, "is_thread", lambda row: True)
    monkeypatch.setattr(x_runner.thread, "posts_of", lambda row, text: posts)

    class Transport:
        submitted = None

        def supports_threads(self):
            return True

        def submit(self, row, text, event_id):
            self.submitted = dict(row)

    transport = Transport()
    with pytest.raises(HandoffBlocked, match="lead post has no picture"):
        _GuardedTransport(transport, guard=lambda row, text: None, require_image=lambda: False, before_submit=lambda row: None).submit(ROW, "text", "event-3")
    assert transport.submitted is None
