"""A newsletter issue's own footer and headers end the reader's subscription, with no real subscriber involved: the reader here is made up and every link is the one the issue carries."""
from __future__ import annotations

import re

from papyrus_content.list_cadence.roundup_email import roundup_facts
from papyrus_content.notifications.notifications_test import Site

WEEKLY_LIST = {"id": "weekly", "name": "The weekly", "kind": "roundup", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "template": "roundup",
               "description": "", "rule": {}, "approval": "admin"}
WORDS = "Two stories.\n\n[Tides](https://alpha.example.test/a/tides) The sea rises.\n\n[Moons](https://alpha.example.test/a/moons) The moon waxes.\n"


def site_with_one_weekly_reader() -> Site:
    site = Site(readers=0, lists=(WEEKLY_LIST,))
    site.join("reader@alpha.example.test", ["weekly"])
    site.mailer.calls.clear()
    return site


def send_issue(site: Site, week: str) -> dict:
    row = {"audience": ["weekly"], "releaseAt": "2026-12-28T09:00:00Z", "id": "issue-" + week}
    facts = roundup_facts(row, WORDS, {"weekly": WEEKLY_LIST}, "Alpha News", "https://alpha.example.test/")
    site.runtime.router.handle_detail({"schema": 1, "eventId": "issue-" + week, "kind": "story.published", "product": "papyrus", "site": "alpha", "severity": "info",
                                      "occurredAt": "2026-12-28T09:00:00Z", "lists": ["weekly"], "facts": facts})
    site.play_queue()
    return site.mailer.calls[-1] if site.mailer.calls else {}


def token_in(link: str, name: str) -> str:
    return re.search(rf"[?&]{name}=([^&\"<>\s]+)", link).group(1)


def test_the_one_click_header_of_an_issue_ends_the_subscription_and_the_next_issue_goes_to_nobody():
    site = site_with_one_weekly_reader()
    mail = send_issue(site, "w1")
    assert mail["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    link = mail["headers"]["List-Unsubscribe"].strip("<>")
    assert link.startswith("https://alpha.example.test/api/notifications/unsubscribe?t=")
    assert site.act("unsubscribe", token=token_in(link, "t"), list=token_in(link, "l"))["body"]["status"] == "unsubscribed"
    site.mailer.calls.clear()
    assert send_issue(site, "w2") == {}


def test_the_footer_link_of_an_issue_opens_the_unsubscribe_page_and_pressing_its_button_ends_the_subscription():
    site = site_with_one_weekly_reader()
    mail = send_issue(site, "w1")
    page_links = re.findall(r"https://alpha\.example\.test/notifications/unsubscribe/\?[^\s\"<>]+", mail["html"])
    assert page_links
    token = token_in(page_links[0].replace("&amp;", "&"), "token")
    assert site.act("unsubscribe", token=token, page="1")["body"]["status"] == "unsubscribed"
    site.mailer.calls.clear()
    assert send_issue(site, "w2") == {}


def test_the_preferences_link_of_an_issue_is_a_real_signed_link_where_turning_every_list_off_ends_the_subscription():
    site = site_with_one_weekly_reader()
    mail = send_issue(site, "w1")
    link = re.search(r"https://alpha\.example\.test/notifications/preferences/\?[^\s\"<>]+", mail["html"]).group(0).replace("&amp;", "&")
    assert site.act("update_preferences", token=token_in(link, "token"), lists=[])["body"]["status"] == "unsubscribed"
    site.mailer.calls.clear()
    assert send_issue(site, "w2") == {}
