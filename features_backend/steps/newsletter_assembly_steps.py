"""Newsletter assembly (features_backend/announcements/newsletter-assembly.feature, PPY-cb3cc9): the issue is the words of an email Delivery, a slot is one block that links its Story, over the
in-memory records of the records specs. A burst of Stories is one wake: that is the assembler agent's (newsletter-assembler-agent.feature)."""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

from behave import given, step, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from announcement_records_steps import attempt, decide  # noqa: E402
from papyrus_content.announcements import assembly, delivery_lock, delivery_text  # noqa: E402
from papyrus_content.announcements.assembly import Assembly, Pick  # noqa: E402
from papyrus_content.announcements.deliveries import Plan  # noqa: E402
from papyrus_content.announcements.delivery_versions import Versions  # noqa: E402

ORIGIN = "https://machines.example"


def url_of(story):
    return f"{ORIGIN}/{story}"


def assembly_of(context):
    return Assembly(context.deliveries)


def issue(context):
    return context.deliveries.get(context.issue_id)


def head(context):
    return int(issue(context)["version"])


def text_of(context):
    return Versions(context.deliveries).text_of_version(issue(context), head(context))


def slots(context):
    return assembly_of(context).slots(context.issue_id)


def _issue(context, key, account, approval, words, *, sent=False):
    from papyrus_content.announcements.links import StoryRef

    plan = Plan(channel="email", account_id=account, approval=approval, approval_policy="publication default", text=words, audience=("weekly",), state="ready", lock_at="2026-11-18T09:00:00Z")
    lineage = key.replace(":", "-")
    context.stories[lineage] = StoryRef(lineage, f"{lineage}-v1", 1)
    decide(context, key, "roundup", lineage, [plan], release="2026-11-18T09:10:00Z")
    context.issue_id = [row for row in context.backend.rows("Delivery") if row["channel"] == "email" and row["announcementId"] == context.announcement["id"]][0]["id"]
    if sent:
        context.deliveries.finish(issue(context), "sent", by="worker", note="sent", now=context.now)


@given('the stories of the issue are "{names}"')
def stories_exist(context, names):
    from papyrus_content.announcements.links import StoryRef

    for name in [part.strip() for part in names.split(",")]:
        context.stories[name] = StoryRef(name, f"{name}-v1", 1)
    context.stories.setdefault("issue-weekly", StoryRef("issue-weekly", "issue-weekly-v1", 1))
    context.stories.setdefault("last-week", StoryRef("last-week", "last-week-v1", 1))


@given('last week\'s issue was sent from the account "{account}" with these words')
def last_issue(context, account):
    current = context.issue_id
    _issue(context, "roundup:weekly:2026-W45", account, "none", context.text, sent=True)
    context.last_issue_id, context.issue_id = context.issue_id, current


@given('the issue "{key}" has an email Delivery for "{account}" under "{approval}" review that begins with these words')
def the_issue(context, key, account, approval):
    _issue(context, key, account, approval, context.text)
    context.account = account
    context.ratings = {}
    context.picks = []


@given("these Stories qualify")
@when("these Stories qualify")
def qualify(context):
    context.picks = [Pick(story=row["story"], url=url_of(row["story"]), blurb=row["blurb"].replace("{url}", url_of(row["story"])).replace("{title}", row["title"]), stars=int(row["stars"]),
                          source=row.get("source", "")) for row in context.table]
    for pick in context.picks:
        context.ratings[pick.story] = pick.stars


@given('the Story "{story}" is now rated {stars:d} stars')
@when('the Story "{story}" is now rated {stars:d} stars')
def rerated(context, story, stars):
    context.ratings[story] = stars
    context.picks = [Pick(pick.story, pick.url, pick.blurb, stars if pick.story == story else pick.stars, pick.source, pick.links) for pick in context.picks]


@step("the assembler refills the issue")
def refill(context):
    last = assembly.last_issue_of(context.deliveries, context.account, besides=context.issue_id)
    context.filled = attempt(context, lambda: assembly_of(context).fill(context.issue_id, context.picks, by="assembler", stars=context.ratings, last_issue=last, now=context.now,
                                                                         fits=getattr(context, "fits", None)))


@step("the assembler refills the issue as a person-approved issue that a machine does not trim")
def refill_untrimmed(context):
    last = assembly.last_issue_of(context.deliveries, context.account, besides=context.issue_id)
    context.filled = attempt(context, lambda: assembly_of(context).fill(context.issue_id, context.picks, by="assembler", stars=context.ratings, last_issue=last, now=context.now,
                                                                         fits=getattr(context, "fits", None), trim=False))


@step("the assembler checks a refill of the issue without writing")
def refill_dry(context):
    context.version_before = head(context)
    context.filled = attempt(context, lambda: assembly_of(context).fill(context.issue_id, context.picks, by="assembler", stars=context.ratings, now=context.now,
                                                                         fits=getattr(context, "fits", None), dry_run=True))


