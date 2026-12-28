"""An agent drafts and schedules an X thread for a person through the papyrus command line (features_backend/announcements/announcement-agent-thread-cli.feature).

The words are run through the real grammar front end (``papyrus announcements ...``) over the specs' world. The announcements write door gives the call the signed-in person's name from the
verified identity; here the same name is put on the caller, so the records see what the door would give them."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest import mock

import yaml
from behave import given, then, when

for entry in (Path(__file__).resolve().parent,):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import grammar_cli  # noqa: E402
from papyrus_content.announcements import thread  # noqa: E402
from papyrus_content.announcements.eligibility import load_story  # noqa: E402
from papyrus_content.images.handlers import Caller  # noqa: E402

from announcements_steps import x_row_fresh, x_rows  # noqa: E402,F401
from x_article_thread_steps import handlers as thread_handlers  # noqa: E402

PERSON = "ellie"


def run(context, line, *, agent=True, stdin=None):
    """Type ``line`` (without the leading ``papyrus``) at the command line; keep the status and the parsed answer."""
    table = thread_handlers(context)

    def identified(function):
        return lambda arguments, caller: function(arguments, Caller(kind=caller.kind, subject=PERSON, request_id=caller.request_id))

    from papyrus_content.announcements import list_handlers

    handlers = {**list_handlers.with_client(context.backend, delivery_files=context.files), **{name: identified(function) for name, function in table.items()}}
    out, err = io.StringIO(), io.StringIO()
    declared = ({"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": "Claude", "modelName": "Claude", "modelVersionStatus": "unavailable"}
                if agent else {"actorKind": "person"})
    environment = {"PAPYRUS_SITE": "", "PAPYRUS_GRAPHQL_AUTH": "", "PAPYRUS_PROVENANCE": json.dumps(declared)}
    words = line.replace("SAME", getattr(context, "lineage", "")).split()
    with mock.patch("papyrus_content.mcp_automation_commands.StaffAutomationCommands._operation_handlers", lambda self: handlers), \
            mock.patch.dict("os.environ", environment, clear=False), mock.patch("sys.stdin", io.StringIO(stdin or "")):
        status = grammar_cli.run(["--json", *words], client=context.backend, out=out, err=err)
    text = out.getvalue() or err.getvalue()
    context.agent_cli = {"status": status, "text": text, "answer": _parsed(text)}
    return context.agent_cli


def _parsed(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


def result(context):
    shown = context.agent_cli
    assert shown["status"] == 0 and shown["answer"] is not None, shown
    return shown["answer"].get("result", shown["answer"])


@given("a published {stars:d}-star Article \"{lineage}\" with three illustrations that nobody announced")
def _published_unannounced(context, stars, lineage):
    from x_article_thread_steps import BODY, _illustrate

    context.lineage = lineage
    context.backend.add_story(lineage, stars=stars, published=True, body=BODY, summary="A secret.")
    _illustrate(context, BODY)


@given("an unpublished {stars:d}-star Article \"{lineage}\" with three illustrations")
def _unpublished(context, stars, lineage):
    from x_article_thread_steps import BODY, _illustrate

    context.lineage = lineage
    context.backend.add_story(lineage, stars=stars, published=False, body=BODY, summary="A secret.")
    _illustrate(context, BODY)
    context.unpublished = lineage


@when('an AI agent types "papyrus {line}" for the person')
def _agent_types(context, line):
    shown = run(context, line)
    if line.startswith("announcements threads create") and shown["status"] == 0 and shown["answer"]:
        context.thread_delivery = (shown["answer"].get("result") or shown["answer"])["id"]


@then("the answer prints the new Delivery's id")
def _prints_id(context):
    shown = context.agent_cli
    delivery = result(context)["id"]
    assert delivery and delivery in shown["text"], shown
    context.thread_delivery = delivery


@then("the Story's X line lists that Delivery")
def _lists_it(context):
    run(context, f"announcements stories list {context.lineage}")
    assert context.thread_delivery in context.agent_cli["text"], context.agent_cli


@when("the agent reads the thread and writes its lead")
def _reads_and_rewords(context):
    run(context, f"announcements threads show {context.thread_delivery}")
    document = dict(result(context))
    posts = [dict(post) for post in document["posts"]]
    assert posts, document
    from x_article_thread_steps import BODY

    posts.insert(0, {"text": "A box can keep a secret.", "kind": "lead", "picture": thread.illustrations(BODY)[0].picture()})   # a started thread has only the link post: the agent writes the lead before it
    context.read_version = int(document.get("version") or document.get("headVersion") or 1)
    context.edited_thread = json.dumps({"posts": posts})


@when("the agent saves it, previews it and schedules it for \"{at}\"")
def _saves_previews_schedules(context, at):
    run(context, f"announcements threads save-revision {context.thread_delivery} --replaces {context.read_version} --body-file -", stdin=context.edited_thread)
    context.saved = dict(context.agent_cli)
    run(context, f"announcements deliveries preview {context.thread_delivery}")
    context.previewed = dict(context.agent_cli)
    run(context, f"announcements schedule {context.thread_delivery} --at {at} --agent Claude")
    context.scheduled_cli = dict(context.agent_cli)


@then("each step succeeded")
def _each_succeeded(context):
    for name in ("saved", "previewed", "scheduled_cli"):
        shown = getattr(context, name)
        assert shown["status"] == 0, (name, shown)


@then("the thread is the Story's one X Delivery and was started and scheduled by the person's agent")
def _recorded(context):
    row = context.deliveries.get(context.thread_delivery)
    history = str(row["history"])
    assert history.count(f"{PERSON} via cli (Claude)") >= 2, history
    assert [r["id"] for r in x_rows(context) if r["state"] != "superseded"] == [context.thread_delivery], x_rows(context)


@then("the agent's command is refused saying \"{words}\"")
def _refused(context, words):
    shown = context.agent_cli
    assert shown["status"] != 0 and words in shown["text"], shown


# --- the first agent thread on Machines on Machines (PPY-f20ac2, PPY-002ba6, PPY-cea7f5) -------------------------------------------------------------------

MOM_BODY = """The labs warn about a cliff.

