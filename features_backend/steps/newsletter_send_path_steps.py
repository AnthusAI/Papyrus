"""An approved issue's way out: the runner, the site's broadcast function, Caducus, and the site's flush function (features_backend/announcements/newsletter-send-path.feature, PPY-de0b7a).
The newsroom is the walkthroughs' (``walkthrough_steps.Newsroom``), so every scenario goes through the real functions; what is bent here is the line between them."""
from __future__ import annotations

from datetime import timedelta

from behave import given, then, when
from botocore.exceptions import ClientError, ReadTimeoutError
from walkthrough_steps import _utc, _words

from papyrus_content.announcements import records
from papyrus_content.announcements.attempts import HandoffBlocked, shown
from papyrus_content.announcements.counts import counts_of, counts_text
from papyrus_content.announcements.link_reads import stories_of_announcement
from papyrus_content.notifications import handler


def _sends_at(room, moment):
    """The clock comes to ``moment`` with nothing sent on the way: the scenario makes the run itself."""
    room.moves_to(_utc(moment) - timedelta(seconds=1))
    room.set_clock(_utc(moment))


def _runner_fails(room):
    try:
        room.sends_due(_words(room.now))
    except ConnectionError:
        return
    raise AssertionError("the run should have failed: the hand-over had no answer")


# --- the site's own check ---------------------------------------------------------------------------------------------------------------------------------


@when('an attempt is forced open on the unapproved issue "{key}" and handed to the site at "{moment}"')
def forced(context, key, moment):
    room = context.newsroom
    _sends_at(room, moment)
    row = room.delivery(key)
    entry = {"number": 1, "at": _words(room.now), "eventId": f"delivery:{row['id']}:a1", "outcome": "started", "by": "a mistake", "version": int(row["version"])}
    row = room.deliveries._change(row, {"attempts": [entry], "state": records.SENDING}, by="a mistake", note="forced", now=_words(room.now))
    try:
        room.channel().submit(row, room.deliveries.sent_text(row), entry["eventId"])
        context.refused = None
    except HandoffBlocked as blocked:
        context.refused = str(blocked)
    room.caducus_works()


@when('the runner\'s event for "{key}" names the list "{list_id}" at "{moment}"')
def other_list(context, key, list_id, moment):
    room = context.newsroom
    _sends_at(room, moment)
    original = room.broadcast_function

    def bent(name, payload):
        if payload["operation"] == "email_submit":
            payload = {**payload, "event": {**payload["event"], "lists": [list_id]}}
        return original(name, payload)

    room.broadcast_function = bent
    room.sends_due(_words(room.now))
    room.caducus_works()
    context.refused = records.attempt_log(room.delivery(key))[-1]["code"]


@then('the site refuses it because "{reason}"')
def refused(context, reason):
    assert context.refused and reason in context.refused, context.refused


@given('"{who}" lets the issue "{key}" go with the release command')
@when('"{who}" lets the issue "{key}" go with the release command')
def lets_go(context, who, key):
    room = context.newsroom
    room.deliveries.change_approval(room.delivery(key), records.NONE, by=who, now=_words(room.now))
    room.announcer_wakes()


@when('the assembler changes the words of "{key}"')
def machine_changes(context, key):
    from papyrus_content.announcements.delivery_versions import Versions

    room = context.newsroom
    row = room.delivery(key)
    text = room.deliveries.text(row) + "\n\nA line the machine added.\n"
    assert Versions(room.deliveries).redraft(row["id"], replaces=int(row["version"]), text=text, by="assembler", now=_words(room.now)).saved


# --- the line between the runner and the site -------------------------------------------------------------------------------------------------------------


@when('the runner hands over the attempt of "{key}" again')
def again(context, key):
    room = context.newsroom
    row = room.delivery(key)
    room.channel().submit(row, room.deliveries.sent_text(row), records.attempt_log(row)[-1]["eventId"])
    room.caducus_works()