@then('the refill trimmed "{names}"')
def refill_trimmed(context, names):
    assert context.filled.trimmed == [part.strip() for part in names.split(",") if part.strip()], context.filled


@then('the refill would keep "{names}"')
def refill_kept(context, names):
    assert context.filled.kept == [part.strip() for part in names.split(",") if part.strip()], context.filled


@then("the issue is still at the version it was")
def unchanged_version(context):
    assert head(context) == context.version_before and not context.filled.wrote


@then("the refill says the people's own slots are too big")
def too_big_for_people(context):
    assert context.filled.too_big_for_people, context.filled


@step("{count:d} numbered Stories qualify, the first rated highest and each with a long blurb")
def many_numbered_stories(context, count):
    from papyrus_content.announcements.links import StoryRef

    long_sentence = "A long account of what happened, who it affected and what comes next. "
    context.picks = []
    for number in range(count):
        name = f"story-{number:03d}"
        context.stories[name] = StoryRef(name, f"{name}-v1", 1)
        stars = 5 if number < count // 3 else 4
        blurb = f"[Story {number}]({url_of(name)}) " + long_sentence * 20
        context.picks.append(Pick(story=name, url=url_of(name), blurb=blurb, stars=stars, source=""))
        context.ratings[name] = stars


@step("the issue's email limit is {limit:d} bytes")
def email_limit(context, limit):
    from papyrus_content.list_cadence import issue_size

    context.fits = issue_size.fits_for({"name": "The weekly", "cadence": "weekly", "maxEmailBytes": limit})


@then("the refill kept at most {limit:d} bytes of email and left out the last Stories for being too big")
def kept_within_limit(context, limit):
    from papyrus_content.list_cadence import issue_size

    kept_blurbs = [pick.blurb for pick in context.picks if pick.story in context.filled.kept]
    assert kept_blurbs and len(kept_blurbs) < len(context.picks), context.filled
    assert issue_size.html_bytes(kept_blurbs, {"name": "The weekly", "cadence": "weekly"}) <= limit
    assert context.filled.trimmed and context.filled.trimmed[0] == context.picks[-1].story, context.filled.trimmed


@step('the page of the Story "{story}" has moved, so its address is no longer the one its slot links to')
def story_page_moved(context, story):
    context.picks = [Pick(pick.story, pick.url + "-moved" if pick.story == story else pick.url, pick.blurb.replace(pick.url, pick.url + "-moved") if pick.story == story else pick.blurb,
                          pick.stars, pick.source, pick.links) for pick in context.picks]


@step('the Story "{story}" links to the page of "{linked}"')
def story_links_to(context, story, linked):
    context.picks = [replace(pick, links=[url_of(linked)]) if pick.story == story else pick for pick in context.picks]


@step('the words for "{story}" become "{words}"')
def words_become(context, story, words):
    context.picks = [replace(pick, blurb=words) if pick.story == story else pick for pick in context.picks]


@then('the refill updated "{names}"')
def refill_updated(context, names):
    assert context.filled.refreshed == [part.strip() for part in names.split(",")], context.filled


@then('the issue does not hold the words "{words}"')
def words_absent(context, words):
    assert words not in text_of(context), text_of(context)


@then("only the newest version of the issue keeps its lists of Stories")
def only_newest_keeps_lists(context):
    from papyrus_content.announcements import delivery_text as dt

    *superseded, newest = dt.versions_of(context.deliveries.get(context.issue_id))
    assert superseded and newest["stories"], newest
    assert not [name for version in superseded for name in dt.ASSEMBLY_FACTS if name in version], superseded


@step("the issue's email has room for exactly the first {count:d} of these Stories")
def email_room(context, count):
    from papyrus_content.list_cadence import issue_size

    entry = {"name": "The weekly", "cadence": "weekly"}
    limit = issue_size.html_bytes([pick.blurb for pick in context.picks[:count]], entry)
    context.fits = issue_size.fits_for({**entry, "maxEmailBytes": limit})


@step('the person "{who}" drops "{story}" from the issue saying "{reason}"')
def drops(context, who, story, reason):
    context.saved = attempt(context, lambda: assembly_of(context).drop(context.issue_id, story, replaces=head(context), by=who, reason=reason, now=context.now))


@step('the person "{who}" drops "{story}" from the issue without a reason')
def drops_unexplained(context, who, story):
    context.saved = attempt(context, lambda: assembly_of(context).drop(context.issue_id, story, replaces=head(context), by=who, reason="  ", now=context.now))


@step('the person "{who}" rewrites the slot of "{story}" as "{blurb}"')
def rewrites(context, who, story, blurb):
    context.saved = attempt(context, lambda: assembly_of(context).rewrite(context.issue_id, story, blurb.replace("{url}", url_of(story)), replaces=head(context), by=who, url=url_of(story),
                                                                           source="The Story's own text.", now=context.now))


