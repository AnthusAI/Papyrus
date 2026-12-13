"""The roundup email (features_backend/announcements/roundup-email.feature, PPY-2f14ef): the real reader of an issue's words, the themed renderer and the preview handler."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
for entry in (ROOT / "src", ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from caducus.notify.channels.email import RenderContext  # noqa: E402

from papyrus_content.announcements import edit_handlers  # noqa: E402
from papyrus_content.images.handlers import ImageOperationError  # noqa: E402
from papyrus_content.list_cadence import roundup_email  # noqa: E402
from papyrus_content.list_cadence.alert_text import alert_facts  # noqa: E402
from papyrus_content.notifications.renderer import ThemedRenderer  # noqa: E402
from papyrus_content.notifications.settings import Settings  # noqa: E402

SITE, ORIGIN = "Machines on Machines", "https://machines.example/"
THEME = {"accent": "#e2725f", "text": "#111111", "background": "#ffffff"}
LOOK = {"siteName": SITE, "siteUrl": ORIGIN, "theme": THEME, "postalAddress": "1 Example Way\nExample City"}


@given('the weekly list "{list_id}" named "{name}" with the template "{template}", sent on Mondays at {time} in "{zone}"')
def list_given(context, list_id, name, template, time, zone):
    context.rt_lists = {list_id: {"name": name, "cadence": "weekly", "template": template, "timeZone": zone, "sendAt": {"day": "monday", "time": time}}}
    context.rt_lead = None


@given('the issue for the Monday "{day}" has these words')
def words_given(context, day):
    context.rt_words = context.text.strip()
    context.rt_row = {"id": "delivery-1", "channel": "email", "audience": ["weekly"], "releaseAt": f"{day}T09:00:00Z", "announcementId": "a1", "version": 1}


@given('a person wrote the lead "{lead}"')
def lead_given(context, lead):
    context.rt_words = lead + "\n\n" + context.rt_words


def _event(context):
    facts_of = roundup_email.message_facts(lambda: context.rt_lists, SITE, ORIGIN, alert_facts)
    return facts_of(context.rt_row, context.rt_words)


@when("the event for the issue is made")
def event_made(context):
    context.rt_facts = _event(context)


@then('the event\'s subject is "{subject}"')
def subject_is(context, subject):
    assert context.rt_facts["title"] == subject, context.rt_facts["title"]


@then('the event\'s intro is "{intro}"')
def intro_is(context, intro):
    assert context.rt_facts["summary"] == intro == context.rt_facts["roundup"]["intro"], context.rt_facts


@then('the event has the entries "{first}" and "{second}", each linked to its Story\'s page')
def entries_are(context, first, second):
    entries = context.rt_facts["roundup"]["entries"]
    assert [entry["title"] for entry in entries] == [first, second]
    assert all(entry["url"].startswith("https://machines.example/article/") for entry in entries), entries


def _renderer():
    settings = Settings(site_id="mom", site_origin="https://machines.example", base_path="", from_name=SITE, from_address="news@machines.example", configuration_set="x", theme=THEME, lists=())
    renderer = ThemedRenderer(settings)
    renderer.postal_address = LOOK["postalAddress"]
    return renderer


@when("the site's themed renderer renders the event for a reader")
def rendered(context):
    facts = _event(context)
    item = {"what": facts["title"], "reason": facts["summary"], "link": facts["url"], "facts": facts}
    context.rt_mail = _renderer().render([item], RenderContext(kind="story.published", klass="public", links={"manage": "https://machines.example/manage?t=1", "unsubscribe": "https://machines.example/unsub?t=1"}))


@then('the email\'s subject is "{subject}"')
def mail_subject(context, subject):
    assert context.rt_mail.subject == subject


@then('the email\'s HTML links "{title}" to its Story\'s page and holds "{words}"')
def mail_links(context, title, words):
    html = context.rt_mail.html
    assert 'href="https://machines.example/article/3f2a/always-on"' in html and title in html and words in html


@then("the email's HTML and text hold the reader's unsubscribe link and the postal address")
def mail_footer(context):
    assert "https://machines.example/unsub?t=1" in context.rt_mail.html and "https://machines.example/unsub?t=1" in context.rt_mail.text
    assert "1 Example Way" in context.rt_mail.html and "1 Example Way" in context.rt_mail.text


@then("the email's HTML is in the site's accent colour")
def mail_theme(context):
    assert "#e2725f" in context.rt_mail.html.lower()


@when("the event for an every-item alert is made")
def alert_made(context):
    context.rt_lists["stories"] = {"name": "Stories", "cadence": "each", "template": "roundup"}
    row = {"id": "delivery-2", "audience": ["stories"], "releaseAt": "2026-12-14T09:00:00Z"}
    facts_of = roundup_email.message_facts(lambda: context.rt_lists, SITE, ORIGIN, alert_facts)
    context.rt_facts = facts_of(row, "## [A story](https://machines.example/a/)\n\nIts dek.\n\n[Read it on machines.example](https://machines.example/a/)")


@then("the event is the alert of the Story with no issue in it")
def alert_is(context):
    assert context.rt_facts["title"] == "A story" and "roundup" not in context.rt_facts


class _Store:
    def __init__(self, lists):
        self._lists = lists

    def read(self, tenant):
        return SimpleNamespace(document={"lists": self._lists})


def _preview(context, look):
    import papyrus_content.agent_definitions.cli as cli

    original = cli.list_settings_store_for_site
    cli.list_settings_store_for_site = lambda client: _Store(context.rt_lists)
    try:
        client = SimpleNamespace(tenant_id="mom")
        return edit_handlers._issue_preview(client, context.rt_row, context.rt_words, look)
    finally:
        cli.list_settings_store_for_site = original


@when("the Delivery is previewed with the site's email look")
def preview_with(context):
    context.rt_sent = []
    context.rt_preview = _preview(context, LOOK)


@when("the Delivery is previewed without the site's email look")
def preview_without(context):
    try:
        _preview(context, None)
        context.rt_refused = None
    except ImageOperationError as refused:
        context.rt_refused = refused


@then('the preview\'s subject is "{subject}"')
def preview_subject(context, subject):
    assert context.rt_preview["subject"] == subject


@then("the preview holds the HTML and the plain text of the message with placeholder reader links")
def preview_message(context):
    shown = context.rt_preview
    assert "Always-on agents get identities" in shown["html"] and "always-on agents get identities" in shown["plainText"].lower()
    assert 'href="#unsubscribe"' in shown["html"] and "1 Example Way" in shown["html"] and len(shown["entries"]) == 2


@then("the preview sent nothing")
def nothing_sent(context):
    assert context.rt_sent == []


@then("the preview is refused, saying to give emailSettings")
def preview_refused(context):
    assert context.rt_refused is not None and context.rt_refused.code == "invalid_input" and "emailSettings" in str(context.rt_refused)


@when("the Delivery is previewed with the site's email look and the command line is given --html and --plain-text files")
def preview_to_files(context):
    from papyrus_content.grammar_cli import _write_outputs
    from papyrus_content.grammar import announcements

    verb = next(item for item in announcements.VERBS if item.route == "announcements:deliveries-preview")
    shown = _preview(context, LOOK)
    folder = Path(tempfile.mkdtemp())
    context.rt_files = (folder / "issue.html", folder / "issue.txt")
    answer = {"id": "delivery-1", "rendering": {"html": shown["html"], "plainText": shown["plainText"]}}
    context.rt_answer = _write_outputs(verb, answer, {"html": str(context.rt_files[0]), "plainText": str(context.rt_files[1])})
    context.rt_shown = shown


@then("the HTML file holds the message's HTML and the plain-text file its text")
def files_hold(context):
    html, text = context.rt_files
    assert html.read_text(encoding="utf-8") == context.rt_shown["html"] and text.read_text(encoding="utf-8") == context.rt_shown["plainText"]
    assert context.rt_answer["written"] == {"html": str(html), "plainText": str(text)}


PICTURE_WORDS = """[Lead story](https://machines.example/article/1/lead) Its dek.
![A tide gauge at dusk](https://machines.example/assets/responsive/assets/a/cover-1366.png "1366x768")

[Second story](https://machines.example/article/2/second) Its other dek.
![A tide table](https://machines.example/assets/responsive/assets/b/cover-1024.png "1024x576")

[Plain story](https://machines.example/article/3/plain) No cover here."""


@given('the issue for the Monday "{day}" has these words with pictures')
def picture_words_given(context, day):
    context.rt_words = PICTURE_WORDS
    context.rt_row = {"id": "delivery-1", "channel": "email", "audience": ["weekly"], "releaseAt": f"{day}T09:00:00Z", "announcementId": "a1", "version": 1}


@then('the email\'s HTML shows "{src}" {width:d} pixels wide with the alt text "{alt}"')
def mail_picture(context, src, width, alt):
    import re

    tag = next((found for found in re.findall(r"<img [^>]*>", context.rt_mail.html) if f'src="{src}"' in found), None)
    assert tag is not None, context.rt_mail.html
    assert f'alt="{alt}"' in tag and f'width="{width}"' in tag and "height=" in tag, tag


@then("the email's pictures are images in tables with width and height attributes and no CSS background images")
def mail_picture_markup(context):
    html = context.rt_mail.html
    assert "background-image" not in html and "url(" not in html and "<picture" not in html
    assert html.count('<table role="presentation" width="100%"') >= 2


@then("the Story with no picture is its words only")
def mail_plain_story(context):
    html = context.rt_mail.html
    assert "No cover here." in html and html.count("<img ") == 2


@then("the email's plain text holds no picture address")
def mail_plain_text(context):
    text = context.rt_mail.text
    assert "assets/responsive" not in text and "![" not in text and "SECOND STORY" in text.upper()
