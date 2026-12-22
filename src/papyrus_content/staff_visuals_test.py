"""The images and figures commands of the papyrus grammar (PPY-9ee137): argument translation, who is asking, what each refuses, and which commands run on the hosted tools."""
from __future__ import annotations

import json

import pytest

from .command_registry import BY_PATH
from .images.candidates import InMemoryCandidateStore
from .images.generation import Generation
from .images.handlers import Caller
from .images.profile_fakes import FakeBackend
from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, StaleRevision, ToolError, ToolForbidden
from .staff_visuals import HOSTED_UNAVAILABLE_COMMANDS, IMAGE_ROUND_COMMANDS, VISUAL_COMMANDS, raise_refusal, split_list, target_of

AGENT = Principal("staff", "an-agent", is_agent=True)
PERSON = Principal("staff", "Ada", is_agent=False)


@pytest.fixture(autouse=True)
def a_person_at_a_terminal(monkeypatch):
    """The command line treats a session with no terminal as an agent's (papyrus_content.actor_identity); these tests are a person's unless they say otherwise."""
    monkeypatch.setattr("papyrus_content.actor_identity.terminal_is_interactive", lambda: True)


class RecordingStaff(StaffReads):
    """A staff adapter whose bound operations only record the operation, the arguments and the caller they are run with."""

    def __init__(self):
        super().__init__(FakeBackend("ours"))
        self.runs = []
        self.site_admin = False

    def _bound(self):
        from .images.operations import OPERATIONS

        def handler_for(name):
            def run(arguments, caller):
                from .images.handlers import Outcome

                self.runs.append((name, arguments, caller))
                return Outcome({"echo": name}, "ours")
            return run

        return {item.name: handler_for(item.name) for item in OPERATIONS}


def test_each_image_verb_runs_its_operation_with_the_bound_handlers():
    staff = RecordingStaff()
    calls = [
        ("image_show_capabilities", {}, "image_capabilities", {}),
        ("image_preview_prompt", {"use": "cover", "brief": "A cabinet", "story": "s1", "imageTypes": "a, b", "references": "x"}, "image_prompt_preview",
         {"use": "cover", "brief": "A cabinet", "target": {"kind": "story", "lineageId": "s1"}, "imageTypes": ["a", "b"], "references": ["x"]}),
        ("image_list_candidates", {"roundId": "r1"}, "image_round_get", {"roundId": "r1"}),
        ("image_show_candidate", {"candidateId": "c1"}, "image_candidate_get", {"candidateId": "c1"}),
        ("image_select", {"candidateId": "c1", "reason": "Calm"}, "image_select", {"candidateId": "c1", "reason": "Calm"}),
        ("image_apply", {"candidateId": "c1", "use": "cover", "alt": "A cabinet", "expectedCurrentVersionId": "v1", "reference": "r9"}, "image_apply",
         {"candidateId": "c1", "target": {"kind": "reference", "lineageId": "r9"}, "use": "cover", "alt": "A cabinet", "expectedCurrentVersionId": "v1"}),
        ("image_discard", {"roundId": "r1", "reason": "No"}, "image_discard", {"roundId": "r1", "reason": "No"}),
        ("image_resolve_style", {"use": "cover", "sectionId": "news"}, "image_profile_resolve", {"use": "cover", "sectionId": "news"}),
        ("image_draft_style", {}, "image_profile_init", {}),
        ("image_add_style_example", {"attachmentId": "a", "kind": "exemplar", "imageType": "t", "note": "n", "reason": "r", "expectedCurrentVersionId": "v"}, "image_profile_example_add",
         {"attachmentId": "a", "kind": "exemplar", "imageType": "t", "note": "n", "reason": "r", "expectedCurrentVersionId": "v"}),
        ("image_remove_style_example", {"attachmentId": "a", "reason": "r", "expectedCurrentVersionId": "v"}, "image_profile_example_remove", {"attachmentId": "a", "reason": "r", "expectedCurrentVersionId": "v"}),
    ]
    for method, arguments, operation, expected in calls:
        staff.runs.clear()
        assert getattr(staff, method)(AGENT, **arguments) == {"echo": operation}
        assert [(name, sent) for name, sent, _ in staff.runs] == [(operation, expected)], method


