from .landing_page import closing_block, page_markus

A = {"title": "Alpha", "url": "https://example.com/a"}
B = {"title": "Beta [2]", "url": "https://example.com/b"}


def test_the_page_lists_the_stories_in_the_email_then_those_left_out():
    page = page_markus("2 stories.", [A], [B])
    assert page.index("## In your email") < page.index("[Alpha]") < page.index("## Also this issue") < page.index("example.com/b")


def test_a_whole_issue_has_no_left_out_section_and_no_closing_block():
    assert "Also this issue" not in page_markus("", [A], [])
    assert closing_block(0, "https://example.com/p", "The weekly") is None


def test_the_closing_block_counts_and_links_the_page():
    assert closing_block(1, "https://example.com/p", "The weekly").startswith("[1 more story didn't fit")
    assert closing_block(24, "https://example.com/p", "The weekly").endswith("(https://example.com/p)")


PICTURE = {"src": "https://example.com/assets/responsive/a/cover-1072.jpg", "alt": "A cover"}
WITH_WORDS_AND_PICTURE = {"title": "Alpha", "url": "https://example.com/a", "text": "Its dek and first paragraph.", "picture": PICTURE}
WITH_WORDS = {"title": "Beta", "url": "https://example.com/b", "text": "Another summary."}


def test_each_story_is_a_linked_headline_then_its_picture_then_its_summary():
    page = page_markus("2 stories.", [WITH_WORDS, {**WITH_WORDS_AND_PICTURE, "title": "Gamma"}], [])
    second = page.index("### [Gamma]")
    assert page.index("### [Beta](https://example.com/b)") < page.index("Another summary.") < second < page.index("![A cover]", second) < page.index("Its dek", second)


def test_the_lead_storys_picture_opens_the_page_once_and_is_not_repeated_in_its_own_entry():
    page = page_markus("2 stories.", [WITH_WORDS_AND_PICTURE, WITH_WORDS], [])
    assert page.startswith("![A cover](https://example.com/assets/responsive/a/cover-1072.jpg)\n\n2 stories.")
    assert page.count("![A cover]") == 1


def test_a_lead_story_with_no_picture_leaves_the_page_without_any_picture_at_the_top():
    page = page_markus("2 stories.", [WITH_WORDS, WITH_WORDS_AND_PICTURE], [])
    assert page.startswith("2 stories.") and page.count("![A cover]") == 1


def test_the_left_out_stories_have_the_same_form_as_the_ones_in_the_email():
    page = page_markus("", [WITH_WORDS], [WITH_WORDS_AND_PICTURE])
    assert page.index("## Also this issue") < page.index("### [Alpha]") < page.index("![A cover]") < page.index("Its dek")
