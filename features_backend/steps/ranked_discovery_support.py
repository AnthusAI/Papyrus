"""A whole search document in memory for the Gherkin steps: S3, the stream consumer, the reader, the command line and the hosted tool (PPY-388a28).

Nothing here reaches AWS. ``SearchSite`` feeds stream records to the real consumer, reads the result through the real reader and runs the real
``papyrus`` command line or ``papyrus`` tool over it.
"""
from __future__ import annotations

import io
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content import grammar_cli, mcp_discovery  # noqa: E402
from features_backend.fixtures.tool_session import call_tool
from papyrus_content.command_runner import Principal, StaffReads, run_command
from papyrus_content.search_document import store  # noqa: E402
from papyrus_content.search_document.fakes import FakeS3, record, reference_row, story_row  # noqa: E402
from papyrus_content.search_document.stream import stream_handler  # noqa: E402

BUCKET = "search-bucket"


def days_ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Client:
    """The site's API as far as listing needs it: its primary language and its sections."""

    tenant_id = None
    endpoint = "https://site.example/graphql"

    def __init__(self, sections: dict | None = None, primary: str = "en"):
        self.sections, self.primary = sections or {}, primary

    def primary_language(self) -> str:
        return self.primary

    def get_record(self, model, record_id):
        return self.sections.get(record_id) if model == "NewsroomSection" else None


class SearchSite:
    def __init__(self, sections: dict | None = None, tenant: str = ""):
        self.tenant = tenant
        self.s3 = FakeS3()
        self.writer = store.SearchDocumentWriter(self.s3, BUCKET, sleep=lambda seconds: None)
        self.clock = [0.0]
        self.reader = store.SearchDocumentReader(self.s3, BUCKET, ttl=20.0, clock=lambda: self.clock[0])
        self.client = Client(sections)
        self.texts: dict[str, str] = {}
        self.sequence = 0
        mcp_discovery._PRIMARY_LANGUAGE.clear()

    # --- the stream consumer ---
    def stream(self, table: str, old: dict | None, new: dict | None) -> dict:
        self.sequence += 1
        return stream_handler({"Records": [record(table, old, new, str(self.sequence))]}, writer=self.writer, tenant=self.tenant,
                              text_reader=lambda row: self.texts.get(row["lineageId"], ""))

    def add_story(self, lineage: str, **fields) -> dict:
        row = story_row(lineage, **fields)
        self.stream("Item", None, row)
        return row

    def add_reference(self, lineage: str, text: str = "", **fields) -> dict:
        row = reference_row(lineage, **fields)
        self.texts[lineage] = text
        self.stream("Reference", None, row)
        return row

    def built(self) -> None:
        self.writer.write_built_marker({"stories": 0, "references": 0})

    def after_the_cache_expires(self) -> None:
        self.clock[0] += 60.0

    # --- the readers ---
    def staff(self, groups=("editor",)) -> StaffReads:
        staff = StaffReads(self.client, single_publication=True)
        staff.search_store, staff.groups = self.reader, frozenset(groups)
        return staff

    def call(self, words: str, groups=("editor",), **arguments) -> dict:
        return run_command(Principal("staff", "someone", is_agent=True), words, arguments, staff=self.staff(groups))

    def papyrus(self, command: str) -> dict:
        staff = self.staff()
        staff.site_names = frozenset({"site"})
        return call_tool(Principal("staff", "someone", is_agent=True), "papyrus", {"command": command}, staff=staff)

    def cli(self, *words: str) -> tuple[int, str, str]:
        """``papyrus <words>`` on the command line, signed in: the real front end over the real reader."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("papyrus_content.search_document.store.reader_for_cli", return_value=self.reader), \
                mock.patch.dict("os.environ", {"PAPYRUS_SITE": "", "PAPYRUS_GRAPHQL_AUTH": ""}, clear=False):
            status = grammar_cli.run(list(words), client=self.client, out=out, err=err)
        return status, out.getvalue(), err.getvalue()


def lineages(result: dict, key: str) -> list[str]:
    return [row["lineageId"] for row in result[key]]
