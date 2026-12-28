"""The X thread written with the article, and one X announcement for each Story (features_backend/announcements/announcement-story-thread.feature, PPY-0459bb).

The world is the thread world of ``x_article_thread_steps``: the announce agent's worker with its X part, the records, the guards, the runner and Caducus's x channel as a stand-in. What a person
does goes through the one operation table (``execute``): ``start-thread``, ``save-thread`` and ``schedule``, as a person or as an agent. What the Story does is what the Item change feed
does: its rows are published and the announce agent wakes. No network, no AWS, and never a real post.
"""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import delivery_text, post, story_thread, thread  # noqa: E402
from papyrus_content.images.handlers import Caller  # noqa: E402
from papyrus_content.announcements.eligibility import load_story  # noqa: E402

from announcements_steps import ORIGIN, runner, story, wake, x_row, x_rows  # noqa: E402,F401  (the same world as the announcement specs)
from x_article_thread_steps import AGENT, BODY, PERSON, _illustrate, _with_illustrations, hand_write, person_door, publish, site_addresses, TEXT_ONLY, thread_answer  # noqa: E402,F401

SUMMARY_AFTER_FIRST = 0


def live_rows(context):
    return [row for row in x_rows(context) if row["state"] != "superseded"]


def thread_posts(context):
    """The thread a person writes for the Article: a lead, a post for each picture with a text-only summary after the first, and the closing line with the Article's link."""
    link = post.tagged_link(ORIGIN + load_story(context.backend, context.lineage, addresses=site_addresses(context)).path)
    answer = thread_answer(summary_after=SUMMARY_AFTER_FIRST)
    pictures = thread.illustrations(BODY)
    posts = [{"text": answer["lead"], "kind": "lead", "picture": pictures[0].picture()}]
    for entry in answer["entries"]:
        posts.append({"text": entry["text"], "kind": "summary", "picture": None} if entry["illustration"] == TEXT_ONLY
                     else {"text": entry["text"], "kind": "illustration", "picture": pictures[entry["illustration"]].picture()})
    posts.append({"text": f"{answer['closing']}\n\n{link}", "kind": "link", "picture": None})
    return posts


def write_for(context, caller=PERSON, **arguments):
    posts = thread_posts(context)
    context.thread_refusal = None
    context.envelope = person_door(context, "announcements_thread_start", {"story": context.lineage, **({"posts": posts} if arguments.get("posts", True) else {}), **({"agent": arguments["agent"]} if arguments.get("agent") else {})}, caller)
    if not context.envelope["ok"]:
        context.thread_refusal = context.envelope["error"]
    else:
        context.thread_delivery = context.envelope["result"]["id"]
    return context.envelope


# --- givens -------------------------------------------------------------------------------------------------------------------------------------------


@given("a person wrote a thread with a text-only summary after the first picture before the {stars:d}-star Article was published")
def _wrote_for_stars(context, stars):
    hand_write(context, thread_answer(summary_after=SUMMARY_AFTER_FIRST), stars=stars)


@given("a {stars:d}-star Article that is not published yet")
def _unpublished(context, stars):
    story(context, stars=stars, published=False)
    _illustrate(context, BODY)
    context.unpublished = context.lineage


@given('the person sets the thread to go out at "{when}"')
def _schedule(context, when):
    answer = person_door(context, "announcements_schedule", {"delivery": context.thread_delivery, "at": when})
    assert answer["ok"], answer


@given("a person withdraws the X Delivery")
def _withdraw(context):
    from papyrus_content.announcements.withdrawals import Withdrawals

    withdrawn = Withdrawals(context.deliveries, context.announcements).withdraw(x_row(context)["id"], by="ellie", now=context.now)
    assert withdrawn["state"] == "withdrawn", withdrawn


# --- whens --------------------------------------------------------------------------------------------------------------------------------------------


@when("the Article is published")
def _publish(context):
    publish(context, context.unpublished or context.lineage)
    context.unpublished = None


@when("the Article is published again")
def _published_again(context):
    publish(context)


@when("a corrected version of the Article is published")
def _corrected(context):
    for table in (context.backend.items, context.backend.published):
        for row in table.values():
            if row.get("lineageId") == context.lineage:
                row["versionNumber"] = int(row.get("versionNumber") or 1) + 1
    wake(context)


@when("the announce agent wakes again for the Article")
def _wakes(context):
    wake(context)


@when("a {stars:d}-star Article with three illustrations is published")
def _publish_stars(context, stars):
    _with_illustrations(context, stars=stars)


@when("a person writes a thread for that Article with a text-only summary after the first picture")
def _person_writes(context):
    write_for(context)


@when("an AI agent writes a thread for that Article on behalf of a person")
def _agent_writes_for_person(context):
    write_for(context, Caller(kind="agent", subject="ellie"), agent="Claude")
    assert context.envelope["ok"], context.envelope


@when("an AI agent with no signed-in person writes a thread for that Article")
def _agent_writes_alone(context):
    write_for(context, Caller(kind="agent", subject=""))


@when("a person starts the thread for that Article")
def _person_starts(context):
    write_for(context, posts=False)
    assert context.envelope["ok"], context.envelope


# --- thens --------------------------------------------------------------------------------------------------------------------------------------------


