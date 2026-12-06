"""The conversion of sent roundup issues (features_backend/announcements/roundup-issue-conversion.feature, PPY-1e75aa). The newsletter table is an in-memory stand-in that REFUSES every
write, so a conversion that touched a reader's row would fail here; the Announcements are the in-memory records of the records specs."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from behave import given, step, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import issue_conversion, records  # noqa: E402
from papyrus_content.newsletter.store import _de, _ser  # noqa: E402

TABLE = "newsletter-table"
ACCOUNT = "site-send"
WORDS = "## [Slow water](https://machines.example/slow-water)\n\nThe week in machines."
HTML = "<html><body><h1>Slow water</h1><p>The week in machines.</p></body></html>"
PLAIN = "Slow water: the week in machines."


class ReadOnlyTable:
    """The newsletter table as the conversion reads it: the ``byList`` index of issues, the issue rows, their ``RENDER`` rows and the period rows. Any write is an error."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}
        self.calls: list[str] = []

    def put(self, row: dict) -> None:
        self.rows[(row["pk"], row["sk"])] = row

    def snapshot(self) -> dict:
        return json.loads(json.dumps({f"{pk}|{sk}": row for (pk, sk), row in self.rows.items()}, sort_keys=True, default=str))

    # reads
    def query(self, **options):
        self.calls.append("query")
        values = _de(options["ExpressionAttributeValues"])
        if options.get("IndexName") == "byList":
            items = [{"pk": row["pk"], "sk": row["sk"]} for row in self.rows.values() if row.get("gsiList") == values[":l"]]
        else:
            items = [row for row in self.rows.values() if row["pk"] == values[":p"] and row["sk"].startswith(values[":s"])]
        return {"Items": [_ser(item) for item in items]}

    def batch_get_item(self, RequestItems):
        self.calls.append("batch_get_item")
        keys = RequestItems[TABLE]["Keys"]
        return {"Responses": {TABLE: [_ser(self.rows[(_de(key)["pk"], _de(key)["sk"])]) for key in keys]}}

    def get_item(self, **options):
        self.calls.append("get_item")
        key = _de(options["Key"])
        row = self.rows.get((key["pk"], key["sk"]))
        return {"Item": _ser(row)} if row else {}

    # writes: refused
    def __getattr__(self, name):
        if name in ("put_item", "update_item", "delete_item", "batch_write_item", "transact_write_items"):
            def refuse(**_options):
                raise AssertionError(f"the conversion wrote to the newsletter table ({name}); it only reads it")
            return refuse
        raise AttributeError(name)


def table(context) -> ReadOnlyTable:
    return context.newsletter


def _items(context) -> dict:
    return context.backend.records.setdefault("Item", {})


@given("a newsletter table with the weekly list \"{list_id}\"")
def given_table(context, list_id):
    context.newsletter = ReadOnlyTable()
    context.issue_rows, context.run_output, context.conversion_exit = {}, None, None
    # one reader's history, which no conversion may touch
    table(context).put({"pk": "ISSUE#old-a", "sk": "SEND#reader-hid", "gsiHid": "reader-hid", "status": "sent", "at": "2026-11-10T09:00:00Z"})
    table(context).put({"pk": "SUPP#reader-hid2", "sk": "SUPP", "reason": "bounce", "at": "2026-11-05T09:00:00Z"})
    table(context).put({"pk": "SUB#reader-hid", "sk": "PROFILE", "status": "confirmed", "consent": {"at": "2026-10-01T09:00:00Z", "source": "signup form"}})
    context.account = ACCOUNT


def add_issue(context, issue_id, *, status, list_id="weekly", period=None, sent=True, counts=None, item=True):
    stamp = "2026-11-17T09:00:00Z"
    row = {"pk": f"ISSUE#{issue_id}", "sk": "META", "gsiList": "#issues", "issueId": issue_id, "listId": list_id, "kind": "roundup", "subject": "Machines: Nov 10 to Nov 16, 2026", "status": status,
           "counts": {name: 0 for name in ("queued", "sent", "failed", "suppressed", "skipped", "delivered", "bounced", "complained")} | (counts or {}), "createdAt": "2026-11-12T09:00:00Z", "updatedAt": stamp}
    if status != "draft":
        row.update(approvedBy="ada", approvedAt="2026-11-16T15:00:00Z", sendAt=stamp)
    if status == "sent":
        row.update(sentAt="2026-11-17T09:20:00Z", archiveUrl=f"https://machines.example/roundups/{issue_id}.html")
    if item:
        row["itemId"] = f"item-{issue_id}"
        _items(context)[f"item-{issue_id}"] = {"id": f"item-{issue_id}", "lineageId": f"lineage-{issue_id}", "versionNumber": 3, "bodyMarkus": WORDS}
    table(context).put(row)
    table(context).put({"pk": f"ISSUE#{issue_id}", "sk": "RENDER", "subject": row["subject"], "html": HTML, "text": PLAIN})
    if period:
        table(context).put({"pk": f"ROUNDUP#{list_id}", "sk": f"PERIOD#{period}", "issueId": issue_id, "at": "2026-11-12T09:00:00Z"})
    context.issue_rows[issue_id] = row