@when('a second runner sweeps while the first is handing "{key}" over at "{moment}"')
def two_runners(context, key, moment):
    room = context.newsroom
    _sends_at(room, moment)
    original, inside = room.broadcast_function, []

    def slow(name, payload):
        if payload["operation"] == "email_submit" and not inside:
            inside.append(True)
            assert room.sends_due(_words(room.now)) == [], "the second runner sent the Delivery the first has open"
        return original(name, payload)

    room.broadcast_function = slow
    first = room.sends_due(_words(room.now))
    assert inside and [row["id"] for row in first] == [room.delivery(key)["id"]]
    room.caducus_works()


@when('the site\'s answer to the hand-over of "{key}" is lost at "{moment}"')
def answer_lost(context, key, moment):
    room = context.newsroom
    _sends_at(room, moment)
    original = room.broadcast_function

    def lost(name, payload):
        answer = original(name, payload)
        if payload["operation"] == "email_submit":
            raise ConnectionError("no answer")
        return answer

    room.broadcast_function = lost
    _runner_fails(room)
    room.broadcast_function = original


@when('the hand-over of "{key}" never reaches the site at "{moment}"')
def never_arrives(context, key, moment):
    room = context.newsroom
    _sends_at(room, moment)
    original = room.broadcast_function

    def lost(name, payload):
        if payload["operation"] == "email_submit":
            raise ConnectionError("not reached")
        return original(name, payload)

    room.broadcast_function = lost
    _runner_fails(room)
    room.broadcast_function = original


@when('the clock moves on to "{moment}" on a site with no notifications plugin')
def no_plugin(context, moment):
    def missing(name, payload):
        raise ClientError({"Error": {"Code": "ResourceNotFoundException", "Message": "Function not found"}}, "Invoke")

    context.newsroom.broadcast_function = missing
    context.newsroom.channel = lambda: _site_email(context.newsroom)
    context.newsroom.moves_to(_utc(moment))


@when('the clock moves on to "{moment}" on a site whose function is from before this release')
def old_function(context, moment):
    context.newsroom.broadcast_function = lambda name, payload: {"ok": False, "error": "record", "message": f"Unknown broadcast operation {payload['operation']!r}."}
    context.newsroom.channel = lambda: _site_email(context.newsroom)
    context.newsroom.moves_to(_utc(moment))


def _site_email(room):
    from papyrus_content.announcements.remote_broadcaster import function_name_for
    from papyrus_content.announcements.remote_email import site_email
    from papyrus_content.list_cadence.alert_text import alert_facts

    return site_email(function_name_for(room.name), lambda: room.lists, alert_facts, room.broadcast_function)


# --- the site's functions and the mail provider -----------------------------------------------------------------------------------------------------------


@when("the site's email and flush functions run")
def site_runs(context):
    context.newsroom.caducus_works()


@when('the site\'s email queue delivers every message twice, and the clock moves on to "{moment}"')
def twice(context, moment):
    room = context.newsroom
    original = room.site.queues.send

    def send(channel, body):
        original(channel, body)
        original(channel, body)

    room.site.queues.send = send
    room.moves_to(_utc(moment))


def _mailer(room, name, before):
    """The mail provider with one reader's request bent: ``before(message, send)`` makes the call."""
    mailer = room.site.mailer
    original = mailer.send

    def send(**message):
        if message["to_address"].startswith(f"{name}@"):
            return before(message, original)
        return original(**message)

    mailer.send = send


@when('the mail provider takes the message to "{name}" and its answer is lost, and the clock moves on to "{moment}"')
def provider_silent(context, name, moment):
    def silent(message, send):
        send(**message)
        raise ReadTimeoutError(endpoint_url="https://email.example.test")

    _mailer(context.newsroom, name, silent)
    context.newsroom.moves_to(_utc(moment))


@when('the email function stops right after "{name}" is mailed, and the clock moves on to "{moment}"')
def function_stops(context, name, moment):
    room = context.newsroom

    class Stopped(BaseException):
        """The function's process ended: nothing after this line runs."""

    def stops(message, send):
        send(**message)
        raise Stopped

    _mailer(room, name, stops)
    original = handler.email_with

    def redelivered(rt, batch):
        failed = []
        for record in batch["Records"]:
            try:
                assert original(rt, {"Records": [record]}) == {"batchItemFailures": []}
            except Stopped:
                failed.append(record)   # the queue shows an unanswered message again
        for record in failed:
            assert original(rt, {"Records": [record]}) == {"batchItemFailures": []}
        return {"batchItemFailures": []}

    handler.email_with = redelivered
    try:
        room.moves_to(_utc(moment))
    finally:
        handler.email_with = original


