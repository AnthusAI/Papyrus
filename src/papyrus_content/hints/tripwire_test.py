"""The picture-guidance tripwire's rule: what counts as having read the guidance (PPY-c2747f)."""
from __future__ import annotations

from .receipts import parse
from .tripwire import SiteGuidance, _front_matter_pictures, finding

SITE = SiteGuidance(4, 3, 7)


def test_current_figure_guidance_or_current_image_guidance_is_enough():
    assert finding("figure", "s", parse("figure-rules@4+design@3"), SITE, "news") is None
    assert finding("figure", "s", parse("style@7:news:cover-photo"), SITE, "news") is None
    assert finding("image", "s", parse("image@7"), SITE, "news") is None


def test_missing_stale_or_wrong_section_guidance_is_a_finding():
    assert finding("figure", "s", [], SITE, "news")["kind"] == "figure"
    assert finding("figure", "s", parse("figure-rules@4+design@2"), SITE, "news")["designRead"] == "2"
    assert finding("figure", "s", parse("figure-rules@3+design@3"), SITE, "news")["kind"] == "figure"
    assert finding("image", "s", parse("style@7:sport:cover-photo"), SITE, "news")["kind"] == "image"
    assert finding("image", "s", parse("style@6:news:cover-photo"), SITE, "news")["image"] == 7


def test_a_site_with_no_guidance_has_nothing_to_read_and_a_missing_kind_falls_to_the_other():
    assert finding("figure", "s", [], SiteGuidance(None, None, None), "news") is None
    assert finding("figure", "s", [], SiteGuidance(None, None, 7), "news")["kind"] == "image"
    assert finding("image", "s", [], SiteGuidance(4, 3, None), "news")["kind"] == "figure"
    assert finding("figure", "s", parse("figure-rules@packaged+design@neutral"), SiteGuidance(None, None, 7), "news")["kind"] == "image"
    assert finding("figure", "s", parse("figure-rules@packaged+design@neutral"), SiteGuidance(None, None, None), "news") is None


def test_front_matter_pictures_are_read_from_the_cover_keys():
    assert _front_matter_pictures("title: A\nimage: assets/a.png\nimageDark: 'assets/a.dark.png'\n") == {"assets/a.png", "assets/a.dark.png"}
    assert _front_matter_pictures(None) == set()


def test_the_command_line_refusal_prints_the_hint_and_writes_nothing(monkeypatch):
    import io

    from features_backend.fixtures.tool_session import AGENT_ENV

    from .. import command_runner, grammar_cli
    from . import tripwire

    for name, value in AGENT_ENV.items():
        monkeypatch.setenv(name, value)
    applied = []
    monkeypatch.setattr(tripwire, "site_guidance", lambda client: SITE)
    monkeypatch.setattr(tripwire, "required", lambda staff: True)
    monkeypatch.setattr(command_runner.StaffReads, "_story_versions", lambda self, lineage: [{"id": "story-1-v3", "versionState": "current", "section": "news"}])
    monkeypatch.setattr(command_runner.StaffReads, "image_apply", lambda self, principal, **arguments: applied.append(arguments) or {"ok": True})
    out, err = io.StringIO(), io.StringIO()
    status = grammar_cli.run(["images", "apply", "c-1", "--story", "story-1", "--use", "cover", "--alt", "A cabinet", "--version-id", "story-1-v3"], client=object(), out=out, err=err)
    lines = err.getvalue().splitlines()
    assert status == 1 and applied == [] and lines[1].startswith("Usage: papyrus images apply")
    assert lines[-1].split("\t")[:3] == ["hint", "required", "papyrus images style resolve --story story-1 --use cover"]
