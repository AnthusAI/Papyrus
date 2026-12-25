"""The Concept page body and the layout-only migration (features_backend/knowledge/wiki-concept-page-body.feature): thin steps over the helpers of test_knowledge_wiki.py."""

from __future__ import annotations

import io
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.knowledge_snapshot import commands as snapshot_commands  # noqa: E402
from papyrus_content.knowledge_wiki import commands as wiki_commands  # noqa: E402
from papyrus_content.knowledge_wiki.sync import front_matter_of  # noqa: E402
from papyrus_content.publishing import published_item_id_for  # noqa: E402
from procedures.newsroom.tests import test_knowledge_wiki as t  # noqa: E402

BLOCK = t.CONCEPT_BLOCK


def _scene(context) -> dict:
    return context.wiki_scene


def _run(function, *flags) -> str:
    out = io.StringIO()
    with redirect_stdout(out):
        function(list(flags))
    return out.getvalue()


def _page(context, title: str) -> dict:
    scene = _scene(context)
    return next(row for row in t.pages(scene["client"]).values() if front_matter_of(row).get("title") == title)


@given('a publication with a maker "{maker}" and a concept "{concept}" in its graph')
def graph(context, maker: str, concept: str) -> None:
    directory = tempfile.TemporaryDirectory()
    context.add_cleanup(directory.cleanup)
    client = t.WikiClient()
    t.publish_article(client, "alpha", entities=[("maker", maker)])
    t.publish_article(client, "delta", entities=[("editor_concept", concept)])
    for module in (snapshot_commands, wiki_commands):
        patcher = mock.patch.object(module, "create_authoring_client", lambda *args, **kwargs: (client, {}))
        patcher.start()
        context.add_cleanup(patcher.stop)
    snapshot_commands.knowledge_publish_run(["--apply"])
    context.wiki_scene = {"client": client, "vocabulary": t.vocabulary(Path(directory.name), t.CONCEPT_VOCABULARY), "out": ""}


def _sync(context, *flags) -> str:
    scene = _scene(context)
    scene["out"] = _run(wiki_commands.knowledge_wiki_sync, "--vocabulary", scene["vocabulary"], *flags)
    return scene["out"]


@when("the wiki sync is applied")
def applied(context) -> None:
    _sync(context, "--apply")


@when("the wiki sync runs as a dry run")
def dry_run(context) -> None:
    scene = _scene(context)
    scene["writes"] = len(scene["client"].write_calls())
    _sync(context)


@given('the wiki is live with the Concept page reviewed by "{name}" and an older layout')
def live_older(context, name: str) -> None:
    client = _scene(context)["client"]
    _sync(context, "--apply")
    _run(wiki_commands.knowledge_wiki_publish, "--all-drafts", "--actor", "human", "--actor-name", name, "--apply", "--no-trigger", "--on", t.DAY)
    t.old_body(client)
    _run(wiki_commands.knowledge_wiki_publish, "--all-drafts", "--actor", "human", "--actor-name", name, "--apply", "--no-trigger", "--on", t.DAY)


@given('the description of "{concept}" is changed')
def changed(context, concept: str) -> None:
    client = _scene(context)["client"]
    node_key = next(row["nodeKey"] for row in client.tables["SemanticNode"].values() if row["nodeKey"].endswith("human-oversight"))
    t.describe(client, node_key, "People stay in charge of what machines decide.")


@when("the pending revisions are published asking to keep stamps")
def publish_keeping(context) -> None:
    _run(wiki_commands.knowledge_wiki_publish, "--all-drafts", "--actor", "ai", "--keep-stamps", "--apply", "--no-trigger", "--on", t.DAY)


@then("the page of \"{concept}\" has its index first, then its neighbourhood and then its trend, and no Related coverage list")
def index_first(context, concept: str) -> None:
    body = _page(context, concept)["bodyMarkus"]
    assert body.index(BLOCK) < body.index('part="neighbourhood"') < body.index('part="trend"')
    assert "Related coverage" not in body and 'part="related"' not in body


@then('the page of "{maker}" keeps its trend, neighbourhood and Related coverage list')
def maker_keeps(context, maker: str) -> None:
    body = _page(context, maker)["bodyMarkus"]
    assert body.index('part="trend"') < body.index('part="neighbourhood"') < body.index("## Related coverage") and BLOCK not in body


@then('the page of "{title}" has the title "{expected}" in its front matter and no heading in its body')
def title_once(context, title: str, expected: str) -> None:
    page = _page(context, title)
    assert front_matter_of(page)["title"] == expected
    assert not any(line.startswith("#") and not line.startswith("##") for line in page["bodyMarkus"].splitlines()), page["bodyMarkus"]


@then('it says "{line}" and writes nothing')
def says(context, line: str) -> None:
    scene = _scene(context)
    assert line in scene["out"], scene["out"]
    assert len(scene["client"].write_calls()) == scene["writes"]


def _live(context) -> tuple[dict, dict]:
    client = _scene(context)["client"]
    page = _page(context, "Human oversight")
    return client.get_record("PublishedItem", published_item_id_for(page["lineageId"])), front_matter_of(page)


@then('the live Concept page has the new layout and is still reviewed by "{name}"')
def still_reviewed(context, name: str) -> None:
    live, front = _live(context)
    assert BLOCK in live["bodyMarkus"] and front["review"]["name"] == name and front["review"]["actor"] == "human"


@then("a second wiki sync plans no layout-only page")
def second(context) -> None:
    assert "layout-only: 0" in _sync(context)


@then('the live Concept page is stamped as an AI edit and not as reviewed by "{name}"')
def stamped_ai(context, name: str) -> None:
    live, front = _live(context)
    assert front["review"] == {"actor": "ai", "name": None, "on": t.DAY} and "people stay in charge" in live["bodyMarkus"].lower()


@given('a row this tenant cannot read holds the id of the page of "{concept}"')
def unreadable_holder(context, concept: str) -> None:
    client = _scene(context)["client"]
    real = client.upsert
    slug = concept.lower().replace(" ", "-")

    def upsert(model, payload, *args, **kwargs):
        if model == "Item" and payload.get("slug") == slug:
            raise RuntimeError("GraphQL request failed: The conditional request failed (Service: DynamoDb, Status Code: 400)")
        return real(model, payload, *args, **kwargs)

    client.upsert = upsert


@when("the wiki sync is applied and ends with a failure")
def applied_failing(context) -> None:
    scene = _scene(context)
    err = io.StringIO()
    try:
        with redirect_stderr(err):
            _sync(context, "--apply")
    except SystemExit as stopped:
        scene["exit"] = stopped.code
    scene["err"] = err.getvalue()
    assert scene.get("exit") == 1, scene


@then('the failure names the page "{page}" and its id and says the id is held by a row this tenant cannot read')
def names_failure(context, page: str) -> None:
    err = _scene(context)["err"]
    assert page in err and "item-wiki-human-oversight" in err and "already held by a row this tenant cannot read" in err, err


@then('the page of "{title}" was written')
def was_written(context, title: str) -> None:
    assert _page(context, title)


@then('no page of "{title}" was written')
def not_written(context, title: str) -> None:
    rows = t.pages(_scene(context)["client"]).values()
    assert not any(front_matter_of(row).get("title") == title for row in rows)
