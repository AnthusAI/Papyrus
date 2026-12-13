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
