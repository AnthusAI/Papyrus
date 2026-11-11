from __future__ import annotations

import copy
import shutil
import sys
import tempfile
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.editorial_checks import Services, with_cross_story_findings  # noqa: E402
from papyrus_content.publishing import PublishError, publish_item  # noqa: E402
from procedures.newsroom.tests.story_retirement_support import RetireWorld  # noqa: E402

SHARED_PASSAGE = " ".join(f"word{number}" for number in range(60)) + "\n"


def world(context) -> RetireWorld:
    return context.retire_world


def key_of(path: str) -> str:
    return path.strip("/") + "/index.html"


@given('a site with an article "{article}", a post "{post}" and an article "{target}", all published')
def _site(context, article, post, target):
    directory = Path(tempfile.mkdtemp(prefix="story-retirement-"))
    context.add_cleanup(shutil.rmtree, directory, True)
    context.retire_world = RetireWorld(directory)
    world(context).story(article, "article")
    world(context).story(post, "post")
    world(context).story(target, "article")


@given('an article "{slug}" that was never published')
def _unpublished(context, slug):
    world(context).story(slug, "article", publish=False)


@given('a page "{slug}" that is published')
def _page(context, slug):
    world(context).story(slug, "page")


@given('the post "{slug}" was an article under "{path}" before it became a post')
def _was_an_article(context, slug, path):
    item_id = world(context).id_of(slug)
    world(context).rename(item_id, slug, item_type="article")
    world(context).rename(item_id, slug, item_type="post")


@given('the post "{slug}" was renamed to "{new_slug}"')
@when('the article "{slug}" is renamed to "{new_slug}"')
def _renamed(context, slug, new_slug):
    world(context).rename(world(context).id_of(slug), new_slug)


@given('the {kind} "{slug}" is retired with a redirect to "{target}"')
@when('the {kind} "{slug}" is retired with a redirect to "{target}"')
def _retired(context, kind, slug, target):
    w = world(context)
    context.before = copy.deepcopy(w.client.tables.get("Item", {}))
    w.retire(w.id_of(slug), _id_or_name(w, target))


def _id_or_name(w: RetireWorld, slug: str) -> str:
    found = [row["id"] for row in w.client.tables["Item"].values() if row.get("slug") == slug]
    return found[0] if found else slug


@when('the {kind} "{slug}" is retired with a redirect to "{target}" as a dry run')
def _retired_dry(context, kind, slug, target):
    w = world(context)
    context.before = copy.deepcopy(w.client.tables.get("Item", {}))
    w.retire(w.id_of(slug), _id_or_name(w, target), "--dry-run")


@when('the retirement of "{slug}" is undone')
def _undone(context, slug):
    w = world(context)
    w.undo(w.id_of(slug))


@when('someone publishes the story "{slug}"')
def _publish_retired(context, slug):
    w = world(context)
    try:
        publish_item(w.client, w.id_of(slug), actor="test")
        context.publish_error = None
    except PublishError as error:
        context.publish_error = error


@then('the page "{path}" is gone')
def _gone(context, path):
    w = world(context)
    assert key_of(path) not in w.pages(), sorted(w.pages())
    assert not (w.site_root / key_of(path)).exists()


@then('the address "{source}" redirects to "{target}"')
def _redirects(context, source, target):
    mapping = world(context).redirects.mapping
    assert mapping.get(source) == target, (source, mapping.get(source), mapping)


@then('the address "{source}" does not redirect')
def _does_not_redirect(context, source):
    assert source not in world(context).redirects.mapping, world(context).redirects.mapping


@then('nothing redirects to "{target}"')
def _nothing_redirects_to(context, target):
    assert target not in world(context).redirects.mapping.values(), world(context).redirects.mapping


@then('no redirect points at another redirect')
def _no_chain(context):
    mapping = world(context).redirects.mapping
    assert not [source for source, target in mapping.items() if target in mapping], mapping


