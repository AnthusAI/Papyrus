"""An editor's rebuild of the knowledge snapshot: the real rebuild over a site store in a temporary directory, the stored tags from the
concept-tag steps, and a recorder in place of the page projection. The newsroom's answer comes from the real content-actions handler."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.knowledge_snapshot.builder import INDEX_FILE, entity_file  # noqa: E402
from papyrus_content.knowledge_snapshot.loaders import entity_node, links_and_relations, relations_of_nodes  # noqa: E402
from papyrus_content.knowledge_snapshot.model import KnowledgeData  # noqa: E402
from papyrus_content.knowledge_snapshot.site_rebuild import KnowledgeRebuildRefused, rebuild_site_knowledge  # noqa: E402
from papyrus_content.projection.model import ItemSummary, ProjectionReport  # noqa: E402
from papyrus_content.projection.writers import LocalDirectoryWriter  # noqa: E402

REBUILD_DAY_ISO = "2026-11-30"


class PublishedConceptPages:
    def __init__(self, summaries: list[ItemSummary]) -> None:
        self.items = summaries

    def site_index(self):
        return self


class SiteStoreContext:
    """What the rebuild needs of a projection context: the site store, the published pages, the lease and no projector policy."""

    def __init__(self, directory: Path, summaries: list[ItemSummary]) -> None:
        self.writer = LocalDirectoryWriter(directory)
        self.source = PublishedConceptPages(summaries)
        self.projector = None
        self.invalidate = None

    @contextlib.contextmanager
    def leased(self):
        yield


def concept_page_summary(entity_key: str) -> ItemSummary:
    return ItemSummary(
        item_id=f"item-wiki-{entity_key}-v1", type="wiki_page", section="wiki", slug=entity_key, output_path=f"wiki/{entity_key}/index.html",
        version_number=1, title=entity_key, page_title=entity_key, front_matter={"entityKey": entity_key, "kind": "editor_concept"}, aliases=(), published_at=None,
    )


def site_store(context) -> SiteStoreContext:
    if not hasattr(context, "rebuild_site_store"):
        context.rebuild_directory = tempfile.TemporaryDirectory()
        context.rebuild_site_store = SiteStoreContext(Path(context.rebuild_directory.name), [])
    return context.rebuild_site_store


def stored_knowledge_data(context):
    def load(_client, _projector) -> KnowledgeData:
        node_rows = list(context.concept_tag_nodes.values())
        links, relations = links_and_relations(relations_of_nodes(context.concept_tag_store, node_rows))
        return KnowledgeData(items=tuple(context.concept_tag_items), nodes=tuple(entity_node(row) for row in node_rows), links=tuple(links), relations=tuple(relations))

    return load


def run_rebuild(context) -> dict:
    from datetime import date

    rendered_pages: list[str] = []

    def project_page(_context, item_id: str) -> ProjectionReport:
        rendered_pages.append(item_id)
        return ProjectionReport(written=[f"wiki/{item_id}/index.html"])

    context.rendered_concept_pages = rendered_pages
    return rebuild_site_knowledge(site_store(context), context.concept_tag_store, as_of=date.fromisoformat(REBUILD_DAY_ISO), project_page=project_page, load_data=stored_knowledge_data(context))


@given('the site has published concept pages for "{first}" and "{second}"')
def step_published_concept_pages(context, first, second):
    site_store(context).source.items.extend([concept_page_summary(first), concept_page_summary(second)])


@when("the newsroom rebuilds the site's knowledge snapshot")
@given("the newsroom rebuilt the site's knowledge snapshot")
def step_rebuild(context):
    context.rebuild_result = run_rebuild(context)


@when("the newsroom tries to rebuild the site's knowledge snapshot")
def step_try_rebuild(context):
    context.rebuild_files_before = sorted(stored.key for stored in site_store(context).writer.list(""))
    try:
        context.rebuild_result = run_rebuild(context)
        context.rebuild_refusal = None
    except KnowledgeRebuildRefused as refused:
        context.rebuild_refusal = str(refused)


@given("the site's stored snapshot has {count:d} topic beats")
def step_stored_beats(context, count):
    beats = [{"key": f"beat-{index}", "name": f"Beat {index}"} for index in range(count)]
    site_store(context).writer.put(INDEX_FILE, json.dumps({"beats": beats}).encode("utf-8"))


@then('the site store has an entity file "{key}" whose related coverage lists "{title}"')
def step_entity_file_lists(context, key, title):
    stored = site_store(context).writer.get(entity_file(key))
    assert stored is not None, sorted(stored.key for stored in site_store(context).writer.list(""))
    titles = [item.get("title") for item in json.loads(stored)["relatedItems"]]
    assert title in titles, titles


@then('the concept pages re-rendered are "{first}" and "{second}"')
def step_two_pages_rendered(context, first, second):
    assert sorted(context.rendered_concept_pages) == sorted([f"item-wiki-{first}-v1", f"item-wiki-{second}-v1"]), context.rendered_concept_pages


@then('the concept pages re-rendered are "{only}"')
def step_one_page_rendered(context, only):
    assert context.rendered_concept_pages == [f"item-wiki-{only}-v1"], context.rendered_concept_pages


@then("no concept page was re-rendered")
def step_no_page_rendered(context):
    assert context.rendered_concept_pages == [], context.rendered_concept_pages
    assert context.rebuild_result["snapshot"]["written"] == 0, context.rebuild_result


@then("the rebuild reports success")
def step_rebuild_ok(context):
    result = context.rebuild_result
    assert result["ok"] is True and result["asOf"] == REBUILD_DAY_ISO and result["rendered"]["pages"] == 2, result


@then("the rebuild is refused because the weekly knowledge run builds the beats")
def step_refused(context):
    assert context.rebuild_refusal and "weekly knowledge run" in context.rebuild_refusal and "2 topic beats" in context.rebuild_refusal, context.rebuild_refusal


@then("no snapshot file was written")
def step_nothing_written(context):
    after = sorted(stored.key for stored in site_store(context).writer.list(""))
    assert after == context.rebuild_files_before, after


class RecordedJobs:
    def __init__(self) -> None:
        self.requests: list[str] = []

    def request(self, key, version, *, announce=None, queue=True):
        self.requests.append(key)
        return {"jobId": "job-1", "state": "queued"}, False


def content_actions_handler():
    specification = importlib.util.spec_from_file_location("content_actions_handler_knowledge_rebuild", REPO_ROOT / "amplify/functions/content-actions/handler.py")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


@when("a signed-in editor asks the newsroom for a knowledge snapshot rebuild")
def step_editor_asks(context):
    handler = content_actions_handler()
    scheduled: list[dict] = []
    context.recorded_jobs = RecordedJobs()
    with mock.patch.object(handler, "projection_configured", return_value=True), \
            mock.patch.object(handler, "publish_jobs_from_environment", return_value=context.recorded_jobs), \
            mock.patch.object(handler, "schedule_projection_task", side_effect=lambda task, _error: scheduled.append(task) or True):
        context.newsroom_answer = handler.refresh_site_pages_action({"operation": "knowledge_snapshot", "async": True}, "behave-editor")
    context.scheduled_tasks = scheduled


@then('the newsroom answers that the rebuild is scheduled with the job key "{key}"')
def step_answer_scheduled(context, key):
    answer = context.newsroom_answer
    assert answer["ok"] is True and answer["scheduled"] is True and answer["jobKey"] == key and answer["job"]["jobId"] == "job-1", answer
    assert context.recorded_jobs.requests == [key], context.recorded_jobs.requests


@then('a "{task_name}" task was scheduled in the content-actions function')
def step_task_scheduled(context, task_name):
    assert [task["task"] for task in context.scheduled_tasks] == [task_name], context.scheduled_tasks
    assert context.scheduled_tasks[0]["jobKey"] == "knowledge#snapshot" and context.scheduled_tasks[0]["who"] == "behave-editor", context.scheduled_tasks
