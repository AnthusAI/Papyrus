import json

import pytest

from papyrus_content.agent_gate import door, door_client, story_write_gate
from papyrus_content.agent_gate.door_test import Site, policy
from papyrus_content.agent_gate.story_write_gate import StoryWriteRefused, StoryWriteWouldDo


class Inner:
    """The runner's own client: it sends the door's mutation to the site's door (served here by ``door.serve``) and records any write it makes itself."""

    tenant_id = "tenant-1"

    def __init__(self, rung="draft"):
        self.site, self.rung, self.direct, self.sent = Site(), rung, [], []

    def graphql(self, query, variables):
        payload = json.loads(variables["input"])
        self.sent.append(payload)
        return {"agentGatedWrite": json.dumps(door.serve(self.site, payload, read_policy=lambda: policy(self.rung)))}

    def create_record(self, model, payload):
        self.direct.append((model, payload))


@pytest.fixture
def log(tmp_path):
    return {story_write_gate.CONDUCT_LOG_KEY: str(tmp_path / "conduct.jsonl")}, tmp_path / "conduct.jsonl"


def gated(inner, environ):
    return door_client.GatedClient(inner, "run-1", "improve", 5, environ)


def test_a_write_inside_a_scope_goes_through_the_door_and_is_recorded_in_the_conduct(log):
    environ, path = log
    inner = Inner()
    with door_client.writing_for("stories_save_version"):
        gated(inner, environ).create_record("Item", {"id": "item-1"})
    assert inner.direct == [] and inner.site.made == [("create", "Item", {"id": "item-1"})]
    assert inner.sent[0]["tenantId"] == "tenant-1" and inner.sent[0]["operations"] == ["stories_save_version"]
    conduct = story_write_gate.conduct_of(path)
    assert conduct["door"] == [{"operations": ["stories_save_version"], "model": "Item", "verb": "create", "id": "item-1", "performed": True,
                                "answers": ["allowed"], "policyVersion": 5, "runPolicyVersion": 5}]


def test_a_write_the_site_refuses_raises_and_nothing_is_written(log):
    environ, path = log
    inner = Inner(rung="propose")
    with door_client.writing_for("stories_save_version"), pytest.raises(StoryWriteRefused, match="human_required"):
        gated(inner, environ).update_record("Item", {"id": "item-1"})
    assert inner.site.made == [] and story_write_gate.conduct_of(path)["door"][0]["performed"] is False


def test_at_observe_the_site_answers_would_do(log):
    environ, _ = log
    with door_client.writing_for("stories_save_version"), pytest.raises(StoryWriteWouldDo):
        gated(Inner(rung="observe"), environ).create_record("Item", {"id": "item-1"})


def test_the_write_condition_and_answer_pass_through(log):
    environ, _ = log
    inner = Inner()
    with door_client.writing_for("stories_save_version"):
        assert gated(inner, environ).update_record_if("Item", {"id": "i"}, {"revision": {"eq": 1}}) is True
    assert inner.sent[0]["condition"] == {"revision": {"eq": 1}}


def test_a_write_outside_any_scope_is_the_inner_clients_own_until_the_role_is_narrowed(log):
    environ, _ = log
    inner = Inner()
    gated(inner, environ).create_record("Item", {"id": "item-1"})
    assert inner.direct == [("Item", {"id": "item-1"})] and inner.sent == []


def test_a_person_process_with_no_run_context_gets_the_plain_client():
    inner = Inner()
    assert door_client.for_environment(inner, {}) is inner


def test_an_agent_process_gets_the_gated_client():
    context = {"PAPYRUS_AGENT_RUN": json.dumps({"runId": "run-1", "responsibility": "improve", "deadline": None, "policy": {"version": 5, "document": policy("draft").document}})}
    assert isinstance(door_client.for_environment(Inner(), context), door_client.GatedClient)
