from papyrus_content import procedure_runner as pr

WAKE = {"appsyncEndpoint": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql", "procedureKey": "operations_hygiene",
        "wakeKey": "hygiene|site|2026-12-26T11:00:00Z|scheduled", "input": {}, "trigger": {"kind": "schedule"}}


def test_the_sites_deploy_app_and_branch_reach_the_run_and_nothing_inherited_does(monkeypatch):
    monkeypatch.setenv("PAPYRUS_CMS_AMPLIFY_APP_ID", "runner-own")
    environment = pr.child_environment(pr.validate_request({**WAKE, "deployApp": "d2xke8ygmrzqpp", "deployBranch": "main"}), None)
    assert (environment["PAPYRUS_CMS_AMPLIFY_APP_ID"], environment["PAPYRUS_CMS_BRANCH"]) == ("d2xke8ygmrzqpp", "main")
    assert "PAPYRUS_CMS_AMPLIFY_APP_ID" not in pr.child_environment(pr.validate_request(WAKE), None)
