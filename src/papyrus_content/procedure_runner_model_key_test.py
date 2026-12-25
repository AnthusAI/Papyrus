import pytest

from papyrus_content import procedure_runner as pr

PAID_WAKE_WITH_NO_MODEL_KEY = {"appsyncEndpoint": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql", "procedureKey": "story.fact_check",
                               "wakeKey": "fact-check|story-1|story-1-v2|version_created", "input": {}, "trigger": {"kind": "event", "paid": True}}


def test_a_paid_agents_wake_with_no_model_key_name_is_refused_with_the_setting_to_set():
    with pytest.raises(pr.ProcedureNotRunnable, match="agents.openAiKeyParameter"):
        pr.validate_request(dict(PAID_WAKE_WITH_NO_MODEL_KEY))


def test_a_paid_agents_wake_that_names_its_key_and_a_free_wake_with_none_are_runnable():
    assert pr.validate_request({**PAID_WAKE_WITH_NO_MODEL_KEY, "openaiKeyParameter": "/amplify/shared/app/OPENAI_API_KEY"})["openaiKeyParameter"]
    assert pr.validate_request({**PAID_WAKE_WITH_NO_MODEL_KEY, "trigger": {"kind": "event", "paid": False}})["openaiKeyParameter"] is None
