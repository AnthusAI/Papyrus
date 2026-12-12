"""story_localize.tac run through Tactus: the procedure calls its one tool and answers with the contract (no model, no network)."""
from __future__ import annotations

import asyncio
from pathlib import Path
from unittest import mock

import pytest

OUTPUT = {"story": "story-a--zh-Hans", "language": "zh-Hans", "version": "story-a--zh-Hans-v1", "reason": "Fixed one number and dismissed one name finding.",
          "outcome": "saved", "published": False, "rounds": 3, "costUsd": 0.004, "sourceCharacters": 5200, "findings": {}, "imagesWithText": 2,
          "runKey": "k"}


def run_procedure(inputs):
    pytest.importorskip("tactus")
    from tactus.adapters.memory import MemoryStorage
    from tactus.core import TactusRuntime
    from tactus.core.mocking import MockManager, set_current_mock_manager
    from tactus.protocols.result import TactusResult

    source = Path(__file__).resolve().parents[3] / "procedures/newsroom/story_localize.tac"
    runtime = TactusRuntime(procedure_id="papyrus-procedure-newsroom", storage_backend=MemoryStorage(), openai_api_key="unused", source_file_path=str(source))
    runtime.dependency_mode = "none"
    manager = MockManager()
    manager.disable_mock()
    runtime.mock_manager = manager
    set_current_mock_manager(manager)
    calls = []

    def tool(**kwargs):
        calls.append(kwargs)
        return dict(OUTPUT)

    with mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(object(), None)), \
            mock.patch("papyrus_content.localize.run.localize_story", side_effect=lambda client, **kwargs: tool(**kwargs)):
        result = asyncio.run(runtime.execute(source.read_text(encoding="utf-8"), inputs, format="lua"))
    output = result.get("result")
    return result, (output.output if isinstance(output, TactusResult) else output), calls


def test_the_procedure_translates_through_its_tool_and_answers_with_the_contract():
    result, output, calls = run_procedure({"story": "story-a", "language": "zh-Hans", "ceiling_usd": 1})
    assert result.get("success"), result.get("error")
    assert calls == [{"story": "story-a", "language": "zh-Hans", "ceiling_usd": 1, "source_version": None, "automation_id": None, "procedure_key": None, "deadline": None}]
    assert output["story"] == "story-a--zh-Hans" and output["outcome"] == "saved" and output["published"] is False and output["rounds"] == 3
    assert "hold" not in output and "revertedBlocks" not in output
    assert output["sourceCharacters"] == 5200 and output["costUsd"] == 0.004 and output["imagesWithText"] == 2


def test_the_cost_history_is_read_from_the_procedure_the_automation_runs():
    from papyrus_content.localize.record import automation_procedure_key
    from procedures.newsroom.tests.fake_client import FakeAuthoringClient

    client = FakeAuthoringClient()
    assert automation_procedure_key(client, None) is None
    client.upsert("Automation", {"id": "site.story-localize", "procedureKey": "site.story-localize"})
    assert automation_procedure_key(client, "site.story-localize") == "site.story-localize"
    with pytest.raises(ValueError, match="does not exist"):
        automation_procedure_key(client, "site.missing")
