import pytest

from papyrus_content.agent_gate import door_client
from papyrus_content.images.operations import operation as operation_row
from papyrus_newsroom import tactus_tools


def stand_in_tool(tool_name):
    def stand_in(story="story-1", stage=""):
        stand_in.scope_seen_while_writing = door_client.current_scope()
        return {"story": story, "version": "version-1"}

    stand_in.__name__ = tool_name
    return stand_in


@pytest.mark.parametrize("tool_name, operation", sorted(tactus_tools.STORY_WRITE_OPERATIONS.items()))
def test_every_story_tool_that_writes_runs_inside_a_door_scope_naming_its_operation(tool_name, operation, monkeypatch):
    monkeypatch.setattr("papyrus_content.agent_gate.story_write_gate.record_write", lambda *arguments, **keywords: None)
    stand_in = stand_in_tool(tool_name)
    conducted = tactus_tools._conducted(stand_in, operation)
    conducted()
    if operation_row(operation).effect == "read":
        assert stand_in.scope_seen_while_writing is None
    else:
        assert stand_in.scope_seen_while_writing == tactus_tools._write_operations(tool_name, {})
        assert operation in stand_in.scope_seen_while_writing
    assert door_client.current_scope() is None


@pytest.mark.parametrize("tool_name", ["papyrus_announce_story", "papyrus_assemble_issue"])
def test_the_announce_and_assembler_runs_write_inside_a_door_scope(tool_name, monkeypatch):
    seen = {}
    target = {"papyrus_announce_story": ("papyrus_content.list_cadence.story_wake", "announce_story", ("announcements_compose", "announcements_deliver")),
              "papyrus_assemble_issue": ("papyrus_content.list_cadence.assembler", "assemble_issue", ("announcements_assemble_issue",))}[tool_name]
    module_name, function_name, expected_scope = target

    def recording_run(*arguments, **keywords):
        seen["scope"] = door_client.current_scope()
        return {}

    monkeypatch.setattr(f"{module_name}.{function_name}", recording_run, raising=True)
    getattr(tactus_tools, tool_name)()
    assert seen["scope"] == expected_scope


def test_a_write_made_outside_every_scope_is_refused_loudly_rather_than_going_ungated():
    class InnerClient:
        def create_record(self, model, payload):
            raise AssertionError("an ungated write reached the inner client")

    gated = door_client.GatedClient(InnerClient(), "run-1", "rate", 1, environ={})
    with pytest.raises(door_client.UngatedWrite):
        gated.create_record("Item", {"id": "item-1"})
