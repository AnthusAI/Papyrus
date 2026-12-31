"""An X thread as structured posts (features_backend/announcements/announcement-thread-posts.feature, PPY-6e1170).

The world is the thread world of ``x_article_thread_steps``: the announce agent drafts an Article's thread and the Delivery is written with the real code. What is done to it here goes through the
one operation table (``execute``, the door the console, the command line and the MCP tools all run): show-thread, save-thread, preview-delivery and schedule, as a person or as an agent. The
settings (prices, post spacing) are the site's own, read as the handlers read them. No network, no AWS, and never a real post.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import yaml
from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import edit_handlers, thread  # noqa: E402
from papyrus_content.announcements.decisions import Announcements  # noqa: E402
from papyrus_content.announcements.deliveries import Plan  # noqa: E402
from papyrus_content.announcements.delivery_text import entry_of  # noqa: E402
from papyrus_content.announcements.eligibility import load_story  # noqa: E402
from papyrus_content.announcements.link_reads import StoryRef  # noqa: E402
from papyrus_content.images.handlers import Caller, execute  # noqa: E402

from announcements_steps import PRICES, save, x_row_fresh  # noqa: E402,F401  (the same world as the announcement specs)

PERSON = Caller(kind="person", subject="ellie", is_admin=False)
AGENT = Caller(kind="agent", subject="announce")


def handlers(context):
    edit_handlers._publication = lambda client: "publication"   # the publication's key is read from the site's own record, which these specs do not build
    from x_article_thread_steps import site_addresses

    return edit_handlers.signed_in_handlers(client_factory=lambda: context.backend, files=context.files, clock=lambda: context.now, settings=lambda client: context.functions.read(),
                                            rules=lambda client, section, language, channel: {"document": {"guidelineFiles": []}, "layers": []},
                                            stories=lambda client, lineage: load_story(client, lineage, addresses=site_addresses(context)))


def door(context, operation, arguments, caller=PERSON):
    context.envelope = execute(operation, {"delivery": x_row_fresh(context)["id"], **arguments}, caller, handlers(context))
    return context.envelope


def shown(context, version=None):
    answer = door(context, "announcements_thread_show", {"version": version} if version else {})
    assert answer["ok"], answer
    return answer["result"]


def document(context):
    """The thread as a person edits it: the YAML ``show-thread`` printed, read back."""
    return yaml.safe_load(shown(context)["yaml"])


def save_document(context, edited, caller=PERSON):
    row = x_row_fresh(context)
    return door(context, "announcements_thread_save", {"replaces": int(row["version"]), **edited}, caller)


def thread_posts(context, version=None):
    from papyrus_content.announcements.delivery_versions import Versions

    return Versions(context.deliveries).thread_posts(x_row_fresh(context), version)


# --- show-thread --------------------------------------------------------------------------------------------------------------------------------


@when("a person asks to show the thread of the X Delivery")
def _show(context):
    context.shown = shown(context)


@then("the shown thread is a YAML document of {count:d} posts and the Article's {pictures:d} illustrations to pick from")
def _show_yaml(context, count, pictures):
    parsed = yaml.safe_load(context.shown["yaml"])
    assert parsed["delivery"] == x_row_fresh(context)["id"] and parsed["version"] == 1 and len(parsed["posts"]) == count, parsed
    assert [post["kind"] for post in parsed["posts"]][-1] == "link" and set(parsed["posts"][0]) == {"text", "kind", "picture"}, parsed["posts"][0]
    assert len(parsed["illustrations"]) == pictures and all(item["usedByPost"] is not None for item in parsed["illustrations"]), parsed["illustrations"]


@then("the last post of the document carries the Article's link and the document says so")
def _show_link(context):
    parsed = yaml.safe_load(context.shown["yaml"])
    assert parsed["link"] and parsed["link"] in parsed["posts"][-1]["text"] and "\n" in parsed["posts"][-1]["text"] and context.shown["link"] == parsed["link"]


@then("the fourth post of the document has the picture \"{source}\" with its dark version \"{dark}\" and the alt text \"{alt}\"")
def _show_picture(context, source, dark, alt):
    picture = yaml.safe_load(context.shown["yaml"])["posts"][3]["picture"]
    assert (picture["source"], picture["sourceDark"], picture["alt"]) == (source, dark, alt), picture


# --- recording ----------------------------------------------------------------------------------------------------------------------------------


@then("version {number:d} of the X Delivery records these posts")
def _records(context, number):
    entry = entry_of(x_row_fresh(context), number)
    recorded = entry["posts"]
    assert len(recorded) == len(context.table.rows), recorded
    for row, post in zip(context.table, recorded):
        assert post["kind"] == row["kind"] and ((post["picture"] or {}).get("source") or "") == row["picture"], (post, dict(row.items()))
        assert set(post) == {"kind", "picture"}, "the catalog holds the kind and the picture, never the words"


@then("the words of version {number:d} are the posts' words joined by a line holding only ---")
def _words_joined(context, number):
    row = x_row_fresh(context)
    words = context.deliveries.text_of(row, entry_of(row, number))
    posts = thread_posts(context, number)
    assert words == "\n\n---\n\n".join(post.text for post in posts) and len(thread.split_posts(words)) == len(posts), words


# --- editing ------------------------------------------------------------------------------------------------------------------------------------


def _edit(context, change):
    edited = document(context)
    change(edited["posts"])
    context.saved = save_document(context, edited)
    assert context.saved["ok"], context.saved


@when("a person saves the thread without its text-only summary post")
def _remove_summary(context):
    _edit(context, lambda posts: posts.pop(2))


@when("a person saves the thread with an added text-only point before the link")
def _add_point(context):
    _edit(context, lambda posts: posts.insert(len(posts) - 1, {"text": "One more point the Article makes.", "kind": "summary", "picture": None}))


@when("a person saves the thread with its two illustration posts in the other order")
def _reorder(context):
    def swap(posts):
        posts[3], posts[4] = posts[4], posts[3]
    _edit(context, swap)


@when("a person swaps the picture of the lead with the picture of the first illustration post")
def _move_picture(context):
    def move(posts):
        posts[0]["picture"], posts[3]["picture"] = posts[3]["picture"], posts[0]["picture"]
    _edit(context, move)


@when("a person replaces the picture of the first illustration post with the Article's third illustration")
def _replace_picture(context):
    def replace(posts):
        used = {post["picture"]["source"] for post in posts if post["picture"]}
        posts[3]["picture"] = {"source": "assets/a/three.png", "alt": "Three layers, seen from above"}
        assert "assets/a/three.png" in used   # it is used by a later post, so that post lets it go
        for post in posts[4:]:
            if post["picture"] and post["picture"]["source"] == "assets/a/three.png":
                post["picture"] = None
    _edit(context, replace)


@when("a person removes the picture of the last illustration post")
def _remove_picture(context):
    def remove(posts):
        [post for post in posts if post["picture"]][-1]["picture"] = None
    _edit(context, remove)


@then("the X Delivery is at version {number:d} and its posts are")
def _posts_are(context, number):
    assert int(x_row_fresh(context)["version"]) == number, x_row_fresh(context)["version"]
    posts = thread_posts(context)
    assert len(posts) == len(context.table.rows), [(post.kind, post.text) for post in posts]
    for row, post in zip(context.table, posts):
        assert post.kind == row["kind"] and (post.picture["source"] if post.picture else "") == row["picture"], (post.kind, post.picture, dict(row.items()))


@then("version {number:d} of the X Delivery still has its {count:d} posts")
def _older_version(context, number, count):
    assert len(thread_posts(context, number)) == count


@then("the dark version of the picture on the lead is \"{dark}\"")
def _lead_dark(context, dark):
    assert thread_posts(context)[0].picture["sourceDark"] == dark


# --- refusals -----------------------------------------------------------------------------------------------------------------------------------


def _link_in_second(posts):
    posts[1]["text"] += " Read more at https://elsewhere.example/page"


def _link_missing(posts):
    posts[-1]["text"] = "The full essay is not linked."


def _foreign_picture(posts):
    posts[3]["picture"] = {"source": "assets/a/not-in-the-article.png", "alt": "Something that is not in the Article"}


def _no_alt(posts):
    posts[3]["picture"]["alt"] = ""


def _twice(posts):
    posts[4]["picture"] = copy.deepcopy(posts[3]["picture"])


def _too_long(posts):
    posts[2]["text"] = "secret " * 60


def _lead_without_picture(posts):
    posts[0]["picture"] = None


def _one_post(posts):
    del posts[:-1]


CHANGES = {"an added text-only point before the link": lambda posts: posts.insert(len(posts) - 1, {"text": "One more point.", "kind": "summary", "picture": None}),
           "a link in the second post": _link_in_second, "no link in the last post": _link_missing, "a picture that is not one of the Article's illustrations": _foreign_picture,
           "a picture with no alt text": _no_alt, "the same picture on two posts": _twice, "a post longer than X allows": _too_long, "only one post": _one_post, "a lead that has no picture": _lead_without_picture}


@when("a person tries to save the thread with {change}")
def _save_broken(context, change):
    edited = document(context)
    context.version_before = int(x_row_fresh(context)["version"])
    CHANGES[change](edited["posts"])
    context.saved = save_document(context, edited)


@then('the thread save is refused saying "{words:Q}"')
def _refused(context, words):
    assert not context.saved["ok"] and context.saved["error"]["code"] == "constraint_conflict", context.saved
    assert words in context.saved["error"]["message"] and context.saved["error"]["message"].endswith("Nothing was saved."), context.saved["error"]["message"]


@given("the thread was saved before the rule with its lead stripped of its picture")
def _saved_before_the_rule(context):
    from papyrus_content.announcements.delivery_text import HUMAN
    from papyrus_content.announcements.delivery_versions import Versions

    row = x_row_fresh(context)
    posts = thread_posts(context)
    posts[0] = thread.Post(posts[0].kind, posts[0].text, None)
    Versions(context.deliveries).save(row["id"], replaces=int(row["version"]), text=thread.words_of(posts), by="ellie", owner=HUMAN, posts=thread.structure_of(posts), now=context.now)
    assert thread_posts(context)[0].picture is None


@then("nothing was saved: the X Delivery is still at its version {number:d} with {count:d} versions in its log")
def _nothing_saved(context, number, count):
    from papyrus_content.announcements.delivery_text import versions_of

    row = x_row_fresh(context)
    assert int(row["version"]) == number and len(versions_of(row)) == count, (row["version"], len(versions_of(row)))


# --- the round trip -----------------------------------------------------------------------------------------------------------------------------


@when("a person edits the shown document: the lead is reworded and the alt text of the second picture is made plainer")
def _round_trip(context):
    edited = document(context)
    edited["posts"][0]["text"] = "Can a system keep a secret from itself?"
    edited["posts"][3]["picture"]["alt"] = "One box with a secret inside it"
    context.edited = edited
    context.saved = save_document(context, edited)
    assert context.saved["ok"], context.saved


@then("the save is a new version and showing the thread again prints the edited document")
def _round_trip_shown(context):
    assert context.saved["result"]["status"] == "saved" and context.saved["result"]["version"] == 2
    again = document(context)
    assert again["version"] == 2 and again["posts"] == context.edited["posts"], again


@then("the event handed to the X channel holds the edited lead and the edited alt text")
def _round_trip_sent(context):
    (event,) = [event for event in context.x.events.values() if "thread" in event]
    assert event["thread"][0]["text"] == "Can a system keep a secret from itself?"
    assert [item["media"]["alt"] for item in event["thread"] if item["media"]][1] == "One box with a secret inside it"


@given("the X Delivery is locked at its version {number:d}")
def _lock(context, number):
    row = x_row_fresh(context)
    context.deliveries._change(row, {"lockedAt": context.now, "lockedVersion": number}, by="deliver", note="locked", now=context.now)


@then('the thread save is refused as "{code:Q}"')
def _refused_as(context, code):
    assert not context.saved["ok"] and context.saved["error"]["code"] == code, context.saved


@when("an AI agent saves the thread with a reworded lead")
def _agent_saves(context):
    edited = document(context)
    edited["posts"][0]["text"] = "A reworded lead."
    context.saved = save_document(context, edited, AGENT)


@then("the agent's save changes nothing and the person's lead stays")
def _agent_owner(context):
    assert context.saved["ok"] and context.saved["result"]["status"] == "unchanged", context.saved
    assert x_row_fresh(context)["version"] == 1 and thread_posts(context)[0].text == "A system can keep a secret from itself."


@when("an AI agent saves the thread over a version a person has since replaced")
def _agent_stale(context):
    edited = document(context)
    row = x_row_fresh(context)
    edited["posts"][0]["text"] = "The person's lead."
    assert save_document(context, edited)["ok"]
    edited["posts"][0]["text"] = "The agent's late lead."
    context.saved = door(context, "announcements_thread_save", {"replaces": int(row["version"]), **edited}, AGENT)


@then("the agent's save is refused as stale and the person's version stays")
def _agent_stale_refused(context):
    assert not context.saved["ok"] and context.saved["error"]["code"] == "stale_version", context.saved
    assert thread_posts(context)[0].text == "The person's lead."


# --- preview ------------------------------------------------------------------------------------------------------------------------------------


@when("a person previews the X Delivery")
def _preview(context):
    answer = door(context, "announcements_preview", {})
    assert answer["ok"], answer
    context.preview = answer["result"]


@then("the preview numbers the posts {labels}")
def _numbered(context, labels):
    assert [post["label"] for post in context.preview["thread"]["posts"]] == [label.strip() for label in labels.split(",")]


@then("each post shows its weight against 280, its picture with the alt text, and its checks")
def _each_post(context):
    posts = context.preview["thread"]["posts"]
    assert all(post["limit"] == 280 and 0 < post["weight"] <= 280 and post["checks"] for post in posts)
    with_pictures = [post for post in posts if post["picture"]]
    assert len(with_pictures) == 3 and all(post["picture"]["alt"] and post["picture"]["source"] for post in with_pictures)
    assert all(check["passed"] for post in posts for check in post["checks"])


@then("the whole thread's checks count, link, duplicates and alt text all pass")
def _whole(context):
    checks = {check["name"]: check["passed"] for check in context.preview["thread"]["checks"]}
    assert checks == {"count": True, "link": True, "duplicates": True, "alt": True} and context.preview["passed"] is True, checks


@then("the preview estimates the whole thread at {total} dollars")
def _estimate(context, total):
    estimate = context.preview["thread"]["estimate"]
    assert estimate["total"] == total and total in context.preview["thread"]["estimateWords"], estimate


@given("the site has no media-upload price")
def _no_media_price(context):
    document_ = context.functions.read()
    context.functions.settings.store.put({**document_, "prices": {**document_["prices"], "mediaUpload": None}})


@then("the preview says the thread cannot be priced because the mediaUpload price is missing")
def _no_price(context):
    estimate = context.preview["thread"]["estimate"]
    assert estimate["total"] is None and estimate["missing"] == ["mediaUpload"] and "mediaUpload price" in context.preview["thread"]["estimateWords"], estimate


@when("a person previews the words of a thread whose second post is over X's limit and whose third post has a link")
def _preview_words(context):
    words = thread.split_posts(context.deliveries.text(x_row_fresh(context)))
    words[1] = "secret " * 60
    words[2] += " https://elsewhere.example/page"
    answer = door(context, "announcements_preview", {"text": thread.join_posts(words)})
    assert answer["ok"], answer
    context.preview = answer["result"]


@then("the preview does not pass and names the long post and the early link")
def _preview_problems(context):
    shown_ = context.preview["thread"]
    assert context.preview["passed"] is False
    assert any("Post 2 is too long for X by" in problem for check in shown_["posts"][1]["checks"] for problem in check["problems"])
    assert any(check["name"] == "link" and not check["passed"] and "Post 3 has a link" in check["problems"][0] for check in shown_["checks"])


@then("the text of the command line preview numbers each post and ends with the estimated cost")
def _preview_text(context):
    from papyrus_content.grammar.announcements import TEXT_RENDERERS

    lines = TEXT_RENDERERS["announcements deliveries preview"](context.preview, {})
    assert any(line.startswith("[1/6]") for line in lines) and any(line.startswith("[6/6]") for line in lines) and lines[-2].startswith("Estimated cost of the thread"), lines
    plain = TEXT_RENDERERS["announcements threads show"](context.shown if hasattr(context, "shown") else shown(context), {})
    assert plain[0].startswith("delivery:"), plain[:2]


# --- schedule -----------------------------------------------------------------------------------------------------------------------------------


@given("the account asks for {minutes:d} minutes between posts")
def _spacing(context, minutes):
    save(context, spacing={"x#mom": minutes})


@given("another post of the account is due at {when}")
def _another(context, when):
    story_ref = StoryRef(context.lineage, f"{context.lineage}-v1", 1)
    plan = Plan(channel="x", account_id="mom", approval="none", approval_policy="the site's policy", text="Another post. https://machines.example/other", lock_at=when)
    made = Announcements(context.backend, context.deliveries).announce(dedupe_key="another-post", kind="story", stories=[story_ref], plans=[plan], created_by="announce", trigger="test",
                                                                       release_at=when, now=context.now)
    context.other_delivery = made.deliveries[0]["id"]


@when("a person schedules the X Delivery for \"{at:Q}\"")
def _schedule(context, at):
    context.scheduled = door(context, "announcements_schedule", {"at": at})


@when('a person schedules the X Delivery for "{at:Q}" in the zone "{zone:Q}"')
def _schedule_zone(context, at, zone):
    context.scheduled = door(context, "announcements_schedule", {"at": at, "zone": zone})


@when("an AI agent schedules the X Delivery for \"{at:Q}\" on behalf of a person")
def _agent_schedule_for_person(context, at):
    context.scheduled = door(context, "announcements_schedule", {"at": at, "agent": "Claude"}, Caller(kind="agent", subject="ellie"))


@when("an AI agent with no signed-in person schedules the X Delivery for \"{at:Q}\"")
def _agent_schedule_alone(context, at):
    context.scheduled = door(context, "announcements_schedule", {"at": at}, Caller(kind="agent", subject=""))


@when("an AI agent updates the announcement settings")
def _agent_settings(context):
    context.settings_change = execute("announcements_settings_set", {"mode": "on"}, Caller(kind="agent", subject="ellie"), handlers(context))


@then("the settings change is refused as an agent's")
def _settings_refused(context):
    assert not context.settings_change["ok"] and context.settings_change["error"]["code"] == "blocked" and "needs a person" in context.settings_change["error"]["message"], context.settings_change


@then("the schedule was made by the person via their agent")
def _scheduled_via_agent(context):
    assert "ellie via cli (Claude)" in str(x_row_fresh(context)["history"]), x_row_fresh(context)["history"]


@then("the X Delivery's release time is {when}")
def _release(context, when):
    assert context.scheduled["ok"], context.scheduled
    assert x_row_fresh(context)["releaseAt"] == when and context.scheduled["result"]["releaseAt"] == when, (x_row_fresh(context)["releaseAt"], context.scheduled)


@then("the X Delivery's lock time is {when}")
def _lock_time(context, when):
    assert x_row_fresh(context)["lockAt"] == when, x_row_fresh(context)["lockAt"]


@then('the schedule is refused as "{code:Q}" saying "{words:Q}"')
def _schedule_refused(context, code, words):
    assert not context.scheduled["ok"] and context.scheduled["error"]["code"] == code and words in context.scheduled["error"]["message"], context.scheduled


@then("the X Delivery's release time did not change")
def _release_unchanged(context):
    assert x_row_fresh(context)["releaseAt"] == context.release_before, (x_row_fresh(context)["releaseAt"], context.release_before)


@given("the X Delivery's release time is noted")
def _note_release(context):
    context.release_before = x_row_fresh(context)["releaseAt"]


@then("the answer reports one post within the spacing, in words naming that Delivery and its distance")
def _conflict(context):
    assert context.scheduled["ok"], context.scheduled
    conflicts = context.scheduled["result"]["spacing"]["conflicts"]
    assert len(conflicts) == 1 and context.other_delivery in conflicts[0] and "30 minutes from this one" in conflicts[0] and "asks for 60 minutes between posts" in conflicts[0], conflicts
    assert "Post spacing:" in context.scheduled["result"]["words"]


@then("the answer reports no spacing conflict")
def _no_conflict(context):
    assert context.scheduled["ok"] and context.scheduled["result"]["spacing"]["conflicts"] == [], context.scheduled


@given("the X Delivery has gone")
def _gone(context):
    from papyrus_content.announcements.records import SENT

    context.deliveries.finish(x_row_fresh(context), SENT, by="worker", note="sent", now=context.now)


@given("the X Delivery's lock comes {minutes:d} minutes before its release")
def _lead(context, minutes):
    from datetime import datetime, timedelta

    row = x_row_fresh(context)
    release = datetime.fromisoformat(row["releaseAt"].replace("Z", "+00:00"))
    context.deliveries._change(row, {"lockAt": (release - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")}, by="deliver", note="lock lead", now=context.now)


@when("a person previews a thread with a new empty post and the posts reordered")
def _preview_posts_as_given(context):
    context.version_before = int(x_row_fresh(context)["version"])
    posts = shown(context)["posts"]
    given = [posts[0], {"text": "", "kind": "summary", "picture": None}, *reversed(posts[1:-1]), posts[-1]]
    context.given_posts = given
    answer = door(context, "announcements_preview", {"posts": given})
    assert answer["ok"], answer
    context.preview = answer["result"]


@then("the preview numbers the new thread's posts one to the end and names the post with no words")
def _preview_posts_numbered(context):
    posts = context.preview["thread"]["posts"]
    assert [post["label"] for post in posts] == [f"{number}/{len(context.given_posts)}" for number in range(1, len(context.given_posts) + 1)]
    assert context.preview["saved"] is False and context.preview["passed"] is False
    assert any("Post 2 has no words" in problem for check in posts[1]["checks"] for problem in check["problems"])


@then("the preview keeps each picture on the post it was moved with")
def _preview_posts_pictures(context):
    posts = context.preview["thread"]["posts"]
    for shown_post, given_post in zip(posts, context.given_posts):
        assert (shown_post["picture"] or {}).get("alt") == (given_post["picture"] or {}).get("alt")


@then("the Delivery is still at the version it was")
def _preview_saved_nothing(context):
    assert int(x_row_fresh(context)["version"]) == context.version_before


@when("a person lists the versions of the X Delivery")
def _list_versions(context):
    answer = door(context, "announcements_versions", {})
    assert answer["ok"], answer
    context.listing = answer["result"]


@then("the listing says the Delivery is a thread, with its release time and its state")
def _listing_thread(context):
    row = x_row_fresh(context)
    assert context.listing["thread"] is True and context.listing["channel"] == "x"
    assert context.listing["releaseAt"] == row["releaseAt"] and context.listing["state"] == row["state"]
