from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.content_item_lifecycle import RETIRED_STAGE  # noqa: E402
from papyrus_content.cross_story_boilerplate import latest_stories  # noqa: E402
from papyrus_content.publishing import unpublish_item  # noqa: E402
from papyrus_content.story_retire import RetireRefused, apply_retire, plan_retire  # noqa: E402
from procedures.newsroom.tests.incremental_site import Draft, Site, add_item  # noqa: E402


def item_id_for(slug: str) -> str:
    return f"item-{slug}"


def retire(context, slug: str) -> None:
    plan = plan_retire(context.site.client, item_id_for(slug))
    apply_retire(context.site.client, plan, actor="tester")
    context.site.published.discard(item_id_for(slug))
    context.site.project_item(item_id_for(slug))


def snapshot(context) -> dict:
    return copy.deepcopy(context.site.client.tables)


@given('a site with the published stories "{first}" and "{second}" in articles and "{third}" in notes')
def stories_site(context, first: str, second: str, third: str) -> None:
    context.work = tempfile.TemporaryDirectory()
    context.add_cleanup(context.work.cleanup)
    context.site = Site("feed", Path(context.work.name))
    for slug, section in ((first, "articles"), (second, "articles"), (third, "notes")):
        add_item(context.site, item_id_for(slug), slug, section=section)
        context.site.project_item(item_id_for(slug))
    context.site.drafts[item_id_for("draft-only")] = Draft(
        slug="draft-only", section="articles", title="Draft", date="2026-03-01", description="Not yet", body="Not yet.\n"
    )
    context.site.save(item_id_for("draft-only"))
    context.refusal = None


@given('the story "{slug}" was served at an alias "{alias}" and then renamed to "{new_slug}"')
def aliased_and_renamed(context, slug: str, alias: str, new_slug: str) -> None:
    site, item_id = context.site, item_id_for(slug)
    site.drafts[item_id].aliases = [alias]
    site.publish(item_id)
    site.project_item(item_id)
    unpublish_item(site.client, item_id, actor="tester")
    site.published.discard(item_id)
    site.project_item(item_id)
    site.drafts[item_id].slug = new_slug
    site.publish(item_id)
    site.project_item(item_id)


@given('the story "{slug}" is retired')
@when('the story "{slug}" is retired')
def story_retired(context, slug: str) -> None:
    retire(context, slug)


@then('the old address "{path}" answers not found')
def old_address_not_found(context, path: str) -> None:
    """The store answers a request path with the object at the path's key: the page itself, its directory index or its .html file."""
    root = Path(context.work.name) / "incremental"
    assert (root / "index.html").is_file(), "the site store is empty, so the check proves nothing"
    bare = path.strip("/")
    found = [key for key in (bare, f"{bare}.html", f"{bare}/index.html", f"{bare}/index.md") if (root / key).is_file()]
    assert not found, f"{path} would be answered by {found}"


@then('the retirement of "{slug}" is recorded with the version that was live')
def retirement_recorded(context, slug: str) -> None:
    head = context.site.client.get_record("Item", item_id_for(slug))
    info = json.loads(head["metadata"]) if isinstance(head["metadata"], str) else head["metadata"]
    recorded = info["retiredInto"]
    assert recorded["liveItemId"] == item_id_for(slug) and recorded["by"] == "tester" and recorded["at"], recorded
    assert "redirectTo" not in recorded and "target" not in recorded, recorded


@then('the story "{slug}" is in the retired stage and still has its versions')
def retired_with_versions(context, slug: str) -> None:
    client = context.site.client
    rows = client.list_by_index("itemsByLineageAndVersion", item_id_for(slug))
    assert rows, "the story's versions are gone"
    assert client.get_record("Item", item_id_for(slug))["stage"] == RETIRED_STAGE


@then('the story "{slug}" is in the published stage')
def published_stage(context, slug: str) -> None:
    assert context.site.client.get_record("Item", item_id_for(slug))["stage"] == "published"


@then('the stored pages "{first}" and "{second}" and "{third}" do not mention "{text}"')
def pages_lack(context, first: str, second: str, third: str, text: str) -> None:
    for key in (first, second, third):
        path = Path(context.work.name) / "incremental" / key
        assert path.is_file(), f"{key} was never written"
        assert text not in path.read_text(encoding="utf-8"), key


@when('retiring "{slug}" is attempted')
def retire_attempted(context, slug: str) -> None:
    context.before = snapshot(context)
    try:
        plan_retire(context.site.client, item_id_for(slug))
        context.refusal = None
    except RetireRefused as error:
        context.refusal = str(error)


