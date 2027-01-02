from papyrus_content import procedure_runner as pr

WAKE = {"appsyncEndpoint": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql", "procedureKey": "operations_hygiene",
        "wakeKey": "hygiene|site|2026-12-26T11:00:00Z|scheduled", "input": {}, "trigger": {"kind": "schedule"}}


def test_the_sites_deploy_app_and_branch_reach_the_run_and_nothing_inherited_does(monkeypatch):
    monkeypatch.setenv("PAPYRUS_CMS_AMPLIFY_APP_ID", "runner-own")
    environment = pr.child_environment(pr.validate_request({**WAKE, "deployApp": "d2xke8ygmrzqpp", "deployBranch": "main"}), None)
    assert (environment["PAPYRUS_CMS_AMPLIFY_APP_ID"], environment["PAPYRUS_CMS_BRANCH"]) == ("d2xke8ygmrzqpp", "main")
    assert "PAPYRUS_CMS_AMPLIFY_APP_ID" not in pr.child_environment(pr.validate_request(WAKE), None)


def test_a_wake_for_a_site_with_no_tenant_names_its_policy_owner_and_the_policy_is_found_under_it():
    request = pr.validate_request({**WAKE, "policyOwner": "anth-us", "siteBucket": "anth-us-bucket"})
    assert request["tenantId"] is None and request["policyOwner"] == "anth-us"
    assert pr.policy_owner_of(request) == "anth-us"
    assert not isinstance(pr.policy_for(request, client=None, s3=lambda: object()), pr.UnlocatedPolicy)
    assert "PAPYRUS_TENANT_ID" not in pr.child_environment(request, None)


def test_a_policy_owner_beside_a_tenant_is_refused():
    import pytest

    with pytest.raises(pr.ProcedureNotRunnable, match="policyOwner"):
        pr.validate_request({**WAKE, "tenantId": "anth-us", "policyOwner": "anth-us"})


def test_a_wake_with_no_tenant_and_no_owner_still_has_no_located_policy():
    assert isinstance(pr.policy_for(pr.validate_request({**WAKE, "siteBucket": "anth-us-bucket"}), client=None, s3=lambda: object()), pr.UnlocatedPolicy)
