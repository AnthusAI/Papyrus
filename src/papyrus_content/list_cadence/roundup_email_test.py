"""The roundup email (the behaviour is features_backend/announcements/roundup-email.feature)."""
from __future__ import annotations

import pytest

from papyrus_content.email_render import theme_from_config
from papyrus_content.list_cadence import roundup_email
from papyrus_content.list_cadence.alert_text import alert_facts

WORDS = ("[Always\\-on agents get identities](https://m.example/article/3f2a/always-on) Identities of their own. The agents sign in as themselves.\n\n"
         "[Tide tables](https://m.example/article/9b1c/tide-tables) The new tables are out.")
LIST = {"name": "The weekly", "cadence": "weekly", "timeZone": "America/New_York", "template": "roundup", "sendAt": {"day": "monday", "time": "04:00"}}
ROW = {"id": "d1", "audience": ["weekly"], "releaseAt": "2026-12-14T09:00:00Z"}


def test_the_words_are_read_as_entries_with_the_title_link_and_the_text_after_it():
    issue = roundup_email.parse(WORDS)
    assert [(entry.title, entry.url) for entry in issue.entries] == [("Always-on agents get identities", "https://m.example/article/3f2a/always-on"),
                                                                     ("Tide tables", "https://m.example/article/9b1c/tide-tables")]
    assert issue.entries[0].text == "Identities of their own. The agents sign in as themselves." and issue.intro == ""


def test_a_citation_marker_in_an_entrys_words_is_left_out():
    issue = roundup_email.parse("[A story](https://m.example/a/) Shares rose 10.1% on Monday. [@fortune2026] Then bitcoin slid. [@bitcoincom2026]")
    assert issue.entries[0].text == "Shares rose 10.1% on Monday. Then bitcoin slid."


def test_a_block_before_the_first_entry_is_the_persons_intro_and_a_later_plain_block_is_a_note():
    issue = roundup_email.parse("Welcome back.\n\n" + WORDS + "\n\nA note from Ada.")
    assert issue.intro == "Welcome back." and issue.stories == 2 and issue.entries[-1].url == "" and issue.entries[-1].text == "A note from Ada."


def test_the_subject_names_the_list_the_site_and_the_day_in_the_lists_time_zone():
    assert roundup_email.subject_of(LIST, "Machines on Machines", "2026-12-14T09:00:00Z") == "The weekly from Machines on Machines, December 14"
    assert roundup_email.subject_of(LIST, "Machines on Machines", "2026-12-15T03:00:00Z") == "The weekly from Machines on Machines, December 14"   # still Monday night in New York


def test_with_no_lead_the_intro_counts_the_stories_for_the_cadences_period():
    issue = roundup_email.parse(WORDS)
    assert roundup_email.intro_of(issue, LIST) == "2 stories from the past week."
    assert roundup_email.intro_of(roundup_email.parse(WORDS.split("\n\n")[0]), {**LIST, "cadence": "daily"}) == "1 story from the past day."


def test_the_facts_carry_the_subject_the_intro_and_every_entry_for_the_one_event():
    facts = roundup_email.roundup_facts(ROW, WORDS, {"weekly": LIST}, "Machines on Machines", "https://m.example/")
    assert facts["title"].startswith("The weekly from Machines on Machines") and facts["summary"] == "2 stories from the past week."
    assert [item["title"] for item in facts["roundup"]["entries"]] == ["Always-on agents get identities", "Tide tables"]


def test_a_roundup_list_is_read_as_an_issue_and_any_other_message_as_an_alert():
    every = {"stories": {"name": "Stories", "cadence": "each", "template": "roundup"}}
    facts_of = roundup_email.message_facts(lambda: {"weekly": LIST, **every}, "Site", "https://m.example/", alert_facts)
    assert "roundup" in facts_of(ROW, WORDS)
    alert = facts_of({"id": "d2", "audience": ["stories"], "releaseAt": "2026-12-14T09:00:00Z"}, "## [A story](https://m.example/a/)\n\nIts dek.\n\n[Read it on m.example](https://m.example/a/)")
    assert alert["title"] == "A story" and "roundup" not in alert


def test_the_message_is_in_the_sites_theme_with_the_footer_the_address_and_the_readers_links():
    facts = roundup_email.roundup_facts(ROW, WORDS, {"weekly": LIST}, "Machines on Machines", "https://m.example/")
    mail = roundup_email.render(facts, theme=theme_from_config({"accent": "#e2725f", "text": "#111111", "background": "#ffffff"}, "Machines on Machines"), site_name="Machines on Machines", site_url="https://m.example/",
                                manage_url="https://m.example/manage?t=1", unsubscribe_url="https://m.example/unsub?t=1", postal_address="1 Example Way\nExample City")
    assert mail.subject == "The weekly from Machines on Machines, December 14"
    for expected in ('href="https://m.example/article/3f2a/always-on"', "Always-on agents get identities", "The new tables are out.", "https://m.example/unsub?t=1", "1 Example Way"):
        assert expected in mail.html
    assert "https://m.example/manage?t=1" in mail.text and "1 Example Way" in mail.text


def test_an_issue_with_no_words_is_refused():
    with pytest.raises(roundup_email.RoundupError):
        roundup_email.parse("   ")