@given('the issue "{issue_id}" of "{list_id}" for the old period "{period}" was sent with {sent:d} sent, {failed:d} failed and {suppressed:d} suppressed')
def given_sent_issue(context, issue_id, list_id, period, sent, failed, suppressed):
    add_issue(context, issue_id, status="sent", list_id=list_id, period=period, counts={"queued": sent + failed + suppressed, "sent": sent, "failed": failed, "suppressed": suppressed, "delivered": sent - 5, "bounced": 2})


@given('the manual issue "{issue_id}" of "{list_id}" was sent with {sent:d} sent')
def given_manual_issue(context, issue_id, list_id, sent):
    add_issue(context, issue_id, status="sent", list_id=list_id, counts={"queued": sent, "sent": sent})


@given('the issue "{issue_id}" of "{list_id}" for the old period "{period}" is a draft')
def given_draft_issue(context, issue_id, list_id, period):
    add_issue(context, issue_id, status="draft", list_id=list_id, period=period)


@given('the issue "{issue_id}" of "{list_id}" for the old period "{period}" is {status}')
def given_status_period_issue(context, issue_id, list_id, period, status):
    add_issue(context, issue_id, status=status.replace(" ", "_"), list_id=list_id, period=period)


@given('the issue "{issue_id}" of "{list_id}" is {status}')
def given_status_issue(context, issue_id, list_id, status):
    add_issue(context, issue_id, status=status.replace(" ", "_"), list_id=list_id, period="2026-47" if status == "scheduled" else None)


def _run(context, command, *extra):
    from papyrus_content.announcements import issue_conversion as module

    out = io.StringIO()
    before = table(context).snapshot()
    context.before_rows = before
    context.conversion_exit = module.main([command, "--newsletter-table", TABLE, *extra], environment={"PAPYRUS_TENANT_ID": ACCOUNT}, client_factory=lambda: context.backend, table_client=table(context), out=out, announcements=context.announcements)
    context.run_output = out.getvalue()
    context.writes_after = len(context.backend.writes)


@step("the sent issues are converted")
def when_run(context):
    _run(context, "run", "--sends-frozen")


@when("the sent issues are converted again")
def when_run_again(context):
    context.first_output = context.run_output
    context.deliveries_before = [dict(row) for row in context.backend.rows("Delivery")]
    _run(context, "run", "--sends-frozen")


@when("the conversion is planned")
def when_plan(context):
    _run(context, "plan")


@when("the conversion is run as a dry run")
def when_dry_run(context):
    context.writes_before = len(context.backend.writes)
    _run(context, "run", "--dry-run")


@when("the converted issues are checked")
def when_check(context):
    _run(context, "check")


# --- what was made ----------------------------------------------------------------------------------------------------------------------------------------------


def decision(context, key):
    row = context.announcements.by_dedupe_key(key)
    assert row is not None, f"no Announcement {key}; the output said: {context.run_output}"
    return row


def email(context, key):
    rows = [row for row in context.deliveries.for_announcement(decision(context, key)["id"]) if row["channel"] == "email"]
    assert len(rows) == 1, rows
    return rows[0]


@then('the Announcement "{key}" exists and went at "{when}"')
def announcement_went(context, key, when):
    assert decision(context, key)["releaseAt"] == when and decision(context, key)["kind"] == "roundup", decision(context, key)


@then('the email Delivery of "{key}" is sent to the list "{list_id}" with the approver "{who}" at "{when}"')
def delivery_approved(context, key, list_id, who, when):
    row = email(context, key)
    assert row["state"] == records.SENT and list(row["audience"]) == [list_id], row
    assert (row["approvedBy"], row["approvedAt"], row["approvedVersion"]) == (who, when, 1), row


@then('the email Delivery of "{key}" keeps the archive address "{url}"')
def delivery_archive(context, key, url):
    assert email(context, key)["resultUrl"] == url, email(context, key)


@then('the email Delivery of "{key}" counts {sent:d} sent, {failed:d} failed and {suppressed:d} suppressed')
def delivery_counts(context, key, sent, failed, suppressed):
    counts = records.json_object(email(context, key)["counts"])
    assert (counts["sent"], counts["failed"], counts["suppressed"]) == (sent, failed, suppressed), counts


