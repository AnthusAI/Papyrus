"""An import that cannot finish inside the call's time says so before it saves anything, and logs how long each step took."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from papyrus_content.localize import import_copy


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class SlowChecker:
    versions = {}

    def __init__(self, clock, seconds_per_check):
        self.clock, self.seconds_per_check = clock, seconds_per_check

    def parity(self, english, copy):
        self.clock.now += self.seconds_per_check
        return [], None

    def copy_edit(self, text):
        self.clock.now += self.seconds_per_check
        return [], None

    def faithfulness_document(self, english, copy):
        return [], None


def a_story_of_blocks(monkeypatch, clock, *, blocks, seconds_per_check):
    block = lambda number: SimpleNamespace(id=f"b{number}", kind="title" if number == 0 else "paragraph", text=f"Text {number}", translated=True)   # noqa: E731
    pairs = [(block(number), block(number)) for number in range(blocks)]
    source = SimpleNamespace(lineage_id="story", version_id="story-v1", version_number=1, content_hash="hash", fields=(), deck="", body="", title="T")
    request = SimpleNamespace(source=source, language="es-419", checker=SlowChecker(clock, seconds_per_check), run_key="")
    saved = []
    monkeypatch.setattr(import_copy, "collect", lambda *arguments, **keywords: request)
    monkeypatch.setattr(import_copy, "read_copy", lambda *arguments, **keywords: SimpleNamespace(body="", title="T", deck="", fields={}))
    monkeypatch.setattr(import_copy, "blocks_of", lambda *arguments, **keywords: [])
    monkeypatch.setattr(import_copy, "align", lambda *arguments, **keywords: pairs)
    monkeypatch.setattr(import_copy, "join_body", lambda texts: "\n\n".join(texts))
    monkeypatch.setattr(import_copy, "run_key", lambda *arguments, **keywords: "key")
    monkeypatch.setattr(import_copy, "_versions", lambda *arguments, **keywords: [])
    monkeypatch.setattr(import_copy, "_is_front", lambda block: False)
    monkeypatch.setattr(import_copy.desired_state, "current", lambda *arguments, **keywords: None)
    monkeypatch.setattr(import_copy, "save", lambda *arguments, **keywords: saved.append(keywords) or {"id": "saved"})
    monkeypatch.setattr(import_copy.desired_state, "settled", lambda *arguments, **keywords: None)
    monkeypatch.setattr(import_copy, "_provenance", lambda *arguments, **keywords: {})
    return saved


def run_import(clock, deadline, apply=True):
    return import_copy.import_translation(object(), story="story", language="es-419", body="x", front_matter=None, written_by="Ana", applied_by="ana", reason="r",
                                          apply=apply, deadline=deadline, clock=clock)


def test_an_import_whose_checks_will_not_fit_the_call_saves_nothing_and_says_so_in_words(monkeypatch):
    clock = Clock()
    saved = a_story_of_blocks(monkeypatch, clock, blocks=52, seconds_per_check=0.5)   # one second a block, 52 s of checks
    with pytest.raises(import_copy.ImportNeedsMoreTime, match="nothing was saved.*Nothing is half done.*command line"):
        run_import(clock, deadline=clock() + 23)
    assert saved == []


def test_an_import_that_fits_is_saved_and_the_deadline_changes_nothing(monkeypatch):
    clock = Clock()
    saved = a_story_of_blocks(monkeypatch, clock, blocks=10, seconds_per_check=0.1)
    assert run_import(clock, deadline=clock() + 23).record == {"id": "saved"}
    assert len(saved) == 1


def test_a_call_with_no_deadline_is_never_refused(monkeypatch):
    clock = Clock()
    a_story_of_blocks(monkeypatch, clock, blocks=52, seconds_per_check=5)
    assert run_import(clock, deadline=None).record == {"id": "saved"}


def test_checks_that_finish_but_leave_no_time_for_the_save_are_refused_before_it_starts(monkeypatch):
    clock = Clock()
    saved = a_story_of_blocks(monkeypatch, clock, blocks=1, seconds_per_check=1.0)   # 2 s of checks
    with pytest.raises(import_copy.ImportNeedsMoreTime, match="the save needs more time"):
        run_import(clock, deadline=clock() + 8.0)
    assert saved == []


def test_a_dry_run_needs_no_time_for_a_save(monkeypatch):
    clock = Clock()
    a_story_of_blocks(monkeypatch, clock, blocks=2, seconds_per_check=1.0)
    assert run_import(clock, deadline=clock() + 8.0, apply=False).record is None


def test_in_a_function_each_step_is_logged_with_its_seconds(monkeypatch, capsys):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "ToolsFunction")
    clock = Clock()
    a_story_of_blocks(monkeypatch, clock, blocks=3, seconds_per_check=0.25)
    run_import(clock, deadline=None)
    logged = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert logged["blocks"] == 3 and logged["ended"] == "saved"
    assert logged["importSteps"]["parity"] == 0.75 and logged["importSteps"]["copy edit"] == 0.75 and set(logged["importSteps"]) >= {"collect", "align", "save"}


def test_outside_a_function_nothing_is_logged(monkeypatch, capsys):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    clock = Clock()
    a_story_of_blocks(monkeypatch, clock, blocks=3, seconds_per_check=0.25)
    run_import(clock, deadline=None)
    assert capsys.readouterr().err == ""


def test_the_save_and_the_checks_that_the_request_was_not_changed_read_the_site_and_never_the_memo(monkeypatch):
    from papyrus_content.read_memo import ReadsOnce

    clock = Clock()
    a_story_of_blocks(monkeypatch, clock, blocks=3, seconds_per_check=0.1)
    clients_that_read_or_wrote = {}

    def noting(name, answer):
        def note(client, *arguments, **keywords):
            clients_that_read_or_wrote.setdefault(name, client)
            return answer
        return note

    monkeypatch.setattr(import_copy, "_versions", noting("versions", []))
    monkeypatch.setattr(import_copy, "save", noting("save", {"id": "saved"}))
    monkeypatch.setattr(import_copy.desired_state, "current", noting("current", None))
    monkeypatch.setattr(import_copy.desired_state, "settled", noting("settled", None))
    site_client = object()
    import_copy.import_translation(site_client, story="story", language="es-419", body="x", front_matter=None, written_by="Ana", applied_by="ana", reason="r",
                                   apply=True, deadline=None, clock=clock)
    assert set(clients_that_read_or_wrote) == {"versions", "current", "save", "settled"}
    assert all(client is site_client and not isinstance(client, ReadsOnce) for client in clients_that_read_or_wrote.values())
