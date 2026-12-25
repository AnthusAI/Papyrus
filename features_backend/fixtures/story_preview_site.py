"""A site with one Story that has saved versions, for the draft preview (PPY-42cd42): the standard fixture site projected into a fake CMS, a Story of it with a published
version 1 and saved drafts 2 and 3, a Story that belongs to another site, and a ``graphql`` that answers the way the site does for ``stories preview show`` (the Story's
versions to the signed-in editor, and ``storyCommand`` through the same operation table and projector content-actions runs). Nothing here talks to a network."""
from __future__ import annotations

import json

from papyrus_content.content_item_lifecycle import head_stage_fields
from papyrus_content.projection.draft_preview import preview_link, render_saved_version
from papyrus_content.projection.source import PublishedContentSource, with_saved_version
from papyrus_content.public_id_claims import CLAIM_MODEL
from papyrus_content.story_operations import (
    STORY_COMMAND_MUTATION,
    Caller,
    Services,
    run_story_operation,
)
from papyrus_content.story_public_id import story_public_id
from procedures.newsroom.tests.standard_frontend_support import ProjectedSite

ORIGIN = "https://news.example"
LINEAGE = "item-essays-fords"
FOREIGN_LINEAGE = "foreign-story"
FIRST_DRAFT_TEXT = "Fords predate bridges.\n\nA second paragraph that only version two has.\n"
SECOND_DRAFT_TEXT = "Fords predate bridges.\n\nThe third version crosses the river at the old ford, and the text says so.\n"


class NoSuchKey(Exception):
    response = {"Error": {"Code": "NoSuchKey"}}


class RecordingStore:
    """The site's bucket as the preview sees it: nothing is stored, every read is a miss, and any write is recorded so a test can say there was none."""

    def __init__(self) -> None:
        self.writes: list[dict] = []

    def get_object(self, **_arguments):
        raise NoSuchKey()

    def head_object(self, **_arguments):
        raise NoSuchKey()

    def list_objects_v2(self, **_arguments):
        return {}

    def put_object(self, **arguments):
        self.writes.append(arguments)

    def delete_object(self, **arguments):
        self.writes.append(arguments)

    def delete_objects(self, **arguments):
        self.writes.append(arguments)


class StoryPreviewSite:
    def __init__(self, *, second_text: str = FIRST_DRAFT_TEXT, third_text: str = SECOND_DRAFT_TEXT, origin: str | None = ORIGIN) -> None:
        self.site = ProjectedSite("sectioned")
        self.client = self.site.client
        self.store = RecordingStore()
        self.origin = origin
        self.lineage = LINEAGE
        first = self.client.get_record("Item", LINEAGE)
        self.versions = {1: first}
        public_id = story_public_id(first)
        self.client._table(CLAIM_MODEL)[public_id] = {"id": public_id, "publicId": public_id, "itemLineageId": LINEAGE}
        self._add_version(2, second_text, "superseded")
        self._add_version(3, third_text, "current")
        self.client._table("Item")[LINEAGE] = self._superseded(first)
        foreign = {**first, "id": f"{FOREIGN_LINEAGE}-v1", "lineageId": FOREIGN_LINEAGE, "slug": "foreign", "tenantId": "other-site", "title": "Another site's Story"}
        self.client._table("Item")[foreign["id"]] = foreign
        self.requests: list[tuple[str, dict]] = []

    def cleanup(self) -> None:
        self.site.cleanup()

    @staticmethod
    def _superseded(row: dict) -> dict:
        return {**row, "versionState": "superseded", **head_stage_fields(row, head=False)}

    def _add_version(self, number: int, text: str, state: str) -> None:
        first = self.versions[1]
        row = {**first, "id": f"{LINEAGE}-v{number}", "versionNumber": number, "versionState": state, "status": "draft", "stage": "reporting", "bodyMarkus": text,
               "updatedAt": f"2026-12-1{number}T10:00:00Z", "versionCreatedAt": f"2026-12-1{number}T10:00:00Z", "changeReason": f"Draft {number}"}
        row = {**row, **head_stage_fields(row, head=state == "current")}
        self.client._table("Item")[row["id"]] = row
        self.versions[number] = row

    def save_revision(self, text: str) -> int:
        """A new draft becomes the current version, the way a save does."""
        for row in [row for row in self.client._table("Item").values() if row.get("lineageId") == LINEAGE and row["versionState"] == "current"]:
            self.client._table("Item")[row["id"]] = self._superseded(row)
        number = max(self.versions) + 1
        self._add_version(number, text, "current")
        return number

    @property
    def environ(self) -> dict[str, str]:
        return {"PAPYRUS_SITE_PUBLIC_URL": self.origin or "", "PAPYRUS_SITE_BUCKET": "site-bucket", "PAPYRUS_SITE_STATIC_DIR": str(self.site.static)}

    def drawn_by_the_projector(self, number: int) -> dict:
        """What the projector's own page build draws for saved version ``number``: the article, and the page the publish path would write holding it."""
        source = PublishedContentSource(self.client)
        item = source.saved_version_item(self.versions[number])
        index = with_saved_version(source.site_index(), item.summary)
        pages = self.site.projector.item_pages(item, index)
        return {"article": self.site.projector.item_article(item, index), "page": pages[sorted(pages)[0]].decode("utf-8")}

    def graphql(self, query: str, variables: dict | None = None) -> dict:
        """The site's answers the preview command reads: a Story's versions (every Story's, as the table holds them) and ``storyCommand``."""
        variables = variables or {}
        self.requests.append((query, variables))
        if "listItemsByLineageAndVersion" in query:
            rows = [row for row in self.client._table("Item").values() if row.get("lineageId") == variables["lineageId"]]
            return {"listItemsByLineageAndVersion": {"items": rows, "nextToken": None}}
        if "storyCommand(" in query:
            assert query == STORY_COMMAND_MUTATION, query
            request = json.loads(variables["input"])
            services = Services(preview=lambda authoring, row: render_saved_version(authoring, row, self.environ, s3_client=self.store),
                                pending_preview=lambda authoring, row: render_saved_version(authoring, row, self.environ, s3_client=self.store, bounded=True),
                                preview_link=lambda authoring, row: preview_link(authoring, row, self.environ, s3_client=self.store),
                                pending_preview_origin=self.origin)
            return {"storyCommand": json.dumps(run_story_operation(request["operation"], request["arguments"], self.client, Caller("editor", "sub-1", "mcp-session"), services))}
        raise AssertionError(f"Unexpected site request: {query[:80]}")