@then('the retirement is refused saying "{reason}"')
def refused_saying(context, reason: str) -> None:
    assert context.refusal is not None and reason in context.refusal, context.refusal


@then("no record changed")
def nothing_changed(context) -> None:
    assert snapshot(context) == context.before


@then('the cross-story boilerplate check does not compare "{slug}"')
def boilerplate_skips(context, slug: str) -> None:
    rows = [row for row in context.site.client.list_by_index("itemsByLineageAndVersion", item_id_for(slug))]
    rows += context.site.client.list_by_index("itemsByLineageAndVersion", item_id_for("merged"))
    lineages = [story.lineage_id for story in latest_stories(rows)]
    assert item_id_for(slug) not in lineages and item_id_for("merged") in lineages, lineages


@when('the command "{command}" is run')
def command_run(context, command: str) -> None:
    """`papyrus stories retire` is a grammar command that runs on the site. A person quotes the story's current version and revision, read with `stories show`: the step reads them
    the same way and adds them, so the feature shows the command as it is typed after that read. The answer's redirects print in the tab-separated lines the Then steps read."""
    from papyrus_content.command_grammar import CommandLineError, Run, parse_command, tokenize
    from papyrus_content.command_runner import _revision
    from papyrus_content.story_operations import Caller, Services, run_story_operation
    from papyrus_content.story_reporting import current_story_version

    client = context.site.client
    words = command.split()
    head = current_story_version(client, words[2])
    client.tables["Item"][head["id"]].setdefault("updatedAt", "2026-12-07T09:00:00Z")   # the stand-in site stamps no update time; a real row always has one
    head = current_story_version(client, words[2])
    context.before = snapshot(context)
    parsed = parse_command(tokenize(" ".join([*words, "--version-id", head["id"], "--revision", shlex.quote(_revision(head))])))
    if not isinstance(parsed, Run):
        raise CommandLineError("the command was not run")
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        answer = run_story_operation("retire", dict(parsed.arguments), client, Caller("tester", "tester-sub", "cli-session"),
                                     Services(projector=lambda _client: context.site.projector, clock=lambda: "2026-12-07T10:00:00Z"))
    assert answer.get("ok"), answer
    would = "" if answer.get("applied", True) else "would "
    lines = [f"stories\tretire\t{would}{row['label']}\t{row['text']}" for row in answer.get("changes") or []]
    assert "redirects" not in answer and not [row for row in answer.get("changes") or [] if "redirect" in row["label"]], answer
    context.printed = lines
    context.answer = answer


@then('the command printed a line containing "{text}"')
def printed_line(context, text: str) -> None:
    assert any(text in line for line in context.printed), context.printed


@then("the command answered that it applied the retirement and names no redirect")
def answered_without_redirect(context) -> None:
    answer = context.answer
    assert answer.get("applied", True) is True, answer
    assert "redirects" not in answer and "redirectTo" not in answer, answer


@then("the command printed no redirect line")
def printed_no_redirect_line(context) -> None:
    assert context.printed, "the command printed nothing, so the check proves nothing"
    labels = [line.split("\t")[2] for line in context.printed]
    assert not [label for label in labels if "redirect" in label], context.printed


@when('the command "{command}" is attempted')
def command_attempted(context, command: str) -> None:
    from papyrus_content.command_grammar import CommandLineError, parse_command, tokenize

    context.before = snapshot(context)
    context.command_error = None
    try:
        parse_command(tokenize(command))
    except CommandLineError as error:
        context.command_error = error


@then('the command is refused as having an unknown flag "{flag}"')
def command_unknown_flag(context, flag: str) -> None:
    error = context.command_error
    assert error is not None, "the command was accepted"
    assert flag in str(error) and "Unknown flag" in str(error), str(error)


@when('the retirement of "{slug}" is undone')
def retirement_undone(context, slug: str) -> None:
    plan = plan_retire(context.site.client, item_id_for(slug), undo=True)
    apply_retire(context.site.client, plan, actor="tester")
    context.site.published.add(item_id_for(slug))
    context.site.project_item(item_id_for(slug))


@then('the page "{key}" is served again')
def page_exists(context, key: str) -> None:
    assert (Path(context.work.name) / "incremental" / key).is_file(), key


@then('retiring "{slug}" again plans no change')
def plans_no_change(context, slug: str) -> None:
    assert plan_retire(context.site.client, item_id_for(slug)).unchanged
