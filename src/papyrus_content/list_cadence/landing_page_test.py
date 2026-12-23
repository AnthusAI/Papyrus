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
