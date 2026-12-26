from __future__ import annotations

import re
from pathlib import Path

import pytest

from papyrus_content.agent_gate import ALLOWED, HUMAN_REQUIRED, decide
from papyrus_content.agent_gate.gate import WOULD_DO
from papyrus_content.agent_policy import PolicyState
from papyrus_content.images.operations import operation

ASSEMBLER_DEFINITION = Path(__file__).resolve().parents[1] / "agent_definitions" / "core" / "assembler.yaml"
ASSEMBLY = "announcements_assemble_issue"
WHAT_ONLY_A_PERSON_OR_A_HIGHER_RUNG_DOES = ("announcements_issue_approve", "announcements_delivery_review_set", "announcements_unlock", "announcements_release", "announcements_deliver")


def newsletter_at(rung):
    return PolicyState(12, {"schemaVersion": 1, "site": {}, "agents": {"newsletter": {"rung": rung}}})


def test_the_table_asks_for_the_rung_the_assemblers_definition_says_its_writes_are_made_from():
    written = ASSEMBLER_DEFINITION.read_text(encoding="utf-8")
    rungs_it_names = set(re.findall(r"from the rung (\w+) up", written))

    assert rungs_it_names == {operation(ASSEMBLY).agent_rung}


def test_a_newsletter_agent_at_draft_may_assemble_an_issue_and_below_that_only_says_what_it_would_do():
    assert decide(newsletter_at("draft"), "agent", ASSEMBLY, "newsletter").answer == ALLOWED
    assert decide(newsletter_at("observe"), "agent", ASSEMBLY, "newsletter").answer == WOULD_DO
    assert decide(newsletter_at("propose"), "agent", ASSEMBLY, "newsletter").answer == HUMAN_REQUIRED


@pytest.mark.parametrize("operation_name", WHAT_ONLY_A_PERSON_OR_A_HIGHER_RUNG_DOES)
def test_a_newsletter_agent_at_draft_still_cannot_approve_unlock_release_or_hand_over_an_issue(operation_name):
    assert decide(newsletter_at("draft"), "agent", operation_name, "newsletter").answer == HUMAN_REQUIRED


def test_the_person_run_fill_of_an_issue_and_the_assemblers_wake_ask_the_same_rung():
    assert operation("announcements_lists_assemble").agent_rung == operation(ASSEMBLY).agent_rung

