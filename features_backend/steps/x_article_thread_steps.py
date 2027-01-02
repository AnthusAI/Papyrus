"""Illustrated X threads for Articles (features_backend/announcements/announcement-article-threads.feature, PPY-3a265b).

The pieces are the real ones of the announcement specs (``announcements_steps``): the announce agent's worker with its X part, the records, the spend guard, the one account worker and the
runner. What is stood in for is the world: the model (it answers a thread's schema with the thread a spec describes), the published page's pictures (the link guard answers with the pictures'
descriptions), and Caducus's x channel (``fakes.FakeX``, which posts a thread one post at a time as the proposed Caducus contract says). No network, no AWS, and never a real post.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import channel, edit_handlers, operations, post, records, thread  # noqa: E402
from papyrus_content.announcements.eligibility import load_story  # noqa: E402
from papyrus_content.announcements.delivery_versions import Versions  # noqa: E402
from papyrus_content.announcements.link_guard import VerifiedShare  # noqa: E402
from papyrus_content.images.handlers import Caller, execute  # noqa: E402

import json  # noqa: E402

from announcements_steps import (  # noqa: E402,F401  (the same world as the announcement specs)
    ORIGIN, PRICES, mom, policy_state, runner, save, services, site_addresses, site_urls, story, wake, x_row, x_row_fresh,
)

MEDIA_PRICE = 0.005
PERSON = Caller(kind="person", subject="ellie", is_admin=False)
AGENT = Caller(kind="agent", subject="announce")
BODY = """## Secrets

A system can keep a secret from itself.

::image{src="assets/a/one.png" srcDark="assets/a/one.dark.png" alt="A box with a secret inside" caption="One box"}

## Channels

Information flows along channels.

![Two boxes joined by an arrow](assets/a/two.png)
![Two boxes joined by an arrow](assets/a/two.dark.png)

## Layers

Layers matter here.