@then('the email Delivery of "{key}" has one attempt, which names the conversion')
def one_attempt(context, key):
    attempts = records.attempt_log(email(context, key))
    assert len(attempts) == 1 and attempts[0]["outcome"] == "sent" and "before roundups were Announcements" in attempts[0]["note"], attempts


@then("the catalog holds {count:d} Announcements and {deliveries:d} Deliveries")
@then("the roundup conversion catalog holds {count:d} Announcement and {deliveries:d} Delivery")
def holds(context, count, deliveries):
    assert len(context.backend.rows("AnnouncementDecision")) == count and len(context.backend.rows("Delivery")) == deliveries, (len(context.backend.rows("AnnouncementDecision")), len(context.backend.rows("Delivery")))


@then("the second run made 0 Announcements and changed no Delivery")
def second_run_same(context):
    assert "Made 0 Announcements" in context.run_output and "1 already converted" in context.run_output, context.run_output
    assert [dict(row) for row in context.backend.rows("Delivery")] == context.deliveries_before


@then('the words of the email Delivery of "{key}" are in S3, with the rendered mail kept beside them')
def words_in_s3(context, key):
    row = email(context, key)
    assert context.files.get(row["id"], "v1") == WORDS
    assert context.files.get(row["id"], issue_conversion.RENDER_HTML) == HTML and context.files.get(row["id"], issue_conversion.RENDER_TEXT) == PLAIN


@then("no catalog row holds the words, the HTML or the text of the issue")
def no_text_in_catalog(context):
    blob = json.dumps([context.backend.records.get(model, {}) for model in ("Delivery", "AnnouncementDecision")], default=str)
    for fragment in ("The week in machines", "<h1>", "Slow water: the week"):
        assert fragment not in blob, fragment
    assert all("html" not in row and "render" not in row for rows in context.backend.records.values() for row in rows.values() if row.get("id", "").startswith("announcement")), "a catalog row carries a render attribute"


@then("the newsletter table is exactly as it was, and nothing was written to it")
def table_untouched(context):
    assert table(context).snapshot() == context.before_rows
    assert "query" in table(context).calls


@then("every reader's send row, suppression row and consent evidence is still in the table")
def readers_kept(context):
    rows = table(context).rows
    assert ("ISSUE#old-a", "SEND#reader-hid") in rows and ("SUPP#reader-hid2", "SUPP") in rows and rows[("SUB#reader-hid", "PROFILE")]["consent"]["source"] == "signup form"


@then('the run said "{words}"')
def run_said(context, words):
    assert words in context.run_output, context.run_output


@then("the run exited with {code:d}")
def run_exit(context, code):
    assert context.conversion_exit == code, (context.conversion_exit, context.run_output)


@then("nothing was written to the catalog")
def nothing_written(context):
    assert len(context.backend.writes) == context.writes_before, context.backend.writes[context.writes_before:]


@when('the Delivery of "{key}" is changed to count {sent:d} sent')
def tamper(context, key, sent):
    row = email(context, key)
    context.deliveries._change(row, {"counts": {**records.json_object(row["counts"]), "sent": sent}}, by="someone", note="counts changed", now=context.now)


@then('the check names the issue "{issue_id}" and says its counts differ')
def check_names(context, issue_id):
    assert issue_id in context.run_output and "counts" in context.run_output, context.run_output


@when("the sent issues are converted without saying the sends are frozen")
def when_not_frozen(context):
    context.writes_before = len(context.backend.writes)
    try:
        _run(context, "run")
        context.refused = None
    except SystemExit as stop:
        context.refused = stop.code


@then("the command was refused for want of --sends-frozen")
def refused(context):
    assert context.refused == 2, context.refused
    assert len(context.backend.writes) == context.writes_before


@then('the Announcement "{key}" exists and announces the issue Story')
def announces_issue_story(context, key):
    stories = context.announcements.stories(decision(context, key)["id"])
    assert [link["objectId"] for link in stories] == ["item-issue-47"], stories


@then('the email Delivery of "{key}" is a draft for the list "{list_id}" that no one has approved')
def draft_delivery(context, key, list_id):
    row = email(context, key)
    assert (row["state"], row["approval"], list(row["audience"]), row.get("approvedVersion"), row.get("approvedBy")) == ("ready", "hard", [list_id], None, None), row
    assert not records.attempt_log(row)


@then('the words of the draft "{key}" are the issue Story\'s title as a heading and its body')
def draft_words(context, key):
    row = email(context, key)
    assert context.deliveries.text(row) == f"# Machines: Nov 10 to Nov 16, 2026\n\n{WORDS}\n"
    assert WORDS not in json.dumps(row, default=str)
