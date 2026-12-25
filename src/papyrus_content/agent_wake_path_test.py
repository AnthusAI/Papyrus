from types import SimpleNamespace

import pytest

from papyrus_content import agent_catch_up as catching_up
from papyrus_content import agent_listeners
from papyrus_content import item_change_feed as feed
from papyrus_content import wake_gate
from papyrus_content.agent_policy.console_rungs import core_definitions
from papyrus_content.wake_gate_test import gate

SITE = feed.Site(publication_id="site", appsync_endpoint="https://example.test/graphql", tenant_id="tenant-1")

SITE_OWN_DEFINITIONS = [
    SimpleNamespace(id="site-ruling-finish", responsibility="finish", data={
        "procedure": "ruling_finish", "paid": True, "serialBy": "subject", "safeToRepeat": True,
        "wakes": {"changes": [{"kind": "Item", "change": "step_changed", "filter": {"step": "copy_edit", "state": "done"}}]}}),
    SimpleNamespace(id="site-ruling-copy-edit", responsibility="improve", data={
        "procedure": "story.copy_edit", "paid": True, "serialBy": "subject", "safeToRepeat": True,
        "wakes": {"changes": [{"kind": "Item", "change": "step_changed", "filter": {"step": "fact_check", "state": "done"}}]}}),
    SimpleNamespace(id="site-free-step-agent", responsibility="improve", data={
        "procedure": "story.free", "paid": False, "serialBy": "subject", "safeToRepeat": True,
        "wakes": {"changes": [{"kind": "Item", "change": "stage_entered", "filter": {"stage": "review"}}]}}),
]

EVERY_DEFINITION_A_SITE_REGISTERS = [definition for definition in [*core_definitions(), *SITE_OWN_DEFINITIONS] if definition.data["wakes"].get("changes")]
AUTOMATION_NAME_OF = {definition.id: f"registered-{definition.id}" for definition in EVERY_DEFINITION_A_SITE_REGISTERS}
INDEX = agent_listeners.build(EVERY_DEFINITION_A_SITE_REGISTERS, AUTOMATION_NAME_OF)


def listened_changes():
    return [pytest.param(definition, listened, id=f"{definition.id}:{listened['kind']}/{listened['change']}")
            for definition in EVERY_DEFINITION_A_SITE_REGISTERS for listened in definition.data["wakes"]["changes"]]


def change_matching(listened):
    filter_fields = dict(listened.get("filter") or {})
    what = f"{listened['change']}.{filter_fields['stage']}" if listened["change"] == "stage_entered" else listened["change"]
    return feed.Change(listened["change"], "row-1", "story-1", "row-1", what, "person", None, "2026-12-25T15:00:00Z",
                       attributes={**filter_fields, "actorKind": "person"}, kind=listened["kind"], subject=None)


@pytest.mark.parametrize("definition, listened", listened_changes())
def test_every_registered_definition_is_woken_under_the_name_of_its_automation_record(definition, listened):
    requests = feed.wakes_for(change_matching(listened), INDEX, SITE)
    automation_ids = {request["trigger"]["automationId"] for request in requests}
    assert AUTOMATION_NAME_OF[definition.id] in automation_ids
    assert definition.id not in automation_ids


@pytest.mark.parametrize("definition, listened", listened_changes())
def test_the_gate_sends_a_free_agents_wake_and_holds_a_paid_agents_wake_for_its_quiet_window(definition, listened):
    request = next(request for request in feed.wakes_for(change_matching(listened), INDEX, SITE) if request["trigger"]["automationId"] == AUTOMATION_NAME_OF[definition.id])
    sent = []
    held_gate = gate()
    outcome = held_gate.release(request, sent.append)
    if definition.data["paid"]:
        assert outcome["status"] == "waiting" and sent == []
        record_kind, subject = wake_gate.quiet_timer_of(request)
        assert held_gate.timers.set[0][:2] == (record_kind, subject)
    else:
        assert outcome == {"status": "sent"} and len(sent) == 1


@pytest.mark.parametrize("definition, listened", listened_changes())
def test_catch_up_never_sends_a_second_start_for_a_paid_agent_whose_quiet_window_is_pending(definition, listened):
    request = next(request for request in feed.wakes_for(change_matching(listened), INDEX, SITE) if request["trigger"]["automationId"] == AUTOMATION_NAME_OF[definition.id])
    pending = {}
    due = catching_up.quiet_window_due_at(request, lambda kind, subject: pending.update(asked=(kind, subject)) or "2026-12-25T15:36:00Z")
    if definition.data["paid"]:
        assert due == "2026-12-25T15:36:00Z" and pending["asked"] == wake_gate.quiet_timer_of(request)
    else:
        assert due is None and pending == {}
