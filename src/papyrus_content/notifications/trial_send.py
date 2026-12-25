"""One test copy of a roundup issue to the signed-in account's own address, on a site that sends through the ``notifications`` plugin.

The signed-in command (``papyrus announcements deliveries test-send``, the hosted ``papyrus_write`` tool) reads the issue's words and its list from the site's records and hands them here
through AppSync (``notificationsTestSend``, ``ops_proxy.py``). This function renders them exactly as a real issue is rendered (``ThemedRenderer``: the site's name, theme, footer and the
postal address from this plugin's own settings) and mails one copy. It approves, schedules and releases nothing, records nothing as sent and makes no reader's link: the manage and
unsubscribe links are placeholders. The recipient is the verified email claim of the identity AppSync passed on, never anything in the input.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from caducus.notify.channels.email import RenderContext

from papyrus_content.list_cadence import roundup_email
from papyrus_content.newsletter import addresses
from papyrus_content.staff_groups import has_editor_rights

from . import trial_copies
from .renderer import ThemedRenderer
from .settings import Settings

SUBJECT_PREFIX = "[Test] "
INACTIVE_LINK_ANCHOR = "#this-is-a-test-copy-so-this-link-does-nothing"
TEST_TAGS = {"kind": "test"}   # no ``delivery`` tag: the SES event rule and the delivery log never see a test copy


def reply(status_code: int, **body: Any) -> dict[str, Any]:
    return {"statusCode": status_code, "body": body}


def refusal(status_code: int, error: str, message: str) -> dict[str, Any]:
    return reply(status_code, ok=False, error=error, message=message)


def recipient_of(identity: Mapping[str, Any] | None) -> str | None:
    """The address a test copy goes to: the account's own email claim, and only when the sign-in provider verified it. None otherwise."""
    identity = identity or {}
    address = identity.get("email")
    verified = identity.get("emailVerified")
    if verified not in (True, "true", "True"):
        return None
    if not isinstance(address, str):
        return None
    address = addresses.normalize(address)
    return address if addresses.is_valid(address) else None