PICTURE = '![A tide gauge at dusk](https://m.example/assets/responsive/assets/a/cover-1366.png "1366x768")'
PICTURE_WORDS = f"[Lead](https://m.example/a/) Dek one.\n{PICTURE}\n\n[Second](https://m.example/b/) Dek two.\n![Second cover](https://m.example/assets/responsive/assets/b/cover-1024.png \"1024x576\")\n\n[Plain](https://m.example/c/) No cover."
THEME = theme_from_config({"accent": "#1f2a44", "text": "#14181f", "background": "#f6f7f9"}, "Machines on Machines")


def _mail(words):
    facts = roundup_email.roundup_facts(ROW, words, {"weekly": LIST}, "Machines on Machines", "https://m.example/")
    return roundup_email.render(facts, theme=THEME, site_name="Machines on Machines", site_url="https://m.example/", manage_url="#m", unsubscribe_url="#u", postal_address="1 Example Way")


def test_a_pictures_line_is_read_as_the_entrys_picture_and_leaves_its_words_alone():
    issue = roundup_email.parse(PICTURE_WORDS)
    first = issue.entries[0]
    assert first.text == "Dek one." and first.picture == roundup_email.Picture("https://m.example/assets/responsive/assets/a/cover-1366.png", "A tide gauge at dusk", 1366, 768)
    assert issue.entries[2].picture is None and issue.entries[2].text == "No cover."


def test_only_an_https_picture_with_its_size_is_a_picture():
    for line in ('![x](http://m.example/a.png "10x10")', '![x](https://m.example/a.png)', '![x](data:image/png;base64,AAA "10x10")'):
        assert roundup_email.parse(f"[T](https://m.example/a/) Words.\n{line}").entries[0].picture is None


def test_the_lead_picture_is_full_width_and_a_later_one_is_a_small_table_cell_with_sizes_and_alt():
    html = _mail(PICTURE_WORDS).html
    assert 'src="https://m.example/assets/responsive/assets/a/cover-1366.png" alt="A tide gauge at dusk" width="536" height="301"' in html
    assert 'src="https://m.example/assets/responsive/assets/b/cover-1024.png" alt="Second cover" width="168" height="94"' in html
    assert html.count("<img ") == 2 and "background-image" not in html and "url(" not in html


def test_a_later_picture_floats_right_before_its_words_in_one_table_cell_so_the_text_wraps_and_the_next_story_never_rides_up():
    html = _mail(PICTURE_WORDS).html
    second = html[html.index('src="https://m.example/assets/responsive/assets/b/cover-1024.png"'):]
    tag = second[:second.index("/>")]
    assert 'align="right"' in tag and "hspace=" in tag and "float:right" in tag and 'class="em-thumb"' in tag
    cell_start = html.rindex("<td", 0, html.index('src="https://m.example/assets/responsive/assets/b/cover-1024.png"'))
    cell = html[cell_start:html.index("</td>", cell_start)]
    assert cell.index("<img") < cell.index("Second") and "<td" not in cell[3:]
    assert "float" not in html[html.index('src="https://m.example/assets/responsive/assets/a/cover-1366.png"'):].split("/>")[0]
    assert ".em-thumb { float: none !important;" in html


def test_a_story_with_no_picture_is_text_only_and_the_plain_text_is_the_same_with_or_without_pictures():
    bare = "\n\n".join(block.split("\n")[0] for block in PICTURE_WORDS.split("\n\n"))
    assert _mail(PICTURE_WORDS).text == _mail(bare).text
    assert "assets/responsive" not in _mail(PICTURE_WORDS).text
    assert _mail(bare).html.count("<img ") == 0


def test_only_the_first_story_is_the_lead_even_when_it_has_no_picture():
    html = _mail("[Plain](https://m.example/c/) No cover.\n\n[Second](https://m.example/b/) Dek.\n" + PICTURE).html
    assert 'width="168"' in html and 'width="536"' not in html


def test_an_issue_storys_title_is_the_subject_once_a_person_changed_it_and_never_the_intro():
    entry = {"name": "The weekly", "cadence": "weekly", "template": "roundup", "timeZone": "America/New_York"}
    row = {"audience": ["weekly"], "releaseAt": "2026-12-14T09:00:00Z"}
    made = roundup_email.roundup_facts(row, "# The weekly: 2026-W51\n\n[A story](https://a.example/s) Its words.", {"weekly": entry}, "Machines", "https://a.example/")
    assert (made["title"], made["summary"]) == ("The weekly from Machines, December 14", "1 story from the past week.")
    named = roundup_email.roundup_facts(row, "# What broke this week\n\n[A story](https://a.example/s) Its words.", {"weekly": entry}, "Machines", "https://a.example/")
    assert (named["title"], named["summary"]) == ("What broke this week", "1 story from the past week.")


def test_the_closing_line_is_not_counted_as_a_story_and_the_intro_says_how_many_did_not_fit():
    words = "\n\n".join([f"[One]({'https://example.com/a/1/one'}) First.", f"[Two]({'https://example.com/a/2/two'}) Second.",
                         "[30 more stories didn't fit in this email. Read all of The weekly on the web.](https://example.com/issues/x/y/)"])
    issue = roundup_email.parse(words)
    assert issue.stories == 2 and issue.left_out == 30
    assert roundup_email.intro_of(issue, {"cadence": "weekly"}) == "2 of the 32 stories from the past week."
    whole = roundup_email.parse("[One](https://example.com/a/1/one) First.")
    assert roundup_email.intro_of(whole, {"cadence": "daily"}) == "1 story from the past day."
