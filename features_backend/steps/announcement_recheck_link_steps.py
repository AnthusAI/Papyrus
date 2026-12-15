"""A Delivery blocked at send time by the link check is checked again at the next wake once the site's address changed (features_backend/announcements/announcement-link-recheck.feature).
The world is the one announcements_steps.py builds."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parent))
from announcements_steps import NOW_ISO, ORIGIN, story, try_send, wake, x_row, x_row_fresh  # noqa: E402
from papyrus_content.announcements import blocked_drafts, records  # noqa: E402
from papyrus_content.announcements.attempts import NotReleasable  # noqa: E402,F401
from papyrus_content.announcements.link_guard import LINK_BLOCKED_CODE, LinkGuardRejected, verify_delivery  # noqa: E402
from papyrus_content.announcements.withdrawals import Withdrawals  # noqa: E402
from papyrus_content.announcements.x_channel import XChannel  # noqa: E402
from papyrus_content.announcements.x_runner import XRunner  # noqa: E402


def _runner(context, *, guard, origin):
    channel = XChannel(context.x, budget_wait_until=lambda: None)
    withdrawals = Withdrawals(context.deliveries, context.announcements, removers=lambda row: channel)
    return XRunner(context.deliveries, withdrawals, channel, context.control, by="deliver", link_guard=guard, site_origin=origin)


def _send(context, runner):
    try_send(context, lambda: runner.send(x_row(context)["id"], now=context.now))


@given("the deliver side sends the X Delivery while the site's public address is not set")
@when("the deliver side sends the X Delivery while the site's public address is not set")
def _send_without_origin(context):
    _send(context, _runner(context, guard=lambda row, text: verify_delivery(context.backend, row, text, site_origin=""), origin=""))


@given("the deliver side sends the X Delivery and the link check refuses it for the Story's own page")
def _send_refused_for_page(context):
    def guard(row, text):
        raise LinkGuardRejected("the Story URL answered with HTTP 404; nothing was sent")

    _send(context, _runner(context, guard=guard, origin=ORIGIN))


@given("the X Delivery was blocked at send time by a link check that recorded no address")
def _blocked_unrecorded(context):
    row = x_row_fresh(context)
    older = [{key: value for key, value in check.items() if key != "siteOrigin"} for check in records.json_list(row["checks"])]   # a Delivery written before the address was recorded
    row = context.deliveries._change(row, {"checks": older}, by="announce", note="as written before the site address was recorded", now=NOW_ISO)
    context.deliveries.block(row, f"{LINK_BLOCKED_CODE}: the publication's configured public origin is not a plain HTTPS site address", by="deliver", now=NOW_ISO)


@when("the site's public address is fixed and the announce agent wakes for the Article")
def _fixed_and_wake(context):
    context.origin = ORIGIN
    wake(context)


@when("the site's public address is fixed")
def _fixed(context):
    context.origin = ORIGIN


@when("another Article is published and the announce agent wakes for it")
def _another(context):
    context.first_lineage = context.lineage
    story(context)
    wake(context)


@then("the X Delivery is ready and due again")
def _ready_and_due(context):
    row = x_row_fresh(context)
    assert row["state"] == "ready" and row.get("blockedReason") is None and row.get("dueAt"), row


@then("the X Delivery keeps its first attempt in the log")
def _keeps_attempt(context):
    log = records.attempt_log(x_row_fresh(context))
    assert log and log[0]["outcome"] == "refused" and log[0]["code"].startswith(LINK_BLOCKED_CODE), log


@then("exactly {count:d} attempt is recorded")
def _attempts(context, count):
    assert len(records.attempt_log(x_row_fresh(context))) == count, x_row_fresh(context)


@then("the X Delivery records that the check ran with no site address among its inputs")
def _records_origin(context):
    assert blocked_drafts.recorded_origin(x_row_fresh(context)) == "", x_row_fresh(context).get("checks")


@then("the X Delivery is still blocked because the link could not be verified")
def _still_blocked(context):
    assert blocked_drafts.blocked_for_link(x_row_fresh(context)), x_row_fresh(context)


@then("the first Article's X Delivery is still blocked because the link could not be verified")
def _first_still_blocked(context):
    rows = [row for row in context.backend.rows("Delivery") if row["channel"] == "x" and blocked_drafts.blocked_for_link(row)]
    assert len(rows) == 1, rows


@given('the Delivery\'s words link the Story at its old address "{path}"')
def _old_address(context, path):
    original = context.deliveries.text
    context.deliveries.text = lambda row: f"Words. {ORIGIN}{path}?utm_source=x" if row["id"] == x_row(context)["id"] else original(row)


@then("the X Delivery's words link the Story at the address the site names it at now")
def _new_address(context):
    context.deliveries.__dict__.pop("text", None)
    row = x_row_fresh(context)
    text = context.deliveries.text(row)
    assert "/old/address.html" not in text and ORIGIN in text, text


@given("the Article's page declares no share picture")
def _page_without_picture(context):
    from papyrus_content.announcements.link_guard import VerifiedShare

    context.no_picture_share = lambda row, text: VerifiedShare(canonical_url=f"{ORIGIN}/articles/a/", image=None)


@when("the deliver side sends the X Delivery with that page")
def _send_plain(context):
    _send(context, _runner(context, guard=context.no_picture_share, origin=ORIGIN))


@then("the post is handed over with no image attached")
def _no_image_attached(context):
    events = list(context.x.events.values())
    assert len(events) == 1 and events[0]["image"] is None, events


@then("no share image is required for it")
def _no_image_required(context):
    assert list(context.x.events.values())[0]["imageRequired"] is False
