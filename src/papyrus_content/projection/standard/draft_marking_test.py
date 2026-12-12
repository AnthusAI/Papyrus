from .draft_marking import OVERLAY, is_draft_page, mark_draft

PAGE = (b'<html><head><meta name="robots" content="index"><link rel="canonical" href="https://x.test/articles/0a1b2c3d/s/">'
        b'<link rel="alternate" type="text/markdown" href="/articles/0a1b2c3d/s/index.md"></head><body><main>Text</main></body></html>')


def test_a_draft_page_is_noindex_with_no_canonical_and_the_overlay():
    marked = mark_draft(PAGE, "story-v2").decode()
    assert marked.count('<meta name="robots" content="noindex, nofollow">') == 1 and 'content="index"' not in marked
    assert 'rel="canonical"' not in marked and "text/markdown" not in marked
    assert marked.index(OVERLAY) < marked.index("</body>") and "<main>Text</main>" in marked
    assert '<meta name="papyrus-draft-preview" content="story-v2">' in marked


def test_only_a_marked_page_is_a_draft():
    assert is_draft_page(mark_draft(PAGE, "s")) and not is_draft_page(PAGE) and not is_draft_page(None)


def test_the_item_id_is_escaped():
    assert 'content="a&quot;b"' in mark_draft(PAGE, 'a"b').decode()
