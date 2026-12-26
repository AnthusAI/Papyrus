from __future__ import annotations

import json

from papyrus_content.agent_definitions import cli

ENDPOINT = "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql"


def test_a_deploy_that_does_not_name_the_endpoint_gets_it_from_the_sites_own_outputs_file(tmp_path, monkeypatch):
    (tmp_path / "amplify_outputs.json").write_text(json.dumps({"data": {"url": ENDPOINT}}), encoding="utf-8")
    monkeypatch.setenv("PAPYRUS_SITE_ROOT", str(tmp_path))
    monkeypatch.delenv("PAPYRUS_GRAPHQL_ENDPOINT", raising=False)

    assert cli._site_endpoint({}) == ENDPOINT
    assert cli._deploy_site("shipped", {})["appsyncEndpoint"] == ENDPOINT


def test_the_endpoint_the_deploy_names_is_the_one_used():
    assert cli._site_endpoint({"PAPYRUS_GRAPHQL_ENDPOINT": " https://named.example/graphql "}) == "https://named.example/graphql"