@then('the story "{slug}" is in the retired stage and every version of it is still saved')
def _retired_stage(context, slug):
    w = world(context)
    item_id = w.id_of(slug)
    row = w.head(item_id)
    assert row["stage"] == "retired" and row["headStageKey"] == "retired", row
    assert row["metadata"] and "retirement" in row["metadata"]
    assert not w.is_live(item_id)
    assert w.client.tables["Item"][item_id]["bodyMarkus"]


@then('"{slug}" is not listed in the home page, the archive, the sitemap or the feeds')
def _not_listed(context, slug):
    w = world(context)
    for key in ("index.html", "articles/index.html", "posts/index.html", "sitemap.xml", "feed.xml", "atom.xml", "llms.txt"):
        assert slug not in w.page_text(key), (key, slug)


@then('"{slug}" is still listed in the sitemap')
def _still_listed(context, slug):
    assert slug in world(context).page_text("sitemap.xml")


@then("the command printed each purged path and fewer than 26 of them")
def _purged_paths(context):
    lines = [line for line in world(context).output.splitlines() if line.strip().startswith("purged path:")]
    assert 1 <= len(lines) <= 25, world(context).output


@then("no path is a wildcard")
def _no_wildcard(context):
    assert "*" not in "".join(line for line in world(context).output.splitlines() if "purged path" in line)


@then('a projection of everything writes no redirect and a reconcile finds none missing')
def _everything(context):
    everything, reconciled = world(context).everything()
    assert everything.redirects_written == 0 and everything.redirects_deleted == 0, everything.to_dict()
    assert reconciled.redirects_repaired == 0, reconciled


@then('the retirement is refused saying "{words}"')
def _refused(context, words):
    error = world(context).error
    assert error is not None and words in str(error), (error, world(context).output)


@then('the story "{slug}" is still live')
def _still_live(context, slug):
    w = world(context)
    assert w.is_live(w.id_of(slug))
    assert "retired" not in str(w.head(w.id_of(slug)).get("stage"))


@then("the command printed what it would change")
def _printed_plan(context):
    output = world(context).output
    assert "would update Item" in output and "would delete PublishedItem" in output, output


@then("no redirect was written and the Story's record is unchanged")
def _nothing_written(context):
    w = world(context)
    assert not w.redirects.mapping, w.redirects.mapping
    assert w.client.tables["Item"] == context.before
    assert not w.tasks


@then("the publish is refused and says to undo the retirement")
def _publish_refused(context):
    error = context.publish_error
    assert error is not None and error.code == "retired" and "stories retire" in error.message and "--undo" in error.message, error


class Store:
    """The editorial check's store: the site's saved versions."""

    def __init__(self, client) -> None:
        self.client = client

    def list_story_versions(self):
        return [dict(row) for row in self.client.tables["Item"].values()]


@given('the article "{slug}" shares a long passage with "{other}"')
def _share(context, slug, other):
    w = world(context)
    for name in (slug, other):
        w.client.update_record("Item", {"id": w.id_of(name), "bodyMarkus": SHARED_PASSAGE})


def cross_story_messages(context, slug) -> list[str]:
    w = world(context)
    row = w.client.tables["Item"][w.id_of(slug)]
    findings = with_cross_story_findings(row, [], Services(store=Store(w.client)))
    return [finding["message"] for finding in findings]


@given('the cross-story check of "{slug}" names "{other}"')
def _names(context, slug, other):
    assert any(other in message for message in cross_story_messages(context, slug)), cross_story_messages(context, slug)


@then('the cross-story check of "{slug}" names no other story')
def _names_none(context, slug):
    assert cross_story_messages(context, slug) == [], cross_story_messages(context, slug)


@then('the story "{slug}" is live again at "{path}"')
def _live_again(context, slug, path):
    w = world(context)
    assert w.error is None, (w.error, w.output)
    assert w.is_live(w.id_of(slug))
    assert w.head(w.id_of(slug))["stage"] == "published"
    assert key_of(path) in w.pages(), sorted(w.pages())
    assert "retirement" not in (w.head(w.id_of(slug)).get("metadata") or "")


@then("the newsletter was not told about the republished story")
def _newsletter(context):
    w = world(context)
    assert w.tasks and all("published" not in task for task in w.tasks), w.tasks