def test_story_and_reference_become_the_target_and_both_is_refused():
    assert target_of("s1", None) == {"kind": "story", "lineageId": "s1"}
    assert target_of(None, "r1") == {"kind": "reference", "lineageId": "r1"}
    assert target_of(None, None) is None
    with pytest.raises(InvalidArgument, match="not both"):
        target_of("s1", "r1")
    with pytest.raises(InvalidArgument, match="--story or --reference"):
        target_of(None, None, required=True)
    with pytest.raises(InvalidArgument, match="candidate or --round"):
        RecordingStaff().image_discard(AGENT, reason="x")
    assert split_list(" a, ,b ") == ["a", "b"] and split_list("") is None and split_list(None) is None


def test_an_operation_error_becomes_a_tool_error_with_its_code():
    def envelope(code, **details):
        return {"ok": False, "op": "x", "error": {"code": code, "message": f"{code} said", "retryable": False, "details": details}}

    with pytest.raises(StaleRevision, match="stale_version said"):
        raise_refusal(envelope("stale_version"))
    with pytest.raises(NotFound):
        raise_refusal(envelope("not_found"))
    with pytest.raises(InvalidArgument) as invalid:
        raise_refusal(envelope("invalid_input", path="brief"))
    assert invalid.value.field == "brief"
    with pytest.raises(ToolForbidden, match="human_required said"):
        raise_refusal(envelope("human_required"))
    with pytest.raises(ToolError) as other:
        raise_refusal(envelope("generation_not_configured"))
    assert other.value.code == "generation_not_configured" and other.value.message == "generation_not_configured said"
    with pytest.raises(NotFound, match='Details: {"expectedCurrentVersionId": "none"}'):
        raise_refusal(envelope("not_found", expectedCurrentVersionId="none"))


def test_an_agent_principal_is_an_agent_caller_and_the_cli_is_a_person():
    staff = RecordingStaff()
    staff.image_select(AGENT, candidateId="c", reason="r")
    staff.image_select(PERSON, candidateId="c", reason="r")
    assert [caller.kind for _, _, caller in staff.runs] == ["agent", "person"]
    assert [caller.is_admin for _, _, caller in staff.runs] == [False, False]
    staff.site_admin = True
    staff.image_select(PERSON, candidateId="c", reason="r")
    assert staff.runs[-1][2].is_admin is True and staff.runs[-1][2].subject == "Ada"


def generation(**options):
    class Backend(FakeBackend):
        def create_model_attachment_download(self, attachment_id):
            return {"downloadUrl": f"https://example.invalid/{attachment_id}"}

    store = InMemoryCandidateStore()
    store.picture_attachment = lambda path: {"id": "attachment-1"} if path in store.files else None
    return Generation(Backend("ours"), store, {}, now=lambda: "2026-12-08T10:00:00Z", **options), store


def ready(store, **fields):
    store.save_round({"roundId": "round-1", "use": "cover", "imageType": "t", "brief": "b", "target": {"kind": "story", "lineageId": "s1"}})
    store.put_file("newsroom/image-candidates/round-1/c1.png", b"png")
    store.save_candidate({"id": "c1", "roundId": "round-1", "position": 1, "status": "ready", "imageType": "t", "model": "m", "provider": "p", "costUsd": 0.04,
                         "filePath": "newsroom/image-candidates/round-1/c1.png", "mediaType": "image/png", "width": 10, "height": 10, **fields})


def test_show_candidate_returns_metadata_and_a_preview_address_without_the_file_path():
    service, store = generation()
    ready(store)
    result = service.candidate_get({"candidateId": "c1"}, Caller()).result
    assert result["previewUrl"] == "https://example.invalid/attachment-1"
    assert "filePath" not in result["candidate"] and result["candidate"]["model"] == "m" and result["candidate"]["costUsd"] == 0.04
    store.files.clear()
    assert "previewUrl" not in service.candidate_get({"candidateId": "c1"}, Caller()).result
    from .images.handlers import ImageOperationError

    with pytest.raises(ImageOperationError) as missing:
        service.candidate_get({"candidateId": "nope"}, Caller())
    assert missing.value.code == "not_found"