@step('the person "{who}" swaps "{out}" for the Story "{story}" with the blurb "{blurb}" saying "{reason}"')
def swaps(context, who, out, story, blurb, reason):
    pick = Pick(story, url_of(story), blurb.replace("{url}", url_of(story)), 4, "The Story's own text.")
    context.saved = attempt(context, lambda: assembly_of(context).swap(context.issue_id, out, pick, replaces=head(context), by=who, reason=reason, now=context.now))


@step('the person "{who}" puts the slots in the order "{order}"')
def reorders(context, who, order):
    context.saved = attempt(context, lambda: assembly_of(context).reorder(context.issue_id, [part.strip() for part in order.split(",")], replaces=head(context), by=who, now=context.now))


@step('the person "{who}" pins the slot of "{story}"')
def pins(context, who, story):
    context.saved = attempt(context, lambda: assembly_of(context).pin(context.issue_id, story, replaces=head(context), by=who, now=context.now))


@step('the person "{who}" saves the issue without the slot of "{story}"')
def saves_without(context, who, story):
    blocks = [block for block in delivery_text.split_blocks(text_of(context)) if url_of(story) not in block]
    context.saved = attempt(context, lambda: Versions(context.deliveries).save(context.issue_id, replaces=head(context), text=delivery_text.join_blocks(blocks), by=who, now=context.now))


@step('the person "{who}" approves the issue')
def approves(context, who):
    attempt(context, lambda: context.deliveries.approve(issue(context), version=head(context), by=who, now=context.now))


@step('the person "{who}" saves the issue with the intro "{words}"')
def saves_intro(context, who, words):
    blocks = delivery_text.split_blocks(text_of(context))
    blocks[0] = words
    context.saved = attempt(context, lambda: Versions(context.deliveries).save(context.issue_id, replaces=head(context), text=delivery_text.join_blocks(blocks), by=who, now=context.now))


@when('the lock time of the issue is reached at "{when}"')
def lock_reached(context, when):
    context.now = when
    context.lock = attempt(context, lambda: delivery_lock.lock_at_time(context.deliveries, context.issue_id, now=when))


# --- what the issue holds -------------------------------------------------------------------------------------------------------------------------------


@then('the issue holds the slots "{names}" in that order')
def holds_slots(context, names):
    assert [slot["story"] for slot in slots(context)] == [part.strip() for part in names.split(",")], slots(context)


@then("the issue holds no slots")
def holds_none(context):
    assert slots(context) == [], slots(context)


@then('the slot of "{story}" is the {owner}\'s and {pinned}')
def slot_owner(context, story, owner, pinned):
    slot = next(slot for slot in slots(context) if slot["story"] == story)
    assert (slot["owner"], slot["pinned"]) == (owner, pinned == "pinned"), slot


@then('the refill added "{names}"')
def refill_added(context, names):
    assert context.error is None, repr(context.error)
    assert context.filled.added == [part.strip() for part in names.split(",") if part.strip()], context.filled


@then("the refill added nothing and wrote no new version")
def refill_nothing(context):
    assert context.filled.added == [] and not context.filled.wrote, (context.filled, context.filled.saved)


@then('the refill left out "{story}" because it is {reason}')
def refill_left_out(context, story, reason):
    assert context.filled.left_out.get(story) == reason, context.filled.left_out


@then('the refill took "{story}" out because it is {reason}')
def refill_took_out(context, story, reason):
    assert story in context.filled.removed, context.filled
    assert any(record["story"] == story and record["reason"] == reason for record in assembly_of(context).removed(context.issue_id)), assembly_of(context).removed(context.issue_id)


@then('the issue remembers that "{story}" was removed by "{who}" because "{reason}" as {kind}')
def remembers(context, story, who, reason, kind):
    found = [record for record in assembly_of(context).removed(context.issue_id) if record["story"] == story]
    assert found and (found[-1]["by"], found[-1]["reason"], found[-1]["kind"]) == (who, reason, kind), found


@then("the save was refused saying \"{text}\"")
def save_refused(context, text):
    assert context.error is not None and text in str(context.error), repr(context.error)


@then("the issue is at version {number:d}")
def issue_version(context, number):
    assert head(context) == number, head(context)


@then('the words of the issue hold "{words}"')
def words_hold(context, words):
    assert words in text_of(context), text_of(context)


@then('the words of the issue do not hold "{words}"')
def words_do_not_hold(context, words):
    assert words not in text_of(context), text_of(context)


@then('the catalog row of the issue holds none of "{words}" and its words are in S3')
def row_has_none(context, words):
    row = issue(context)
    assert words not in repr(row), "the row holds the words"
    assert words in context.files.get(row["id"], delivery_text.version_file(head(context))), "the words are not in S3"


@then('the lock answered "{action}" with version {number:d}')
def lock_locked(context, action, number):
    assert context.error is None, repr(context.error)
    assert context.lock.action == action and issue(context)["lockedVersion"] == number, (context.lock.action, issue(context).get("lockedVersion"))


@then('the lock answered "{action}" and nothing was locked')
def lock_nothing(context, action):
    assert context.lock.action == action and not issue(context).get("lockedVersion"), (context.lock.action, issue(context))
