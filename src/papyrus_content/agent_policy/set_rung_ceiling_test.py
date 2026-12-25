import pytest

from papyrus_content.agent_policy import set_rung
from papyrus_content.agent_policy.agent_policy_test import ADMIN, make
from papyrus_content.agent_policy.console_rungs import core_definitions, rung_board
from papyrus_content.agent_policy.document import PolicyError
from papyrus_content.agent_rungs import RUNGS

SITE_TENANT = "alpha"


def hygiene_definition():
    return next(definition for definition in core_definitions() if definition.id == "hygiene")


def test_every_core_definition_has_a_ceiling_on_the_ladder():
    for definition in core_definitions():
        assert set_rung.ceiling_of(definition) in RUNGS, definition.id


def test_the_hygiene_sweep_has_no_gated_operation_and_reaches_propose_and_no_higher():
    assert hygiene_definition().data["operations"] == {}
    assert set_rung.ceiling_of(hygiene_definition()) == "propose"


def test_setting_hygiene_to_propose_previews_and_then_applies():
    store, _table = make()
    definitions = core_definitions()
    preview = set_rung.plan(store, SITE_TENANT, ADMIN, definitions, "hygiene", "propose", reason="first real sweep")
    assert preview.changed and not preview.applied and preview.ceiling == "propose"
    applied = set_rung.apply(store, SITE_TENANT, ADMIN, definitions, "hygiene", "propose", reason="first real sweep")
    assert applied.applied and applied.after["rung"] == "propose"
    assert store.read(SITE_TENANT).document["agents"]["hygiene"]["rung"] == "propose"


def test_hygiene_cannot_be_set_above_propose():
    store, _table = make()
    with pytest.raises(PolicyError) as error:
        set_rung.plan(store, SITE_TENANT, ADMIN, core_definitions(), "hygiene", "draft", reason="too high")
    assert error.value.code == "constraint_conflict"


def test_the_rung_board_lists_hygiene_with_its_choices_before_and_after_it_is_set():
    store, _table = make()
    definitions = core_definitions()
    before = next(agent for agent in rung_board(store, SITE_TENANT, definitions)["agents"] if agent["id"] == "hygiene")
    assert before["rung"] == "off" and before["ceiling"] == "propose" and before["choices"] == ["off", "observe", "propose"]
    set_rung.apply(store, SITE_TENANT, ADMIN, definitions, "hygiene", "propose", reason="first real sweep")
    after = next(agent for agent in rung_board(store, SITE_TENANT, definitions)["agents"] if agent["id"] == "hygiene")
    assert after["rung"] == "propose"
