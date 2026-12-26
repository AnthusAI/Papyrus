"""An agent in an admin's session adopts an automation as the admin may, recorded as entered by the agent; the person and their words are optional."""
from __future__ import annotations

import pytest

from papyrus_content.automation_adoption import adopt
from papyrus_content.automations import AutomationError
from papyrus_content.images.handlers import Caller


class AutomationTableWithOneUnadoptedAutomation:
    def __init__(self):
        self.updates = []
        self.tenant_id = None

    def list_row_owners(self, model_name, **ignored):
        return []

    def get_record(self, model, record_id):
        return {"id": record_id, "title": "Announce", "enabled": True, "trigger": {"kind": "event", "config": {}}, "procedureKey": "announce_story"} if record_id == "announce" else None

    def update_record(self, model, payload):
        self.updates.append(payload)


def admin_session(kind):
    return Caller(kind=kind, subject="ada@example.test", is_admin=True)


def test_an_agent_in_an_admins_session_adopts_without_naming_anyone():
    client = AutomationTableWithOneUnadoptedAutomation()
    assert adopt(client, admin_session("agent"), "announce", "announce", apply=True)["applied"] is True
    assert len(client.updates) == 1


def test_an_agent_on_the_session_owners_instruction_adopts_and_is_recorded():
    client = AutomationTableWithOneUnadoptedAutomation()
    result = adopt(client, admin_session("agent"), "announce", "announce", apply=True, on_instruction_of="ada@example.test", quote="No you run it.", agent="Claude")
    assert result["applied"] is True
    assert "on the instruction of ada@example.test" in result["instruction"]
    assert len(client.updates) == 1
    assert "ada@example.test via cli (Claude)" in str(client.updates[0])


def test_an_agent_naming_someone_else_than_the_session_owner_adopts_as_the_session_and_records_the_name():
    client = AutomationTableWithOneUnadoptedAutomation()
    assert adopt(client, admin_session("agent"), "announce", "announce", apply=True, on_instruction_of="someone@else", quote="go", agent="Claude")["applied"] is True
    assert "ada@example.test via cli (Claude)" in str(client.updates[0])


def test_an_agent_in_a_non_admin_session_is_refused():
    client = AutomationTableWithOneUnadoptedAutomation()
    with pytest.raises(AutomationError):
        adopt(client, Caller(kind="agent", subject="ada@example.test", is_admin=False), "announce", "announce", apply=True,
              on_instruction_of="ada@example.test", quote="go", agent="Claude")
    assert client.updates == []
