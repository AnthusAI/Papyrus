import pytest

from papyrus_content.agent_gate import door
from papyrus_content.agent_policy import PolicyState


def policy(rung, version=5, **entry):
    return PolicyState(version, {"schemaVersion": 1, "site": {}, "agents": {"improve": {"rung": rung, **entry}}})


class Site:
    """The site function's own client: a run record and the writes it is asked to make."""

    def __init__(self, responsibility="improve", policy_version=5):
        self.run = {"id": "run-1", "responsibility": responsibility, "policyVersion": policy_version}
        self.made = []

    def get_record_with_fields(self, model, record_id, fields):
        return self.run if model == "ProcedureRun" and record_id == "run-1" else None

    def create_record(self, model, payload):
        self.made.append(("create", model, payload))

    def update_record(self, model, payload):
        self.made.append(("update", model, payload))

    def update_record_if(self, model, payload, condition):
        self.made.append(("update_if", model, payload, condition))
        return True

    def delete_record(self, model, record_id):
        self.made.append(("delete", model, record_id))


def request(**changes):
    return {"runId": "run-1", "responsibility": "improve", "runPolicyVersion": 5, "operations": ["stories_save_version"], "model": "Item", "verb": "create",
            "input": {"id": "item-1", "title": "words that must not be kept"}, **changes}


def serve(site, rung="draft", live_version=5, **changes):
    return door.serve(site, request(**changes), read_policy=lambda: policy(rung, live_version))


def test_an_allowed_write_is_made_with_the_sites_own_client_and_answered():
    site = Site()
    answer = serve(site)
    assert answer["performed"] and answer["write"] == {"model": "Item", "verb": "create", "id": "item-1", "applied": True}
    assert site.made == [("create", "Item", {"id": "item-1", "title": "words that must not be kept"})]
    assert [entry["answer"] for entry in answer["answers"]] == ["allowed"]


@pytest.mark.parametrize("rung, word", [("observe", "would_do"), ("propose", "human_required")])
def test_a_write_the_rung_does_not_allow_is_not_made_and_the_answer_says_why(rung, word):
    site = Site()
    answer = serve(site, rung=rung, operations=["stories_save_version"])
    assert answer["ok"] and not answer["performed"] and site.made == []
    assert answer["answers"][0]["answer"] == word


def test_every_named_operation_must_be_allowed():
    site = Site()
    answer = serve(site, rung="draft", operations=["stories_save_version", "references_section_assign"])
    assert not answer["performed"] and site.made == []
    assert [entry["answer"] for entry in answer["answers"]][0] == "allowed"


def test_the_live_policy_decides_and_both_versions_are_recorded():
    site = Site()
    answer = serve(site, rung="off", live_version=9)
    assert not answer["performed"] and site.made == []
    assert answer["policyVersion"] == 9 and answer["runPolicyVersion"] == 5


def test_a_paused_agent_writes_nothing():
    site = Site()
    answer = door.serve(site, request(), read_policy=lambda: policy("draft", paused=True, pausedReason="checking a bad run"))
    assert not answer["performed"] and answer["answers"][0]["answer"] == "blocked" and site.made == []


def test_the_responsibility_is_the_one_the_run_was_recorded_for():
    site = Site(responsibility="announce")
    answer = serve(site)
    assert answer["ok"] is False and answer["error"] == "responsibility_mismatch" and site.made == []


def test_a_run_the_site_does_not_have_writes_nothing():
    assert serve(Site(), runId="run-404")["error"] == "unknown_run"


def test_a_run_decided_under_another_policy_version_than_it_says_is_refused():
    assert serve(Site(policy_version=4))["error"] == "policy_version_mismatch"


@pytest.mark.parametrize("model", ["SiteDocument", "SiteDocumentVersion"])
def test_the_agent_policy_is_never_written_at_any_rung(model):
    site = Site()
    answer = serve(site, rung="publish_auto", model=model)
    assert answer["error"] == "protected_model" and site.made == []


def test_an_unknown_model_or_verb_is_refused():
    assert serve(Site(), model="NoSuchModel")["error"] == "unknown_model"
    assert serve(Site(), verb="drop")["error"] == "invalid_request"
    assert serve(Site(), verb="update_if")["error"] == "invalid_request"


def test_a_conditional_update_says_whether_it_applied():
    site = Site()
    answer = serve(site, verb="update_if", model="ReviewRequest", input={"id": "r"}, condition={"revision": {"eq": 1}})
    assert answer["write"]["applied"] is True and site.made[0][0] == "update_if"