def _input(event: Mapping[str, Any]) -> dict[str, Any]:
    import json

    raw = event.get("input")
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def _entry(settings: Settings, wanted: Mapping[str, Any]) -> dict[str, Any] | None:
    """The list as the site's lists settings hold it (the caller read it from the site's records), kept only when this plugin also has the list as a roundup list."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    configured = next((item for item in settings.lists if item.get("id") == wanted.get("id") and item.get("kind") == "roundup"), None)
    name, cadence, zone = wanted.get("name"), wanted.get("cadence"), wanted.get("timeZone")
    if configured is None or not isinstance(name, str) or not name.strip() or cadence not in roundup_email.PERIODIC or not isinstance(zone, str):
        return None
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        return None
    return {"name": name, "cadence": cadence, "timeZone": zone, "template": roundup_email.TEMPLATE}


def trial_send(settings: Settings, mailer: Any, postal: Callable[[], str | None], event: Mapping[str, Any], *, renderer: ThemedRenderer | None = None, remember: Callable[[str], None] | None = None, testers: Callable[[], list[str]] | None = None) -> dict[str, Any]:
    """``{statusCode, body}`` for one test send. ``mailer`` is the site's ``SiteMailer``; ``postal`` reads the site's postal address. With ``dryRun`` everything is checked and rendered and nothing is mailed; with ``showEmail`` the answer also carries the exact HTML and text, and nothing is mailed."""
    identity = event.get("identity") or {}
    if not has_editor_rights(identity.get("groups")):
        return refusal(403, "forbidden", "A test send is for editors and admins.")
    recipient = recipient_of(identity)
    if recipient is None:
        return refusal(400, "no_verified_email", "Your account has no verified email address to send a test to.")
    wanted = _input(event)
    asked_for = wanted.get("to")
    if asked_for is not None:
        asked_for = addresses.normalize(str(asked_for))
        if asked_for != recipient and asked_for not in (testers() if testers is not None else []):
            return refusal(403, "not_a_tester", "A test copy goes to your own verified address or to an address an admin put on the site's tester list.")
        recipient = asked_for
    list_id, words, release_at = wanted.get("listId"), wanted.get("words"), wanted.get("releaseAt")
    entry = _entry(settings, {**(wanted.get("list") if isinstance(wanted.get("list"), dict) else {}), "id": list_id})
    if entry is None or not isinstance(words, str) or not isinstance(release_at, str):
        return refusal(400, "bad_request", "Name the issue's roundup list, its words and its release time; the list must be a roundup list of this site's notifications settings.")
    try:
        issue = roundup_email.parse(words)
    except roundup_email.RoundupError as error:
        return refusal(409, "no_entries", str(error))
    if not issue.entries:
        return refusal(409, "no_entries", "The issue has no entries yet, so there is nothing to test.")
    address = (postal() or "").strip()
    if not address:
        return refusal(409, "postal_address_missing", "Configure the site's postal address before sending a test: every issue carries it in its footer.")
    try:
        facts = roundup_email.roundup_facts({"audience": [list_id], "releaseAt": release_at}, words, {str(list_id): entry}, settings.from_name, _site_url(settings))
        themed = renderer or ThemedRenderer(settings)
        themed.postal_address = address
        try:
            rendered = themed.render([{"facts": facts}], RenderContext(kind="story.published", klass="public", links={"manage": _site_url(settings) + INACTIVE_LINK_ANCHOR, "unsubscribe": _site_url(settings) + INACTIVE_LINK_ANCHOR}))
        finally:
            themed.postal_address = None
    except (roundup_email.RoundupError, ValueError) as error:
        return refusal(422, "render_failed", str(error))
    subject = SUBJECT_PREFIX + rendered.subject
    message_id = None
    shows_email = bool(wanted.get("showEmail"))
    dry_run = bool(wanted.get("dryRun")) or shows_email
    if not dry_run:
        message_id = mailer.send(to_address=recipient, subject=subject, text=rendered.text, html=rendered.html, tags=dict(TEST_TAGS), headers=None)
    if message_id and remember is not None:
        remember(message_id)
    shown = {"html": rendered.html, "text": rendered.text} if shows_email else {}
    return reply(200, ok=True, sent=not dry_run, dryRun=dry_run, subject=subject, entries=len(issue.entries), to=recipient, htmlBytes=len(rendered.html.encode("utf-8")), **({"messageId": message_id} if message_id else {}), **shown)


def _site_url(settings: Settings) -> str:
    base = f"/{settings.base_path}" if settings.base_path else ""
    return settings.site_origin.rstrip("/") + base + "/"


def email_trial_send(event: Mapping[str, Any], environment: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The email function's answer to a direct invocation from the AppSync operation (``handler.email``); builds only what a test copy needs."""
    import os
    import time
    from email.utils import formataddr

    import boto3
    from caducus.notify.channels.email import SesMailer
    from caducus.notify.store import DynamoStore

    from papyrus_content.newsletter.postal import PostalAddress

    from .sending import SiteMailer, record_test_send

    environment = os.environ if environment is None else environment
    settings = Settings.from_environment(environment)
    mailer = SiteMailer(SesMailer(boto3.client("sesv2"), formataddr((settings.from_name, settings.from_address)), settings.configuration_set), settings.site_id, settings.configuration_set)
    store = DynamoStore(boto3.resource("dynamodb").Table(environment["TABLE_NAME"]))
    other = trial_copies.handle(store, event, _input(event), int(time.time()))
    if other is not None:
        return other
    return trial_send(settings, mailer, PostalAddress(settings.site_id, boto3.client("ssm")).resolve, event, remember=lambda message_id: record_test_send(store, message_id, time.time()), testers=lambda: trial_copies.tester_addresses(store))
