"""`stories save-revision-from-files --images` and a figure with no dark picture: warn by default, refuse when the site (or the editor) asks. No AWS, no backend."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
from pathlib import Path
from unittest import mock

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fake_client import FakeAuthoringClient  # noqa: E402

from papyrus_content.story_images import is_figure_picture, plan_lines, plan_story_images  # noqa: E402

LINEAGE = "item-figure-story"
BODY = '::image{src="chart.png" alt="A chart" layout="inline"}\n'


def picture(path: Path, size=(40, 20)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (1, 2, 3)).save(path)
    return path


def make_figure(folder: Path, slug: str = "chart", dark: bool = True) -> None:
    picture(folder / f"{slug}.png")
    if dark:
        picture(folder / f"{slug}.dark.png")
    (folder / f"{slug}.figure.json").write_text(json.dumps({"slug": slug, "themes": ["light", "dark"]}))


def test_a_picture_with_a_figure_sidecar_is_a_figure(tmp_path):
    make_figure(tmp_path)
    picture(tmp_path / "photo.png")
    assert is_figure_picture(tmp_path / "chart.png")
    assert not is_figure_picture(tmp_path / "photo.png")


def test_a_figure_with_only_a_light_picture_is_listed_and_warned_about(tmp_path):
    make_figure(tmp_path, dark=False)
    plan = plan_story_images(BODY, tmp_path, asset_folder="story")
    assert plan.light_only_figures == ["chart.png"]
    warning = [line for line in plan_lines(plan, "item-v2") if "figure-light-only" in line]
    assert len(warning) == 1 and "chart.png" in warning[0] and "papyrus figures render" in warning[0]


def test_a_figure_with_both_pictures_is_not_warned_about(tmp_path):
    make_figure(tmp_path)
    plan = plan_story_images(BODY, tmp_path, asset_folder="story")
    assert plan.light_only_figures == []
    assert not any("figure-light-only" in line for line in plan_lines(plan, "item-v2"))


def test_a_photograph_with_no_dark_picture_is_not_a_figure_and_is_not_warned_about(tmp_path):
    picture(tmp_path / "chart.png")
    plan = plan_story_images(BODY, tmp_path, asset_folder="story")
    assert plan.light_only_figures == []


def test_srcDark_none_on_a_figure_is_still_light_only(tmp_path):
    make_figure(tmp_path)
    plan = plan_story_images('::image{src="chart.png" srcDark="none" alt="A chart"}\n', tmp_path, asset_folder="story")
    assert plan.light_only_figures == ["chart.png"]


def test_a_figure_used_twice_is_listed_once(tmp_path):
    make_figure(tmp_path, dark=False)
    plan = plan_story_images(BODY + "\n" + BODY, tmp_path, asset_folder="story")
    assert plan.light_only_figures == ["chart.png"]


def fresh_client() -> FakeAuthoringClient:
    client = FakeAuthoringClient({
        "Item": [{"id": f"{LINEAGE}-v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "headline": "A story", "title": "A story", "stage": "idea", "slug": "a-story", "type": "untyped", "section": "news"}],
    })
    client.endpoint = "https://example.test/graphql"
    return client


# --- the site's requireDarkFigures setting (kept with its design system; PPY-74ef89) ------------------------------------------------------------------

def site_records(tmp_path: Path, settings: dict | None):
    """A DesignSystemRecords over an in-memory backend holding a pushed design system with the given settings (or none pushed)."""
    from papyrus_content.figures.design_system import DirectorySource
    from papyrus_content.figures.neutral import MAPPING, neutral_design_system
    from papyrus_content.figures.records import DesignSystemRecords
    from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles

    backend = FakeBackend()
    store = DesignSystemRecords(backend, FakeFiles(backend))
    if settings is not None:
        folder = tmp_path / "design-system"
        folder.mkdir(exist_ok=True)
        (folder / "mapping.json").write_text(json.dumps({**MAPPING, "tokens": neutral_design_system().tokens}))
        store.push(DirectorySource(folder), actor="Ada", reason="First", settings=settings)
    return lambda _client: store


def save(tmp_path: Path, *, environment: dict | None = None, records=None):
    """``papyrus stories save-revision-from-files --images`` run through the command line, signed in, against an in-memory site (``stories_bridge``): nothing leaves the process.
    A refusal comes back as a ValueError carrying what the command printed."""
    from features_backend.steps.stories_bridge import SiteOverFake, save_revision_from_files

    client, failure, answer = fresh_client(), None, None
    with mock.patch.dict(os.environ, {"PAPYRUS_PROVENANCE": '{"actorKind": "person"}', **(environment or {})}), \
            mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value={"notChecked": "test"}), \
            mock.patch("papyrus_content.story_triggers.deliver_from_environment"), \
            (mock.patch("papyrus_content.figures.records.DesignSystemRecords", records) if records else contextlib.nullcontext()):
        ran = save_revision_from_files(SiteOverFake(client), LINEAGE, BODY, "r", images=str(tmp_path / "pictures"), extra="--json", version_id=f"{LINEAGE}-v1")
    if ran.status == 0:
        answer = json.loads(ran.out)["result"]
    else:
        failure = ValueError(ran.text)
    return answer, failure, client


def test_a_save_warns_and_still_saves_by_default(tmp_path):
    make_figure(tmp_path / "pictures", dark=False)
    answer, failure, client = save(tmp_path)
    assert failure is None and any("figure-light-only" in warning for warning in answer["warnings"]) and len([row for row in client.tables["Item"].values() if row.get("lineageId") == LINEAGE]) == 2   # the Story's two versions; the save also writes its checklist rows


def test_a_save_refuses_when_the_environment_asks_and_writes_nothing(tmp_path):
    make_figure(tmp_path / "pictures", dark=False)
    _answer, failure, client = save(tmp_path, environment={"PAPYRUS_REQUIRE_DARK_FIGURES": "1"})
    assert isinstance(failure, ValueError) and "no dark picture" in str(failure) and "chart.png" in str(failure) and len(client.tables["Item"]) == 1 and "Nothing was uploaded" in str(failure)


def test_a_complete_figure_saves_without_a_warning_even_when_dark_is_required(tmp_path):
    make_figure(tmp_path / "pictures")
    for environment in ({"PAPYRUS_REQUIRE_DARK_FIGURES": "1"}, {}):
        answer, failure, _client = save(tmp_path, environment=environment)
        assert failure is None and answer["warnings"] == []


def test_the_site_setting_refuses_a_light_only_figure(tmp_path):
    make_figure(tmp_path / "pictures", dark=False)
    _answer, failure, client = save(tmp_path, records=site_records(tmp_path, {"requireDarkFigures": True}))
    assert isinstance(failure, ValueError) and "chart.png" in str(failure) and "dark pictures are required" in str(failure)
    assert "this site's requireDarkFigures setting" in str(failure) and len(client.tables["Item"]) == 1


@pytest.mark.parametrize("settings", [None, {}, {"requireDarkFigures": False}])
def test_a_site_that_does_not_require_dark_figures_only_warns(tmp_path, settings):
    make_figure(tmp_path / "pictures", dark=False)
    answer, failure, _client = save(tmp_path, records=site_records(tmp_path, settings))
    assert failure is None and any("figure-light-only" in warning for warning in answer["warnings"])


def test_the_environment_variable_overrides_the_site_setting_both_ways(tmp_path):
    make_figure(tmp_path / "pictures", dark=False)
    answer, failure, _client = save(tmp_path, environment={"PAPYRUS_REQUIRE_DARK_FIGURES": "0"}, records=site_records(tmp_path, {"requireDarkFigures": True}))
    assert failure is None and answer["warnings"]
    _answer, failure, _client = save(tmp_path, environment={"PAPYRUS_REQUIRE_DARK_FIGURES": "1"}, records=site_records(tmp_path, {"requireDarkFigures": False}))
    assert isinstance(failure, ValueError) and "PAPYRUS_REQUIRE_DARK_FIGURES" in str(failure)


def test_a_setting_that_cannot_be_read_is_not_guessed(tmp_path):
    make_figure(tmp_path / "pictures", dark=False)

    def broken(_client):
        raise RuntimeError("index unavailable")

    _answer, failure, _client = save(tmp_path, records=broken)
    assert isinstance(failure, ValueError) and "Could not read the site's requireDarkFigures setting" in str(failure) and "PAPYRUS_REQUIRE_DARK_FIGURES=0" in str(failure)


def test_the_site_is_not_asked_when_every_figure_has_a_dark_picture(tmp_path):
    make_figure(tmp_path / "pictures")

    def never(_client):
        raise AssertionError("the site setting was read")

    answer, failure, _client = save(tmp_path, records=never)
    assert failure is None and answer["warnings"] == []
