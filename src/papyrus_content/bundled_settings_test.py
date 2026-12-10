"""The settings bundled with a function (features/lambda-environment-budget.feature): plugin settings and list settings live in
papyrus_settings.json, and the private Story sources are named by model, so neither grows the 4 KB environment."""
import json

import pytest

from papyrus_content.bundled_settings import SETTINGS_FILE, bundled_settings, plugin_settings
from papyrus_content.projection.runtime import live_prefixes
from papyrus_content.reader_steering.task import ReaderSnapshotNotEnabled, snapshot_settings
from papyrus_content.spime_publication_feed import private_source_models, source_model


def write(tmp_path, document):
    (tmp_path / SETTINGS_FILE).write_text(json.dumps(document), encoding="utf-8")
    return tmp_path


def test_a_bundle_without_the_file_has_no_settings(tmp_path):
    assert bundled_settings(tmp_path) == {}
    assert plugin_settings("reader-steering", tmp_path) is None


def test_a_plugin_reads_its_own_settings(tmp_path):
    root = write(tmp_path, {"plugins": {"reader-steering": {"dimensions": ["real"]}}, "publication": {"livePrefixes": ["conversations/"]}})
    assert plugin_settings("reader-steering", root) == {"dimensions": ["real"]}
    assert plugin_settings("signup", root) is None
    assert live_prefixes(bundled_settings(root)) == ("conversations/",)


def test_the_file_must_hold_an_object(tmp_path):
    (tmp_path / SETTINGS_FILE).write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        bundled_settings(tmp_path)


def test_the_snapshot_needs_the_plugin_settings():
    # The source tree has no bundled file, so the snapshot refuses unless it is given settings.
    with pytest.raises(ReaderSnapshotNotEnabled):
        snapshot_settings()
    assert snapshot_settings({"dimensions": ["real"], "karma": {}, "ranking": {}}).dimensions == ("real",)


def test_private_sources_are_named_by_model():
    assert private_source_models({"PAPYRUS_PRIVATE_SOURCE_MODELS": "Item, Message,,ItemTag"}) == {"Item", "Message", "ItemTag"}
    assert private_source_models({}) == frozenset()
    assert source_model("ItemTag-abcdefghijklmnopqrstuvwxyz-NONE") == "ItemTag"
    assert source_model("Message") == "Message"