def test_select_records_the_pick_and_refuses_a_closed_candidate():
    from .images.handlers import ImageOperationError

    service, store = generation()
    ready(store)
    before = dict(store.get_candidate("c1"))
    result = service.select({"candidateId": "c1", "reason": "Calmest"}, Caller(kind="agent", subject="bot", delegated_by="Ada")).result
    assert result["selection"] == {"by": "bot", "byKind": "agent", "delegatedBy": "Ada", "at": "2026-12-08T10:00:00Z", "reason": "Calmest"}
    saved = store.get_candidate("c1")
    assert saved["selection"] == result["selection"] and {key: saved[key] for key in before} == before and saved["status"] == "ready"
    store.save_candidate({**saved, "status": "applied"})
    with pytest.raises(ImageOperationError) as closed:
        service.select({"candidateId": "c1", "reason": "x"}, Caller())
    assert closed.value.code == "candidate_closed"
    store.save_candidate({**saved, "status": "running"})
    with pytest.raises(ImageOperationError) as running:
        service.select({"candidateId": "c1", "reason": "x"}, Caller())
    assert running.value.code == "candidate_not_ready"
    with pytest.raises(ImageOperationError) as stock:
        service.select({"candidateRef": "stock-1", "reason": "x"}, Caller())
    assert stock.value.code == "source_not_allowed"


def test_generate_is_hosted_only_through_the_runner_and_local_figure_verbs_are_not_hosted_and_apply_is():
    assert IMAGE_ROUND_COMMANDS == {"images generate"} and not IMAGE_ROUND_COMMANDS & HOSTED_UNAVAILABLE_COMMANDS
    assert "images apply" not in HOSTED_UNAVAILABLE_COMMANDS and "images unapply" not in HOSTED_UNAVAILABLE_COMMANDS
    assert {"images pictures create", "figures render", "figures variants create", "guidelines files check", "guidelines files export",
            "guidelines checks run", "guidelines rewrites suggest"} <= HOSTED_UNAVAILABLE_COMMANDS
    for words in ("images generate", "figures check", "guidelines show"):
        assert BY_PATH[tuple(words.split())].words in VISUAL_COMMANDS
    assert "figures check" not in HOSTED_UNAVAILABLE_COMMANDS and "images candidates show" not in HOSTED_UNAVAILABLE_COMMANDS
    assert HOSTED_UNAVAILABLE_COMMANDS <= VISUAL_COMMANDS and "stories show" not in VISUAL_COMMANDS and "system config show" not in VISUAL_COMMANDS


# --- figures --------------------------------------------------------------------------------------------------------------------------------

METADATA = {"slug": "plain", "kind": "diagram", "layout": "wide", "alt": "One tile", "caption": "A tile.", "labelled_as": "illustration", "credit": ""}
SOURCE_TEXT = None


def figure_staff(monkeypatch, design_system):
    staff = StaffReads(FakeBackend("ours"))
    monkeypatch.setattr(StaffReads, "_design_system", lambda self, neutral: design_system)
    monkeypatch.setattr("papyrus_content.guidelines.figure_rules.figure_rules", lambda client, packaged, guidelines=None: {"text": packaged, "source": "packaged", "reference": None})
    return staff


def test_figure_check_uses_the_stored_design_system_and_reports_the_directive(monkeypatch):
    from .figures.figures_test import METADATA as FIGURE_METADATA, SOURCE
    from .figures.neutral import neutral_design_system

    staff = figure_staff(monkeypatch, neutral_design_system())
    answer = staff.figure_check(AGENT, body=SOURCE, metadata=FIGURE_METADATA)
    assert answer["ok"] is True and answer["problems"] == [] and answer["rules"] == {"source": "packaged", "version": None}
    assert 'src="plain.png"' in answer["directive"] and answer["designSystem"] == neutral_design_system().name
    assert any("generic font" in warning for warning in answer["warnings"])
    broken = staff.figure_check(AGENT, body=SOURCE.replace("{ink}", "{nope}"), metadata={**FIGURE_METADATA, "alt": ""})
    assert broken["ok"] is False and any("nope" in problem and "light" in problem for problem in broken["problems"]) and any("dark" in problem for problem in broken["problems"])
    assert "directive" not in broken


def test_figure_check_without_a_design_system_names_the_neutral_default():
    staff = StaffReads(FakeBackend("ours"))
    with pytest.raises(NotFound, match="neutral-default|neutral default"):
        staff.figure_check(AGENT, body="<svg/>", metadata={})
