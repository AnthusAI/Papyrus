"""The engine's own writes after an agent's run are made through the site's gated write door (PPY-eece43); a person's or an ungoverned run's are not."""
from papyrus_content import procedure_runner, story_triggers
from papyrus_content.agent_gate.door_client import GatedClient


def finish(monkeypatch, result):
    seen = []
    monkeypatch.setattr(story_triggers, "finish_stage_run", lambda client, *args, **kwargs: seen.append(client))
    monkeypatch.setattr("papyrus_content.graphql_authoring.PapyrusGraphQLAuthoringClient", lambda: object())
    monkeypatch.setattr("papyrus_content.automations.MonitoringReader", lambda table: None)
    monkeypatch.setattr("papyrus_content.automations.MonitoringWriter", lambda table: None)
    procedure_runner.finish_story_stage_run(object(), {"event": "story.stage_entered"}, result)
    return seen[0]


def test_an_agents_run_finishes_through_the_gated_client_under_the_run_it_was_decided_for(monkeypatch):
    client = finish(monkeypatch, {"runId": "run-1", "responsibility": "improve", "rung": "draft", "policyVersion": 4})
    assert isinstance(client, GatedClient) and (client._run_id, client._responsibility, client._policy_version) == ("run-1", "improve", 4)


def test_a_run_no_responsibility_governs_finishes_with_the_plain_client(monkeypatch):
    assert not isinstance(finish(monkeypatch, {"runId": "run-2"}), GatedClient)
