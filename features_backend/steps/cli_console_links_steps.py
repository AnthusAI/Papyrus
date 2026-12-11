"""Console links (features_backend/cli/cli-console-links.feature), through the real code. The site is an in-memory fake; no network, browser or keychain."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content import console_links, env, site_document, story_commands  # noqa: E402
from papyrus_content.console_links import ConsoleLink  # noqa: E402

class SiteClient(FakeAuthoringClient):
    def safe_list_records(self, model_name):
        return list(self.tables.get(model_name, {}).values())


CONSOLE = "https://newsroom.news.example.test/newsroom"
BUILDERS = {
    "reference": console_links.reference_url, "concept": console_links.concept_url,
    "assignment": console_links.assignment_url, "review": console_links.review_url,
}


def _world(context):
    if getattr(context, "links", None) is None:
        context.links = type("World", (), {})()
        world = context.links
        world.published = {}        # what the signed-in site's site file says
        world.environment = {}
        world.flag = None
        world.client = SiteClient({})
        world.reads = []
        world.out = world.err = ""
        world.failure = None
        world.built = []
        world.url = None
    return context.links


def _story_rows(lineage, slug):
    base = {"lineageId": lineage, "slug": slug, "headline": "A story", "title": "A story", "stage": "reporting", "type": "article"}
    return [{**base, "id": lineage, "versionNumber": 1, "versionState": "superseded", "status": "draft"},
            {**base, "id": f"{lineage}-v2", "versionNumber": 2, "versionState": "current", "status": "draft"}]


@given('the console is at "{address}"')
def console_is_at(context, address):
    world = _world(context)
    world.published = {"console_url": address}
    world.flag = None


@given("the person is signed in to a site that publishes no console address")
def no_console_published(context):
    _world(context).published = {}


@given("no console address is given")
def no_flag(context):
    world = _world(context)
    world.flag = None
    world.environment = {}


@given('the signed-in site publishes the console address "{address}"')
def site_publishes(context, address):
    _world(context).published = {"console_url": address}


@given('the environment names the console address "{address}"')
def environment_names(context, address):
    _world(context).environment = {console_links.CONSOLE_URL_VARIABLE: address}


@given('the site has the story "{lineage}" with the slug "{slug}" at versions 1 and 2, version 2 current')
def site_has_story(context, lineage, slug):
    _world(context).client = SiteClient({"Item": _story_rows(lineage, slug)})


@given('the site has the Reference "{record}" in lineage "{lineage}"')
def site_has_reference(context, record, lineage):
    world = _world(context)
    world.client.tables.setdefault("Reference", {})[record] = {"id": record, "lineageId": lineage, "versionNumber": 1, "versionState": "current"}


@given('the site has the concept "{name}" with the node key "{key}" and the lineage "{lineage}"')
def site_has_concept(context, name, key, lineage):
    world = _world(context)
    world.client.tables.setdefault("SemanticNode", {})[lineage + "-v1"] = {
        "id": lineage + "-v1", "lineageId": lineage, "nodeKey": key, "displayName": name, "label": name, "versionState": "current", "status": "accepted"}


@given('the site has the Assignment "{identifier}"')
def site_has_assignment(context, identifier):
    world = _world(context)
    world.client.tables.setdefault("Assignment", {})[identifier] = {"id": identifier}


def _run_links(world, flags):
    out, err = io.StringIO(), io.StringIO()
    world.failure = None
    reads = world.reads
    published = lambda name: (reads.append(name), world.published.get(name))[1]   # noqa: E731
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.dict(os.environ, world.environment, clear=False), \
            mock.patch.object(env, "site_published", published), \
            mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(world.client, {})):
        os.environ.pop(console_links.CONSOLE_URL_VARIABLE, None) if not world.environment else None
        try:
            console_links.links_command(flags)
        except BaseException as error:  # noqa: BLE001
            world.failure = error
    world.out, world.err = out.getvalue(), err.getvalue()


def _parsed(world) -> dict[str, str]:
    found = {}
    for line in world.out.splitlines():
        parts = line.split("\t")
        if parts[0] == "links" and len(parts) >= 3:
            found.setdefault(parts[1], parts[2])
    return found


@when('the person runs the links command "{command}"')
def person_runs(context, command):
    import shlex

    world = _world(context)
    words = shlex.split(command)
    assert words[:2] == ["papyrus", "links"] or words == ["papyrus", "links"], words
    flags = words[2:]
    if "--console-url" in flags:
        world.flag = flags[flags.index("--console-url") + 1]
    _run_links(world, flags)


def _build(world, row, version=None):
    world.built = console_links.story_links(CONSOLE, console_links.story_newsroom_path(row), version)
    world.reads.clear()
    return world.built


@when('the story addresses are built for the Story "{lineage}" and its version {version:d}')
def build_story(context, lineage, version):
    _build(_world(context), {"id": f"{lineage}-v{version}", "lineageId": lineage, "versionNumber": version}, version)


@when('the story addresses are built for the Story "{lineage}" with the slug "{slug}"')
def build_story_slug(context, lineage, slug):
    world = _world(context)
    world.by_slug = [_build(world, {"id": f"{lineage}-v1", "lineageId": lineage, "slug": slug})]


@when('the story addresses are built again for the Story "{lineage}" with the slug "{slug}"')
def build_story_slug_again(context, lineage, slug):
    world = _world(context)
    world.by_slug.append(_build(world, {"id": f"{lineage}-v2", "lineageId": lineage, "slug": slug}))


@then('both "story" links are "{url}"')
def both_links(context, url):
    found = [{link.kind: link.url for link in built}["story"] for built in _world(context).by_slug]
    assert found == [url, url], found


@when('the story addresses are built for the Story "{lineage}" pinned to the public id "{pinned}"')
def build_story_pinned(context, lineage, pinned):
    _build(_world(context), {"id": f"{lineage}-v1", "lineageId": lineage, "metadata": json.dumps({"publicId": pinned})})


@when('the story addresses are built for the Spanish translation "{lineage}" of the Story "{group}"')
def build_translation(context, lineage, group):
    _build(_world(context), {"id": f"{lineage}-v1", "lineageId": lineage, "languageGroupId": group, "language": "es-419"})


@then('the "story" link is said to open the current version')
def story_note(context):
    [note] = [link.note for link in _world(context).built if link.kind == "story"]
    assert "current version" in note, note


@then('no "{kind}" link is printed')
def no_kind(context, kind):
    world = _world(context)
    assert world.failure is None, world.failure
    assert kind not in _parsed(world), world.out


@when('the "{kind}" address is built for "{identifier}"')
def build_one(context, kind, identifier):
    world = _world(context)
    world.url = BUILDERS[kind](world.published["console_url"].rstrip("/"), identifier)


@then('the "{kind}" link is "{url}"')
def link_is(context, kind, url):
    world = _world(context)
    found = {link.kind: link.url for link in world.built} if world.built else _parsed(world)
    assert world.failure is None, world.failure
    assert found.get(kind) == url, (found, world.out)


@then('the link is "{url}"')
def one_link_is(context, url):
    assert _world(context).url == url, _world(context).url


@then("no site was read and no network call was made")
def nothing_read(context):
    world = _world(context)
    assert world.reads == [] and not world.client.calls, (world.reads, world.client.calls)


@then("the command fails saying the console address is unknown and how to give it")
def fails_unknown(context):
    message = str(_world(context).failure)
    assert "unknown" in message and "--console-url" in message and "PAPYRUS_CONSOLE_URL" in message, message


@then("no link is printed")
def no_link(context):
    world = _world(context)
    assert "links\t" not in world.out, world.out


@then('the link printed is "{url}"')
def link_printed(context, url):
    world = _world(context)
    assert world.failure is None, world.failure
    assert any(line.split("\t")[2] == url for line in world.out.splitlines() if line.startswith("links\t")), world.out


@then("the command fails saying it is not a console address")
def not_console(context):
    assert "Not a console address" in str(_world(context).failure), _world(context).failure


@then('the site file value "{value}" is left out')
def site_file_left_out(context, value):
    assert "console_url" not in site_document.parse(json.dumps({"console_url": value}).encode())


@then('the site file value "{value}" is kept as "{kept}"')
def site_file_kept(context, value, kept):
    assert site_document.parse(json.dumps({"console_url": value}).encode())["console_url"] == kept


@then("the command fails saying the story has no version 9")
def no_version(context):
    assert "has no version 9" in str(_world(context).failure), _world(context).failure


@then("the command fails saying no story was found")
def no_story(context):
    assert "No story found" in str(_world(context).failure), _world(context).failure


@then("the command fails saying at least one item must be named")
def names_nothing(context):
    assert "at least one of --story" in str(_world(context).failure), _world(context).failure


@then('the JSON names the console and one "{kind}" link with its address')
def json_output(context, kind):
    data = json.loads(_world(context).out)
    assert data["ok"] is True and data["console"] == CONSOLE, data
    [link] = data["links"]
    assert link["kind"] == kind and link["url"] == f"{CONSOLE}/needs-me/rr-1", link


# The commands that print an item (a fake site; the write paths are stubbed because only the rows they print are under test).
def _run_command(world, command):
    out = io.StringIO()
    world.failure = None
    client = FakeAuthoringClient({"Item": _story_rows("item-story", "my-story")})
    published = lambda name: world.published.get(name)   # noqa: E731
    from stories_bridge import SiteOverFake, current_version_id, run_stories

    site = SiteOverFake(client, lane="cli-session", actor="Ops via cli", person=None)
    patches = [mock.patch.object(env, "site_published", published), mock.patch("papyrus_content.story_triggers.deliver_from_environment", return_value={})]
    with contextlib.ExitStack() as stack, contextlib.redirect_stdout(out):
        for patch in patches:
            stack.enter_context(patch)
        ran = None
        try:
            if command == "stories create":
                stack.enter_context(mock.patch("papyrus_content.story_reporting.create_story", return_value={"id": "item-created-v1", "lineageId": "item-created", "type": "article"}))
                ran = run_stories(site, 'stories create --title "A new story"')
            elif command == "stories save-revision-from-files":
                ran = run_stories(site, f"stories save-revision-from-files item-story --version-id {current_version_id(site, 'item-story')} --reason r", operator=True, body="text")
            elif command == "stories show":
                ran = run_stories(site, "stories show item-story")
            elif command == "references show":
                from papyrus_content.grammar.references import TEXT_RENDERERS

                card = {"id": "reference-a-v1", "lineageId": "reference-a", "curationStatus": "accepted", "title": "T"}
                for line in TEXT_RENDERERS["references show"]({"reference": card}, {"lineageId": "reference-a"}):
                    print(line)
            else:
                raise AssertionError(command)
            if ran is not None:
                assert ran.status == 0, ran.text
                print(ran.out, end="")
        except BaseException as error:  # noqa: BLE001
            world.failure = error
    world.out = out.getvalue()


@when('the person runs the "{command}" command')
def runs_command(context, command):
    _run_command(_world(context), command)


@then('the output has the line "{line}"')
def has_line(context, line):
    world = _world(context)
    assert world.failure is None, world.failure
    assert line in world.out.splitlines(), world.out


@then('the output has a "console" row saying it is unavailable')
def row_unavailable(context):
    rows = [line.split("\t") for line in _world(context).out.splitlines() if "\tconsole\t" in line]
    assert rows and all(row[3] == "unavailable" and "unknown" in row[4] for row in rows), rows


@then("the links command output is complete and nothing failed")
def succeeded(context):
    assert _world(context).failure is None, _world(context).failure


def _console_rows_of(context):
    world = _world(context)
    assert world.failure is None, world.failure
    return [line.split("\t") for line in world.out.splitlines() if "\tconsole\t" in line]


@then('the first console row is the "story" link ending with "{ending}"')
def first_row(context, ending):
    rows = _console_rows_of(context)
    assert rows and rows[0][3] == "story" and rows[0][4].endswith(ending), rows


@then('a "console" row for the "{kind}" link ends with "{ending}"')
def kind_row(context, kind, ending):
    rows = _console_rows_of(context)
    assert any(row[3] == kind and row[4].endswith(ending) for row in rows), rows


@then('no console row has an "open=" drawer query, an "/articles/" path or the Story\'s item id')
def no_old_forms(context):
    rows = _console_rows_of(context)
    assert rows and not any("open=" in row[4] or "/articles/" in row[4] or "item-story" in row[4] for row in rows), rows


def _note(key):
    from papyrus_content.newsroom_process import STEP_BY_KEY

    note = STEP_BY_KEY[key].note
    assert "Share a review link" in note and "console" in note, note
    return note


@then('the "{key}" step note says to share a review link that opens the current version')
def step_note_current(context, key):
    assert "current version" in _note(key)


@then('the "{key}" step note says to share a review link')
def step_note(context, key):
    _note(key)


@then("the template version and the step keys are unchanged")
def template_unchanged(context):
    from papyrus_content.newsroom_process import STEPS, TEMPLATE_VERSION

    assert TEMPLATE_VERSION == 7
    assert [step.key for step in STEPS][:7] == ["choose", "direction", "research", "outline", "draft", "fact_check", "copy_edit"]


@then('the guide task "{task}" has a required section "{heading}" that names the current version and the unavailable case')
def guide_section(context, task, heading):
    from papyrus_content.grammar_help import guide_topic

    body = guide_topic(task)["text"]
    assert f"### {heading} (required)" in body, body[:200]
    for phrase in ("required step", "current version", "/stories/<id>", "unavailable", "Never guess"):
        assert phrase in body, phrase
