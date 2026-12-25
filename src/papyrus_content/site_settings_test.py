"""Where a run finds the site's settings (features_backend/stories/lens-check.feature has the narrative)."""
from __future__ import annotations

import json
from pathlib import Path

from .lens_evidence import NO_SETTINGS, site_for_checks
from .site_settings import BUNDLED_SITE_DIRECTORY, site_static_directory, site_urls_for_checks


def write_settings(directory: Path, **settings) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "projection.json").write_text(json.dumps({"site": {"name": "Example", "productionUrl": "https://example.test"}, **settings}), encoding="utf-8")
    return directory


def test_an_explicit_directory_wins_then_the_environment_then_the_checkout_then_the_bundle(tmp_path):
    explicit, configured = write_settings(tmp_path / "explicit"), write_settings(tmp_path / "configured")
    checkout, bundle = tmp_path / "checkout", tmp_path / "bundle"
    write_settings(checkout / "web")
    write_settings(bundle / BUNDLED_SITE_DIRECTORY)
    where = {"cwd": checkout, "bundle_root": bundle}
    assert site_static_directory(explicit, {"PAPYRUS_SITE_STATIC_DIR": str(configured)}, **where) == explicit
    assert site_static_directory(None, {"PAPYRUS_SITE_STATIC_DIR": str(configured)}, **where) == configured
    assert site_static_directory(None, {}, **where) == checkout / "web"
    assert site_static_directory(None, {}, cwd=tmp_path / "elsewhere", bundle_root=bundle) == bundle / BUNDLED_SITE_DIRECTORY


def test_nothing_is_guessed_when_no_place_has_the_settings(tmp_path):
    assert site_static_directory(None, {}, cwd=tmp_path, bundle_root=tmp_path) is None
    (tmp_path / "web").mkdir()   # a web directory with no projection.json is not the site's settings
    assert site_static_directory(None, {}, cwd=tmp_path, bundle_root=tmp_path) is None


def test_the_checks_read_the_settings_the_deploy_bundled(tmp_path, monkeypatch):
    from . import site_settings

    bundle = tmp_path / "bundle"
    write_settings(bundle / BUNDLED_SITE_DIRECTORY, urls={"storyAddress": "id", "basePath": "/articles"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAPYRUS_SITE_STATIC_DIR", raising=False)
    monkeypatch.setattr(site_settings, "BUNDLE_ROOT", bundle)
    site = site_for_checks()
    assert site is not None and site.urls == {"storyAddress": "id", "basePath": "/articles"}
    assert site.environment.origin == "https://example.test"
    assert site_urls_for_checks() == {"storyAddress": "id", "basePath": "/articles"}


def test_a_run_in_the_sites_checkout_reads_web_projection_json(tmp_path, monkeypatch):
    write_settings(tmp_path / "web", urls={"storyAddress": "id"})
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAPYRUS_SITE_STATIC_DIR", raising=False)
    assert site_for_checks() is not None and site_urls_for_checks() == {"storyAddress": "id"}


def test_with_no_settings_there_is_no_site_and_the_message_names_only_what_works(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAPYRUS_SITE_STATIC_DIR", raising=False)
    from . import site_settings

    monkeypatch.setattr(site_settings, "BUNDLE_ROOT", tmp_path / "none")
    assert site_for_checks() is None and site_urls_for_checks() == {}
    assert "--static" not in NO_SETTINGS and "web/projection.json" in NO_SETTINGS and "PAPYRUS_SITE_STATIC_DIR" in NO_SETTINGS