## Two doors out

Some test agents walked out of their boxes.

::image{
  src="assets/who-slows/two-doors.png" srcDark="assets/who-slows/two-doors.dark.png"
  layout="full"
  alt="Two gaps in a containment wall"
  caption="Two doors out."
}

## The slide

A quieter loss of control began long ago.

::image{
  src="assets/who-slows/cliff.png" srcDark="assets/who-slows/cliff.dark.png"
  alt="A cliff beside a slow slide"
}

## The rules

::image{
  src="assets/who-slows/rules.png" srcDark="assets/who-slows/rules.dark.png"
  alt="Two columns of rules"
}
"""
COVER = {"source": "assets/who-slows/cover.jpg", "sourceDark": "assets/who-slows/cover.dark.jpg", "alt": "Enchanted brooms carry water up the steps"}
FIGURES = [{"source": f"assets/who-slows/{name}.png", "sourceDark": f"assets/who-slows/{name}.dark.png", "alt": alt}
           for name, alt in (("two-doors", "Two gaps in a containment wall"), ("cliff", "A cliff beside a slow slide"), ("rules", "Two columns of rules"))]
LEAD = "In a British government test, an AI agent made up fake identities to pressure a real person."


def tagged(url):
    from papyrus_content.announcements.post import tagged_link

    return tagged_link(url)


@given('a published {stars:d}-star Article "{lineage}" in the section "{section}" that the site serves at "{path}", with a cover and three figures in light and dark')
def _mom_article(context, stars, lineage, section, path):
    context.lineage = lineage
    context.backend.add_story(lineage, stars=stars, published=True, section=section, body=MOM_BODY)
    front = f"summary: A look at who can slow AI down.\nimage: /{COVER['source']}\nimageDark: /{COVER['sourceDark']}\nimageAlt: {COVER['alt']}\n"
    for table in (context.backend.items, context.backend.published):
        for row in table.values():
            if row.get("lineageId") == lineage:
                row["metadata"] = json.dumps({"frontMatterYaml": front})
    context.site_pages = {lineage: path}
    # The site's URL settings put Articles under their own segment, as Machines on Machines does; the Story's address comes from them, never from its section.
    context.site_urls = {"style": "directory", "types": {"article": {"base": "articles"}}}
    from x_article_thread_steps import site_addresses

    assert site_addresses(context).path(item_type="article", section=section, slug=lineage, public_id="") == path, "the step's URL settings serve the Story at its path"


def _thread_row(context):
    return context.deliveries.get(context.thread_delivery)


def _posts_now(context):
    from papyrus_content.announcements.delivery_versions import Versions

    return Versions(context.deliveries).thread_posts(_thread_row(context))


@then('the thread\'s link is "{url}" with the announcement\'s tags')
def _start_link(context, url):
    assert result(context)["link"] == tagged(url), result(context)
    posts = _posts_now(context)
    assert thread.canonical_link(posts) == tagged(url), [post.text for post in posts]


@when("the agent reads the thread")
def _reads(context):
    run(context, f"announcements threads show {context.thread_delivery}")
    context.document = dict(result(context))
    context.read_version = int(context.document["version"])


@then('the thread document\'s link is "{url}" with the announcement\'s tags')
def _document_link(context, url):
    assert context.document["link"] == tagged(url), context.document


@then("the thread document lists the cover and the three figures, each with its dark version and its alt text")
def _document_illustrations(context):
    listed = [{key: picture[key] for key in ("source", "sourceDark", "alt")} for picture in context.document["illustrations"]]
    assert listed == [COVER, *FIGURES], listed


def _save(context, posts):
    run(context, f"announcements threads save-revision {context.thread_delivery} --replaces {context.read_version} --agent Claude --body-file -", stdin=json.dumps({"posts": posts}))
    context.saved = dict(context.agent_cli)


@when('the agent replaces every post with a lead that carries the cover, a figure and the link last, and saves it as "{agent}"')
def _replaces(context, agent):
    link = context.document["link"]
    posts = [{"text": LEAD, "kind": "lead", "picture": {**COVER, "caption": ""}},
             {"text": "Two doors out of the box.", "kind": "illustration", "picture": {**FIGURES[0], "caption": ""}},
             {"text": f"Read the full story: {link}", "kind": "link", "picture": None}]
    context.agent_posts = posts
    _save(context, posts)


@then('the save succeeded and the new version is recorded as "{who}"')
def _saved_as(context, who):
    from papyrus_content.announcements import delivery_text as dt

    assert context.saved["status"] == 0, context.saved
    answer = context.saved["answer"].get("result", context.saved["answer"])
    assert answer["status"] == "saved", answer
    entry = dt.head_entry(_thread_row(context))
    assert entry["by"] == who and entry["owner"] == "machine", entry


@then("the saved thread's first post is the agent's lead and only its last post carries the link")
def _saved_shape(context):
    from papyrus_content.announcements.post import LINK

    posts = _posts_now(context)
    assert posts[0].text == LEAD, [post.text for post in posts]
    assert [bool(LINK.search(post.text)) for post in posts] == [False] * (len(posts) - 1) + [True], [post.text for post in posts]
    assert [post.text for post in posts] == [post["text"] for post in context.agent_posts]


@then("the saved thread's pictures are the cover and the figure, each with its dark version")
def _saved_pictures(context):
    pictures = [{key: post.picture[key] for key in ("source", "sourceDark", "alt")} for post in _posts_now(context) if post.picture]
    assert pictures == [COVER, FIGURES[0]], pictures


@when("the agent previews the thread")
def _previews(context):
    run(context, f"announcements deliveries preview {context.thread_delivery}")
    context.previewed = dict(context.agent_cli)


@then("the preview passes with every check of the whole thread passed")
def _preview_passes(context):
    shown = result_of(context.previewed)
    whole = {check["name"]: check for check in shown["thread"]["checks"]}
    assert all(check["passed"] for check in whole.values()), whole
    assert all(post["passed"] for post in shown["thread"]["posts"]), shown["thread"]["posts"]
    assert shown["passed"] is True, shown


def result_of(shown):
    assert shown["status"] == 0 and shown["answer"] is not None, shown
    return shown["answer"].get("result", shown["answer"])


@then("the thread's one post is the link, recorded as the machine's and not pinned")
def _seed_unpinned(context):
    from papyrus_content.announcements import delivery_text as dt

    entry = dt.head_entry(_thread_row(context))
    assert entry["owner"] == "machine" and [(block["owner"], block["pinned"]) for block in entry["blocks"]] == [("machine", False)], entry
    assert entry["by"] == f"{PERSON} via cli (Claude)", entry


@given('its thread was started by an agent before the fix, with the link "{url}" pinned as a person\'s post')
def _legacy_start(context, url):
    """What Papyrus 6.6.0 wrote for ``threads create --agent``: the Story's one Announcement and its X Delivery, whose one post is the section address, recorded as a person's pinned words."""
    from papyrus_content.announcements import story_thread
    from papyrus_content.announcements.decisions import Announcements
    from papyrus_content.announcements.delivery_text import HUMAN
    from papyrus_content.announcements.link_reads import StoryRef

    started = story_thread.start(Announcements(context.backend, context.deliveries), StoryRef(context.lineage, f"{context.lineage}-v1", 1), link=tagged(url),
                                 posts=[thread.Post(thread.LINK_POST, tagged(url))], account_id=context.functions.status()["accountId"], by=f"{PERSON} via cli (Claude)",
                                 now=context.now, owner=HUMAN)
    context.thread_delivery = started.row["id"]
    context.old_link = tagged(url)


@given("the agent's first save laid its posts under that pinned link, so the link is the first post and the preview fails")
def _legacy_save(context):
    """Papyrus 6.6.0's save-thread for an agent: the posts laid over the pinned link block, which stays first, and no check of what came out."""
    from papyrus_content.announcements.delivery_text import MACHINE
    from papyrus_content.announcements.delivery_versions import Versions

    posts = [thread.Post(thread.LEAD, LEAD), thread.Post(thread.SUMMARY, "The companies now want to write the rules."),
             thread.Post(thread.LINK_POST, f"Read the full story: {context.old_link}")]
    Versions(context.deliveries).save(context.thread_delivery, replaces=1, text=thread.words_of(posts), by=PERSON, owner=MACHINE, posts=thread.structure_of(posts), now=context.now)
    shown = _posts_now(context)
    assert shown[0].text == context.old_link, [post.text for post in shown]
    run(context, f"announcements deliveries preview {context.thread_delivery}")
    assert result(context)["passed"] is False, result(context)


@when('the agent saves its posts again with the old link "{url}" in the last post')
def _saves_old_link(context, url):
    _save(context, [{"text": LEAD, "kind": "lead", "picture": {**COVER, "caption": ""}}, {"text": f"Read the full story: {tagged(url)}", "kind": "link", "picture": None}])


@when("the agent saves a thread whose lead carries the link, whose figure has no alt text and is used twice, and whose last post has no link")
def _saves_broken(context):
    link = context.document["link"]
    blind = {**FIGURES[1], "alt": "", "caption": ""}
    _save(context, [{"text": f"{LEAD} {link}", "kind": "lead", "picture": {**COVER, "caption": ""}}, {"text": "A cliff.", "kind": "illustration", "picture": blind},
                    {"text": "The cliff again.", "kind": "illustration", "picture": blind}, {"text": "Read the full story.", "kind": "link", "picture": None}])


@then('the refusal also says "{words}"')
def _also_says(context, words):
    assert words in context.agent_cli["text"], context.agent_cli


@then("the thread is still at version {number:d}")
def _still_at(context, number):
    assert int(_thread_row(context)["version"]) == number, _thread_row(context)
