from unittest import mock

import pytest

from papyrus_content import agent_context
from papyrus_content.agent_policy import RunDecision

DEFINITION = {"id": "announce", "template": {"mustNever": ["Send a message"]}, "instructions": ["Name the Story first"]}


def test_a_stored_document_that_names_a_base_field_stops_the_run_before_it_starts():
    stored = {"document": {"additions": {"announce": ["Be brief"]}, "mustNever": []}, "source": "site", "reference": {"slug": "s", "versionNumber": 1, "contentHash": "sha256:x"}}
    pack = {"contextHash": "h", "editorialContextHash": "e", "system": "", "user": "", "layers": []}
    with mock.patch("papyrus_content.newsroom_context_pack.build_context_pack", return_value=pack), mock.patch("papyrus_content.guidelines.site_rules.read_rule", return_value=stored), \
            mock.patch("papyrus_content.newsroom_context_pack.guidelines_store", return_value=None):
        with pytest.raises(agent_context.ContextUnreadable, match="mustNever") as refusal:
            agent_context.load(object(), DEFINITION, section_id=None)
    assert refusal.value.code == "base_rule_removed"


def test_the_base_rules_are_the_must_never_lines_then_the_definitions_instructions():
    assert agent_context._base_rules(DEFINITION) == ["- Never: Send a message", "- Name the Story first"]


def test_a_run_with_no_registered_definition_has_no_context():
    with pytest.raises(agent_context.ContextUnreadable, match="no registered agent definition"):
        agent_context.load_for_run(object(), {"trigger": {}}, RunDecision(True, "x", "observe", 1))


@pytest.mark.parametrize("output, expected", [(None, {"context": {"a": 1}}), ({"title": "x"}, {"title": "x", "context": {"a": 1}}), ("text", {"result": "text", "context": {"a": 1}})])
def test_the_record_is_added_to_whatever_the_run_returned(output, expected):
    class Loaded:
        @staticmethod
        def record():
            return {"a": 1}
    assert agent_context.with_record(output, Loaded) == expected
    assert agent_context.with_record(output, None) == output
