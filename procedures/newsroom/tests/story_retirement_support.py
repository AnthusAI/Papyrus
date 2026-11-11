"""A small site for `papyrus stories retire`: an article and a post that live under different type folders, a redirect store, and the real
projection engine behind the command, so a retirement is followed end to end (the Item rows, the pages, the sitemap, the redirects)."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
from unittest import mock

from papyrus_content.projection.engine import ProjectionContext, project, project_all, reconcile
from papyrus_content.projection.projector import MarkusSiteProjector
from papyrus_content.projection.source import PublishedContentSource
from papyrus_content.publishing import ItemFields, publish_item, save_item
from papyrus_content.story_commands import stories_retire

try:
    from fake_client import FakeAuthoringClient
    from incremental_site import FakeRedirectStore
    from projection_fixtures import ACTOR, NOW, RecordingWriter
except ImportError:  # run from the repository root (behave)
    from procedures.newsroom.tests.fake_client import FakeAuthoringClient
    from procedures.newsroom.tests.incremental_site import FakeRedirectStore
    from procedures.newsroom.tests.projection_fixtures import ACTOR, NOW, RecordingWriter

PROJECTION = {
    "site": {"name": "Example", "productionUrl": "https://example.org"},
    "urls": {"style": "directory", "types": {"article": {"base": "articles"}, "post": {"base": "posts"}}},
    "listings": {"types": ["article", "post"]},
}


class RetireWorld:
    """Stories are made by `story(slug, type)`; `retire(...)` runs the command with its projection going through the engine."""

    def __init__(self, directory: Path) -> None:
        static = directory / "static"
        static.mkdir()
        (static / "projection.json").write_text(json.dumps(PROJECTION), encoding="utf-8")
        self.site_root = directory / "site"
        self.client, self.redirects, self.writer = FakeAuthoringClient(), FakeRedirectStore(), RecordingWriter(self.site_root)
        self.context = ProjectionContext(
            source=PublishedContentSource(self.client), projector=MarkusSiteProjector.from_static_directory(static), writer=self.writer, redirect_store=self.redirects,
        )
        self.context.source.extra_types = self.context.projector.projectable_types
        self.output = ""
        self.error: Exception | None = None
        self.projections: list[str] = []
        self.tasks: list[dict] = []   # the projection tasks the command scheduled

    # ------------------------------------------------------------------ the site

    def story(self, slug: str, item_type: str = "article", *, body: str = "Body.\n", publish: bool = True, title: str | None = None) -> str:
        item_id = f"item-{slug}"
        fields = ItemFields(
            type=item_type, slug=slug, section=None, front_matter_yaml=f"title: {title or slug}\ndate: '2026-03-01'\n", body_markus=body, aliases=[], id=item_id,
        )
        save_item(self.client, fields, actor=ACTOR, now=NOW)
        if publish:
            publish_item(self.client, item_id, actor=ACTOR, now=NOW)
            project(self.context, item_id)
        return item_id

    def rename(self, item_id: str, slug: str, *, item_type: str | None = None) -> None:
        """Publish the story again at another address (and, with ``item_type``, another type folder), as `set-slug --force` or a type change does."""
        row = self.client.tables["Item"][item_id]
        fields = ItemFields(
            type=item_type or row["type"], slug=slug, section=None, front_matter_yaml=json.loads(row["metadata"])["frontMatterYaml"], body_markus=row["bodyMarkus"],
            aliases=list(row.get("aliases") or []), id=item_id,
        )
        save_item(self.client, fields, actor=ACTOR, now=NOW, allow_published_slug_change=True)
        publish_item(self.client, item_id, actor=ACTOR, now=NOW)
        project(self.context, item_id)

    def pages(self) -> set[str]:
        live: set[str] = set()
        for operation, key in self.writer.operations:   # in order: a page deleted by a retirement and written again by its undo is live
            live.add(key) if operation == "put" else live.discard(key)
        return live

    def page_text(self, key: str) -> str:
        return (self.site_root / key).read_text(encoding="utf-8") if (self.site_root / key).exists() else ""

    def id_of(self, slug: str) -> str:
        """The item id of the story that has this slug now (a story keeps its id when it is renamed)."""
        found = [row["id"] for row in self.client.tables["Item"].values() if row.get("slug") == slug]
        assert len(found) == 1, (slug, found)
        return found[0]

    def is_live(self, item_id: str) -> bool:
        return f"published-{item_id}" in self.client.tables.get("PublishedItem", {})

    def head(self, item_id: str) -> dict:
        return self.client.tables["Item"][item_id]

    # ------------------------------------------------------------------ the command

    def run(self, *flags: str) -> None:
        """`papyrus stories <flags>` with the engine as the projection function; the output and any refusal are kept."""

        def run_projection(task):
            report = project(self.context, task["itemId"], unpublished=bool(task["unpublished"]))
            self.projections.append(task["itemId"])
            self.tasks.append(task)
            return {
                "ok": report.ok, "paths": report.item_paths, "invalidation": {"status": "ok", "paths": sorted(report.written + report.deleted)},
            }

        buffer = io.StringIO()
        self.error = None
        with mock.patch("papyrus_content.story_commands.create_authoring_client", return_value=(self.client, {})), \
                mock.patch("papyrus_content.publish_commands.create_authoring_client", return_value=(self.client, {})), \
                mock.patch("papyrus_content.publish_commands.projection_enabled", return_value=True), \
                mock.patch("papyrus_content.publish_commands.trigger_projection", side_effect=run_projection), \
                mock.patch("papyrus_content.user_auth_mode.user_auth_requested", return_value=False), \
                mock.patch("papyrus_content.projection.runtime.render_preflight", lambda client, item_id: None), \
                contextlib.redirect_stdout(buffer):
            try:
                stories_retire(list(flags))
            except SystemExit as error:
                self.error = RuntimeError(f"exit {error.code}")
            except ValueError as error:
                self.error = error
        self.output = buffer.getvalue()

    def retire(self, story: str, redirect_to: str, *extra: str) -> None:
        self.run("--story", story, "--redirect-to", redirect_to, *extra)

    def undo(self, story: str, *extra: str) -> None:
        self.run("--story", story, "--undo", *extra)

    def everything(self):
        """A projection of everything and a reconcile; both must find nothing left to change after an incremental one."""
        return project_all(self.context), reconcile(self.context, dry_run=True)