@when('the site\'s sending is paused, and the clock moves on to "{moment}"')
def paused(context, moment):
    def stopped(**message):
        raise ClientError({"Error": {"Code": "SendingPausedException", "Message": "paused"}}, "SendEmail")

    context.newsroom.site.mailer.send = stopped
    context.newsroom.moves_to(_utc(moment))


@when('recording the Stories fails once, and the clock moves on to "{moment}"')
def recording_fails(context, moment):
    room = context.newsroom
    original, failed = room.backend.upsert, []

    def upsert(model, record):
        if model == "SemanticRelation" and record["predicate"] == records.ANNOUNCES and record["subjectId"] == records.announcement_id("roundup:weekly:2026-W48") and not failed:
            failed.append(True)
            raise RuntimeError("network is down")
        return original(model, record)

    room.backend.upsert = upsert
    works = room.caducus_works

    def tolerant():
        try:
            works()
        except RuntimeError as error:
            assert "network is down" in str(error)

    room.caducus_works = tolerant
    room.moves_to(_utc(moment))
    assert failed
    room.caducus_works = works


@when('the mail provider reports that the message to "{name}" bounced')
def bounced(context, name):
    room = context.newsroom
    key = room.site.runtime.audience._keys.recipient(f"{name}@example.test")
    (row,) = [row for row in room.site.deliveries() if row["recipientKey"] == key]
    assert handler.ses_events_with(room.site.runtime, room.site.ses_event("Bounce", row["providerMessageId"], bounce={"bounceType": "Permanent"})) == "bounced"


@given('the readers "{names}" unsubscribe from everything before the week begins')
def unsubscribe(context, names):
    room = context.newsroom
    audience = room.site.runtime.audience
    now, room.site.clock.now = room.site.clock.now, _utc("2026-11-15T16:00:00Z")
    for name in names.split(", "):
        token = audience.manage_token(audience._keys.recipient(f"{name}@example.test"))
        assert room.site.act("unsubscribe", token=token)["statusCode"] == 200
    room.site.clock.now = now


# --- what is recorded -------------------------------------------------------------------------------------------------------------------------------------


@then('the issue "{key}" is "{state}" after {count:d} attempt, counting "{counts}"')
@then('the issue "{key}" is "{state}" after {count:d} attempts, counting "{counts}"')
def stands(context, key, state, count, counts):
    row = context.newsroom.delivery(key)
    assert (row["state"], len(records.attempt_log(row)), counts_text(counts_of(row))) == (state, count, counts), row


@then('the issue "{key}" is shown as "{words}"')
def is_shown(context, key, words):
    assert shown(records.attempt_log(context.newsroom.delivery(key))[-1])[1] == words


@then('the attempt of "{key}" says "{words}"')
def attempt_says(context, key, words):
    assert records.attempt_log(context.newsroom.delivery(key))[-1]["code"] == words


def _sent_stories(context, key):
    return [link["objectLineageId"] for link in stories_of_announcement(context.newsroom.backend, records.announcement_id(key))]


@then('the issue "{key}" is recorded as having sent "{stories}"')
def recorded(context, key, stories):
    assert sorted(_sent_stories(context, key)) == sorted(stories.split(", ")), _sent_stories(context, key)


@then('the issue "{key}" is recorded as having sent nothing')
def recorded_nothing(context, key):
    assert _sent_stories(context, key) == [], _sent_stories(context, key)


@then('its Announcement "{key}" is released')
def released(context, key):
    assert context.newsroom.announcements.by_dedupe_key(key)["state"] == records.RELEASED


@then("every message carries the reader's one-click unsubscribe")
def unsubscribe_headers(context):
    for call in context.newsroom.mail():
        assert call["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click" and call["headers"]["List-Unsubscribe"].startswith("<https://"), call["headers"]
