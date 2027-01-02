"""No public data file the projection writes carries an editor's rating, its tier or its display window (the bucket is readable by anyone)."""

import json

import pytest

from features_backend.steps.home_page_snapshot_steps import NOW, FixtureClient
from papyrus_content.home_page.task import home_page_settings_of, run_home_page_snapshot
from procedures.newsroom.tests.standard_frontend_support import FIXTURES, ProjectedSite

PRIVATE_NAMES = {"stars", "starRating", "starRatedAt", "starRatedBy", "tier", "dwell", "dwellDays", "dwellUntil", "window", "lead", "feature", "brief", "minimum"}


@pytest.fixture
def site():
    directory = FIXTURES / "home-page"
    extra = {f"pages/{path.name}": path.read_bytes() for path in sorted((directory / "pages").glob("*.md"))}
    projected = ProjectedSite(settings=json.loads((directory / "projection.json").read_text(encoding="utf-8")), content=directory / "content", extra_files=extra)
    yield projected
    projected.cleanup()


def names_in(value, found: set[str]) -> None:
    if isinstance(value, dict):
        found.update(value)
        for item in value.values():
            names_in(item, found)
    elif isinstance(value, list):
        for item in value:
            names_in(item, found)


def test_no_public_data_file_carries_a_rating_a_tier_or_a_window(site):
    client = FixtureClient()
    for row in client.rows():
        if row["title"] in ("Accepted one", "Accepted eight"):
            row.update({"starRating": 5 if row["title"] == "Accepted one" else 4, "starRatedAt": "2026-10-31T09:00:00.000Z", "starRatedBy": "an-editor"})
    report = run_home_page_snapshot(site.context, client, home_page_settings_of(site.projector), now=NOW)
    assert "_data/home-page/references.json" in report["written"]
    data_files = {name: content for name, content in site.tree.items() if name.startswith("_data/") and name.endswith(".json")}
    assert "_data/home-page/references.json" in data_files
    for name, content in data_files.items():
        found: set[str] = set()
        names_in(json.loads(content), found)
        assert not found & PRIVATE_NAMES, f"{name} carries {sorted(found & PRIVATE_NAMES)}"
    document = json.loads(data_files["_data/home-page/references.json"])
    assert "stars" not in document["fields"]
    assert all("stars" not in record for record in document["references"])