::image{src="assets/a/three.png" alt="Three layers" caption="Three layers"}
"""
LEAD = "A system can keep a secret from itself."
POINTS = ["A box can hold a secret inside.", "Information flows along channels.", "Layers matter here."]
TEXT_ONLY = -1
SUMMARY = "Information flows along channels."
CLOSING = "The full essay is here:"


def thread_answer(*, summary_after=None, leave_out_last=False):
    entries = [{"illustration": number if number else TEXT_ONLY, "text": text} for number, text in enumerate(POINTS)]
    if leave_out_last:
        entries = entries[:2]
    if summary_after is not None:
        entries.insert(summary_after + 1, {"illustration": TEXT_ONLY, "text": SUMMARY})
    return {"lead": LEAD, "entries": entries, "closing": CLOSING}


def _capability(context):
    """Whether the installed Caducus can post a thread, as every check of it asks (the settings checks, and the fake channel's own answer)."""
    if getattr(context, "thread_patch", None) is None:
        context.thread_caducus = True
        # The Caducus that sends is the backend's: the function's own check (``actions``) and the X status it serves (``capabilities``) both read it. The caller never asks its own install.
        context.thread_patch = patch.object(channel, "thread_supported", lambda: context.thread_caducus)
        context.thread_patch.start()
        context.add_cleanup(context.thread_patch.stop)
    context.x.threads_supported = context.thread_caducus
    context.functions.connected = {**context.functions.connected, "capabilities": channel.capabilities()}


def _guard(context):
    """The link guard's answer for a thread: the Story's page, and each picture the plan names with a description of its (stand-in) bytes."""
    def guard(row, text):
        posts = thread.posts_of(row, text) if thread.is_thread(row) else []
        media = tuple({"url": f"{ORIGIN}/m/{post_.picture['source'].split('/')[-1]}", "sha256": hashlib.sha256(post_.picture["alt"].encode()).hexdigest(), "contentType": "image/png", "size": 1000}
                      for post_ in posts if post_.picture)
        return VerifiedShare(canonical_url=ORIGIN, image={"url": f"{ORIGIN}/share.jpg", "sha256": "0" * 64, "contentType": "image/jpeg", "size": 1000}, media=media)

    context.link_guard = guard


def _site(context, *, mode, rules, connected=False):
    mom(context, mode="dry_run")
    changes = {"mode": mode, "rules": [{"storyTypes": rules, "sections": [], "minStars": 5}], "prices": {**PRICES, "mediaUpload": MEDIA_PRICE}}
    context.functions.connected = {"connection": "connected", "accountId": "mom", "handle": "@mom_test", "scopes": ["tweet.write", "media.write"]}
    _capability(context)
    save(context, **changes)
    _guard(context)


def _illustrate(context, body):
    for table in (context.backend.items, context.backend.published):
        for row in table.values():
            if row.get("lineageId") == context.lineage:
                row["bodyMarkus"] = body


def publish(context, lineage=None):
    """The Story's page goes live: its rows are published and the announce agent wakes for the change, as the Item change feed wakes it."""
    lineage = lineage or context.lineage
    head = context.backend.items[f"{lineage}-v1"]
    head.update(status="published", stage="published", versionPublishedAt="2026-11-20T09:30:00Z")
    context.backend.published[f"published-{lineage}"] = {**head, "id": f"published-{lineage}", "sourceItemId": head["id"]}
    wake(context, lineage)


def _with_illustrations(context, stars=5, story_type="article", body=BODY):
    """An Article with illustrations is published. When a person wrote its thread first (``hand_write``) that Story is the one published; otherwise it is a new Story."""
    if getattr(context, "unpublished", None):
        publish(context, context.unpublished)
        context.unpublished = None
        return
    story(context, stars=stars, story_type=story_type)
    _illustrate(context, body)
    wake(context)


def thread_policy(context):
    """The publication's agent policy as the write door reads it for a person's thread of a published Story; a spec may say it cannot be read there."""
    if getattr(context, "policy_unreadable", False):
        from papyrus_content.images.handlers import ImageOperationError

        raise ImageOperationError("service_unavailable", "The publication's review cannot be read here (this function has no PAPYRUS_SITE_BUCKET or PAPYRUS_TENANT_ID)")
    return policy_state(context)


def handlers(context):
    from papyrus_content.announcements import edit_handlers

    edit_handlers._publication = lambda client: "publication"   # the publication's key is read from the site's own record, which these specs do not build
    stories = lambda client, lineage: load_story(client, lineage, addresses=site_addresses(context))   # noqa: E731
    table = edit_handlers.signed_in_handlers(client_factory=lambda: context.backend, files=context.files, clock=lambda: context.now, stories=stories,
                                             settings=lambda client: context.functions.read(), rules=lambda client, section, language, channel: {"document": {"guidelineFiles": []}, "layers": []})
    environ = {"SITE_ORIGIN": getattr(context, "origin", ORIGIN), "SITE_URLS_JSON": json.dumps(site_urls(context))}
    table["announcements_thread_start"] = lambda arguments, caller: edit_handlers.thread_start(
        context.backend, arguments, caller, None, context.files, context.now, stories=stories, account=lambda client: context.functions.status()["accountId"],
        environ=environ, policy_of=lambda client: thread_policy(context))
    table["announcements_thread_save"] = lambda arguments, caller: edit_handlers.thread_save(context.backend, arguments, caller, None, context.files, context.now, stories=stories,
                                                                                             environ=environ, policy_of=lambda client: thread_policy(context))   # the write door's own SITE_ORIGIN and SITE_URLS_JSON
    return table


def person_door(context, operation, arguments, caller=PERSON):
    context.envelope = execute(operation, arguments, caller, handlers(context))
    return context.envelope


def hand_write(context, answer, *, lineage=None, stars=5, story_type="article", body=BODY):
    """A person writes the Story's thread before it publishes, through the one operation table: ``start-thread`` makes the draft with the Story's link, ``save-thread`` saves the posts
    ``answer`` describes (the lead, a post for each picture or summary, and the closing line before the link)."""
    if lineage is None:
        story(context, stars=stars, published=False, story_type=story_type)
        _illustrate(context, body)
        context.unpublished = context.lineage
    link = post.tagged_link(getattr(context, "origin", ORIGIN) + load_story(context.backend, context.lineage, addresses=site_addresses(context)).path)
    pictures = thread.illustrations(body)
    posts = [{"text": answer["lead"], "kind": "lead", "picture": pictures[0].picture()}]
    for entry in answer["entries"]:
        if entry["illustration"] == TEXT_ONLY:
            posts.append({"text": entry["text"], "kind": "summary", "picture": None})
        else:
            posts.append({"text": entry["text"], "kind": "illustration", "picture": pictures[entry["illustration"]].picture()})
    posts.append({"text": f"{answer['closing']}\n\n{link}", "kind": "link", "picture": None})
    started = person_door(context, "announcements_thread_start", {"story": context.lineage, "posts": posts})
    assert started["ok"], started
    context.thread_delivery = started["result"]["id"]


# --- givens -------------------------------------------------------------------------------------------------------------------------------------------


@given("the site announces Articles and Posts rated 5 stars, in Dry run")
def _plain_dry(context):
    _site(context, mode="dry_run", rules=["article", "post"])


@given("the site announces Articles and Posts rated 5 stars, with announcements On")
def _plain_on(context):
    _site(context, mode="on", rules=["article", "post"])


@given("a person wrote a thread with a text-only summary after the first picture before the Article was published")
def _thread_with_summary(context):
    hand_write(context, thread_answer(summary_after=0))


@given("Caducus cannot post a thread yet")
def _cannot(context):
    _capability(context)
    context.thread_caducus = False
    _capability(context)


def _install_caducus(context, flags):
    """Put the Caducus the function that serves the X status carries in front of the import (``flags`` is what its x channel module says; ``None`` is no Caducus at all).
    The status is then built by the real ``XAccounts.status`` and the real ``channel.capabilities``: nothing of Papyrus's own answer is stood in for."""
    import types

    for patcher in (getattr(context, "thread_patch", None),):
        if patcher is not None:
            patcher.stop()
    names = ["caducus", "caducus.notify", "caducus.notify.channels", "caducus.notify.channels.x"]
    if flags is None:
        modules = {name: None for name in names}   # an import of it raises ImportError, as in a function that does not carry Caducus
    else:
        modules = {name: types.ModuleType(name) for name in names}
        for key, value in flags.items():
            setattr(modules["caducus.notify.channels.x"], key, value)
        modules["caducus.notify.channels"].x = modules["caducus.notify.channels.x"]
    patcher = patch.dict(sys.modules, modules)
    patcher.start()
    context.add_cleanup(patcher.stop)


def _serve_status(context):
    from types import SimpleNamespace

    from papyrus_content.announcements.x_account import XAccounts

    accounts = XAccounts.__new__(XAccounts)
    accounts.connection = SimpleNamespace(get=lambda: {"status": "connected", "accountId": "mom", "handle": "@mom_test", "scopes": ["tweet.write", "media.write"]})
    context.served_status = accounts.status()
    context.functions.connected = context.served_status


@given("the function that serves the X status carries Caducus 0.7.0")
def _status_function_with_caducus(context):
    _install_caducus(context, {"THREAD_SUPPORTED": True, "NATIVE_IMAGE_UPLOAD_SUPPORTED": True})


@given("the function that serves the X status carries a Caducus that cannot post a thread")
def _status_function_with_old_caducus(context):
    _install_caducus(context, {})


@given("the function that serves the X status carries no Caducus")
def _status_function_without_caducus(context):
    _install_caducus(context, None)


@when("the X status is served")
def _status_served(context):
    _serve_status(context)


@then("the X status reports that a hand-written thread can be sent: {answer}")
def _status_reports(context, answer):
    assert context.served_status["capabilities"]["articleThreads"] is (answer == "yes"), context.served_status["capabilities"]


@given("the budget is ${amount} for the cycle")
def _budget(context, amount):
    save(context, budget=amount)


@given("X will accept only {count:d} posts of it")
def _accept_only(context, count):
    context.thread_run = {"stop_after": count}


@given("X gives no clear answer after {count:d} posts of it")
def _no_clear_answer(context, count):
    context.thread_run = {"stop_after": count, "ambiguous": True}


@when("X accepts the rest")
def _accepts_rest_when(context):
    context.thread_run = {}


@given("a person removes the second post from the Delivery's words")
def _remove_post(context):
    row = x_row_fresh(context)
    posts = thread.split_posts(context.deliveries.text(row))
    context.words_refusal = None
    try:
        Versions(context.deliveries).save(row["id"], replaces=int(row["version"]), text=thread.join_posts([posts[0], *posts[2:]]), by="ellie", now=context.now)
    except records.RecordError as refused:
        context.words_refusal = refused


@given("the X Delivery is an older thread, drafted before its posts were recorded")
def _older_thread(context):
    """The Delivery as a thread was recorded before PPY-6e1170: its words are plain, and a check named thread holds what the words do not say (each post's kind and picture)."""
    row = x_row_fresh(context)
    posts = Versions(context.deliveries).thread_posts(row)
    plan = {"name": thread.CHECK, "passed": True, "problems": [], "estimate": {},
            "posts": [{"kind": post_.kind, "media": ({"src": post_.picture["source"], "srcDark": post_.picture["sourceDark"], "alt": post_.picture["alt"], "caption": post_.picture["caption"]}
                                                       if post_.picture else None)} for post_ in posts]}
    versions = [{key: value for key, value in entry.items() if key != thread.POSTS} for entry in records.json_list(row["versions"])]
    context.backend.records["Delivery"][row["id"]].update(versions=json.dumps(versions), checks=json.dumps([*records.json_list(row.get("checks")), plan]))
    assert thread.plan_of(x_row_fresh(context)) is not None and not records.json_list(x_row_fresh(context)["versions"])[0].get(thread.POSTS)


@then('the words were refused saying "{words}"')
def _words_refused(context, words):
    assert context.words_refusal is not None and words in str(context.words_refusal), context.words_refusal
    assert x_row_fresh(context)["version"] == 1, "nothing was saved"

@given("the X Delivery reads \"{words}\"")
def _reads_given(context, words):
    from announcements_steps import words_of

    assert words_of(x_row_fresh(context)) == words, (words_of(x_row_fresh(context)), x_row_fresh(context).get("blockedReason"))


# --- whens --------------------------------------------------------------------------------------------------------------------------------------------


@when("a 5-star Article with three illustrations is published")
def _publish_article(context):
    _with_illustrations(context)


@given("a 5-star Article with three illustrations is published")
def _publish_article_given(context):
    _with_illustrations(context)


@when("a person retries the X Delivery")
def _retry(context):
    operations.retry_delivery(services(context), x_row(context)["id"], by="ellie", now=context.now)


@when("a person reads the account and reconciles the {count:d} posts that are there")
def _reconcile(context, count):
    row = x_row_fresh(context)
    confirmed = [post_["id"] for post_ in context.x.thread_posts][:count]
    thread.reconcile(context.deliveries, row, confirmed, by="ellie", now=context.now)


# --- thens --------------------------------------------------------------------------------------------------------------------------------------------


@then("the X Delivery is one post with no thread plan")
def _single(context):
    row = x_row_fresh(context)
    assert not thread.is_thread(row) and not thread.is_thread_text(context.deliveries.text(row)), context.deliveries.text(row)
    assert context.deliveries.text(row).count("https://machines.example/") == 1


def _posts(context):
    row = x_row_fresh(context)
    assert thread.is_thread(row), "the X Delivery is not a thread"
    return Versions(context.deliveries).thread_posts(row)


@then("the thread has these posts in order")
def _posts_in_order(context):
    posts = _posts(context)
    words = thread.split_posts(context.deliveries.text(x_row_fresh(context)))
    assert len(words) == len(context.table.rows) == len(posts), (words, posts)
    for row, entry in zip(context.table, posts):
        assert entry.kind == row["kind"], (entry, dict(row.items()))
        assert (entry.picture["source"] if entry.picture else "") == row["picture"], entry
        assert (entry.picture["alt"] if entry.picture else "") == row["alt text"], entry


@then("the three pictures are distinct although the first and the second also have dark versions")
def _distinct(context):
    pictures = [entry.picture for entry in _posts(context) if entry.picture]
    assert len(pictures) == 3 and len({item["source"] for item in pictures}) == 3
    assert [item["sourceDark"] for item in pictures] == ["assets/a/one.dark.png", "assets/a/two.dark.png", None]


@then("the lead has no link and the thread has exactly one link, the Article's tagged utm_source=x, utm_medium=social and utm_campaign=announcement, in its last post")
def _one_link(context):
    words = thread.split_posts(context.deliveries.text(x_row_fresh(context)))
    assert "http" not in words[0] and sum(part.count("http") for part in words) == 1
    assert words[-1].endswith(f"https://machines.example/{context.lineage}?utm_source=x&utm_medium=social&utm_campaign=announcement"), words[-1]


@then("every post of the thread weighs no more than {limit:d}")
def _weights(context, limit):
    assert all(post.weighted_length(part) <= limit for part in thread.split_posts(context.deliveries.text(x_row_fresh(context))))


@then("the preview of the X Delivery shows {count:d} posts and an estimated total cost of {total}")
def _preview(context, count, total):
    row = x_row_fresh(context)
    caller = Caller(kind="person", subject="ellie", is_admin=False)
    shown = edit_handlers.preview(context.backend, {"delivery": row["id"]}, caller, context.policy, context.files, now=context.now,
                                  rules=lambda client, section, language, channel: {"document": {"guidelineFiles": []}, "layers": []}, settings=lambda client: context.functions.read(),
                                  stories=lambda client, lineage: load_story(client, lineage, addresses=site_addresses(context))).result
    assert shown["rendering"]["thread"] and len(shown["rendering"]["posts"]) == count, shown["rendering"]
    assert shown["thread"]["estimate"]["total"] == total and shown["thread"]["estimate"]["posts"] == count and len(shown["thread"]["posts"]) == count, shown["thread"]
    assert shown["passed"] is True, shown


@then('the X Delivery reads, starting with "{words}"')
def _starts(context, words):
    from announcements_steps import words_of

    assert words_of(x_row_fresh(context)).startswith(words), words_of(x_row_fresh(context))


def _thread_events(context):
    return [event for event in context.x.events.values() if "thread" in event]


@then("that event holds the thread's {count:d} posts in order, the last carrying the Article's link")
def _event_posts(context, count):
    (event,) = _thread_events(context)
    assert [item["text"] for item in event["thread"]] == thread.split_posts(context.deliveries.text(x_row_fresh(context)))
    assert len(event["thread"]) == count and event["url"] in event["thread"][-1]["text"] and event["after"] == []


@then("the event describes three pictures, each with the bytes' SHA-256 and the alt text, and no post is made yet")
def _event_pictures(context):
    (event,) = _thread_events(context)
    media = [item["media"] for item in event["thread"] if item["media"]]
    assert len(media) == 3 and all(len(item["sha256"]) == 64 and item["alt"] and item["contentType"] == "image/png" for item in media)
    assert context.x.thread_posts == []


@then("Caducus made {count:d} posts, each a reply to the one before it")
def _replies(context, count):
    made = context.x.thread_posts
    assert len(made) == count and made[0]["replyTo"] is None
    assert all(made[i]["replyTo"] == made[i - 1]["id"] for i in range(1, count)), made


@then("the X Delivery's attempt records the {count:d} posts confirmed")
@given("the X Delivery's attempt records the {count:d} posts confirmed")
def _records_posts(context, count):
    assert len(thread.posted_before(x_row_fresh(context))) == count, x_row_fresh(context)["attempts"]


@then("the second event was handed the {count:d} confirmed posts to continue after")
def _second_event(context, count):
    first, second = _thread_events(context)
    assert first["after"] == [] and len(second["after"]) == count and second["after"] == [item["id"] for item in context.x.thread_posts][:count]


@then("Caducus made {count:d} posts in all, none of them twice")
def _none_twice(context, count):
    made = context.x.thread_posts
    assert len(made) == count, [item["text"] for item in made]
    assert [item["text"] for item in made] == thread.split_posts(context.deliveries.text(x_row_fresh(context))), "the posts are the thread's, once each, in order"


@then('a review request about the Delivery says "{words}"')
def _delivery_flag(context, words):
    from papyrus_content.announcements.attempts import flag_id
    from papyrus_content.review_requests import get_review

    request = get_review(context.backend, flag_id(x_row_fresh(context)["id"], thread.RECONCILE_CODE))
    assert words in request["reason"] + " " + str(request.get("ask") or ""), request


@then("the deliver side does not send it again")
def _not_again(context):
    before = list(context.x.submissions)
    runner(context).send_due(context.now)
    assert context.x.submissions == before


@then("announcements are paused for the budget")
def _paused_for_budget(context):
    settings = context.functions.read()
    assert settings["pause"]["paused"] is True and settings["pause"]["reason"] == "budget", settings["pause"]