@given("the Story has exactly one Announcement and one live X Delivery, {kind}")
@then("the Story has exactly one Announcement and one live X Delivery, {kind}")
def _one_of_each(context, kind):
    assert len(context.announcements.for_story(context.lineage)) == 1, context.announcements.for_story(context.lineage)
    rows = live_rows(context)
    assert len(rows) == 1, [(row["id"], row["state"]) for row in x_rows(context)]
    row = context.deliveries.get(rows[0]["id"])
    if kind == "the thread a person wrote":
        assert story_thread.is_hand_written(row) and row["state"] != "drafted", row
    elif kind == "a draft a person wrote":
        assert story_thread.is_hand_written(row) and row["state"] == "drafted", row
    elif kind == "the single post":
        assert row["draftedBy"] == "machine" and not thread.is_thread(row), row
    else:
        raise AssertionError(kind)


@then("the thread was started by the person via their agent")
def _started_via_agent(context):
    row = context.deliveries.get(live_rows(context)[0]["id"])
    assert "ellie via cli (Claude)" in str(row["history"]), row["history"]


@then("the Story has no X Delivery")
def _none(context):
    assert x_rows(context) == []


@then("the model was never asked to draft anything")
def _never_asked(context):
    assert context.model_calls == [], context.model_calls


@then("the model was asked for one post")
def _asked_once(context):
    assert len(context.model_calls) == 1, context.model_calls


@then("the single post is superseded by the thread and can no longer send")
def _superseded(context):
    old = context.deliveries.get(x_row(context, generation=1)["id"])
    new = context.deliveries.get(x_row(context, generation=2)["id"])
    assert old["state"] == "superseded" and old["supersededBy"] == new["id"] and story_thread.is_hand_written(new), (old, new)
    from papyrus_content.announcements.x_runner import NotSendable
    from papyrus_content.announcements.attempts import AttemptRefused, NotReleasable

    try:
        runner(context).send(old["id"], now="2030-01-01T00:00:00Z")
    except (NotSendable, NotReleasable, AttemptRefused) as refused:
        assert "superseded" in str(refused), refused
    else:
        raise AssertionError("the replaced single post was sent")
    assert context.x.submissions == []


@then('the thread is refused saying "{words}"')
def _refused_saying(context, words):
    assert context.thread_refusal is not None and words in context.thread_refusal["message"], context.envelope


@then('the thread is refused as "{code}"')
def _refused_as(context, code):
    assert context.thread_refusal is not None and context.thread_refusal["code"] == code, context.envelope


@then('the thread refusal also says "{words}"')
def _refusal_says(context, words):
    assert words in context.thread_refusal["message"], context.thread_refusal


@then("the thread so far is one post, the link post, with the Article's tagged link")
def _skeleton(context):
    row = context.deliveries.get(live_rows(context)[0]["id"])
    posts = thread.posts_in(row, delivery_text.sendable_entry(row), context.deliveries.text(row))
    assert [(item.kind, item.text) for item in posts] == [("link", f"{ORIGIN}/{context.lineage}?utm_source=x&utm_medium=social&utm_campaign=announcement")], posts


@then("the announce agent said the thread is not finished")
def _not_finished(context):
    assert any("not finished" in note for note in context.last.notes), context.last.notes


# --- a thread written after its Story published (a thread goes out at its first complete save, under the publication's review) ---------------------------


@given("the publication's review cannot be read where the thread is saved")
def _policy_unreadable(context):
    context.policy_unreadable = True


@when("the person saves the thread with a text-only summary after the first picture")
def _person_saves(context):
    row = context.deliveries.get(context.thread_delivery)
    context.envelope = person_door(context, "announcements_thread_save", {"delivery": row["id"], "replaces": int(row["version"]), "posts": thread_posts(context)})
    assert context.envelope["ok"], context.envelope


@when('the person moves the thread to "{when}"')
def _person_moves(context, when):
    answer = person_door(context, "announcements_schedule", {"delivery": context.thread_delivery, "at": when})
    assert answer["ok"], answer


@then("the thread is a draft that waits for its first complete save")
def _waits_for_save(context):
    from papyrus_content.announcements.edit_handlers import WAITS_FOR_SAVE

    row = context.deliveries.get(context.thread_delivery)
    assert row["state"] == "drafted" and story_thread.is_hand_written(row), row
    assert context.envelope["result"]["waits"] == WAITS_FOR_SAVE and WAITS_FOR_SAVE in context.envelope["result"]["words"], context.envelope


@then("the X Delivery is ready under the review the publication's policy gives")
def _ready_under_policy(context):
    from papyrus_content.announcements.review_policy import choose
    from x_article_thread_steps import thread_policy

    row = context.deliveries.get(live_rows(context)[0]["id"])
    expected = choose(thread_policy(context), channel=story_thread.CHANNEL, kind=story_thread.STORY_PUBLISHED)
    assert row["state"] == "ready", row
    assert (row["approval"], row["approvalPolicy"]) == (expected.approval, expected.policy), (row["approval"], row["approvalPolicy"], expected)


@then("the X Delivery waits for a person to release it")
def _waits_for_person(context):
    row = context.deliveries.get(live_rows(context)[0]["id"])
    assert row["approval"] == "hard" and row["approvalPolicy"] != story_thread.AWAITING_POLICY, row


@then('the thread start says "{words}"')
def _start_says(context, words):
    assert context.envelope["ok"] and words in context.envelope["result"]["words"], context.envelope
