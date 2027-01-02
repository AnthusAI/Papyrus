from .monitoring_router import receives, routed_publications, site_routing_state, validate_router_config
import pytest

BASE = {"cyclotron": {"accountId": "123456789012", "bindingRevision": "1", "endpoint": "https://abc.execute-api.us-east-1.amazonaws.com/x", "maxRequestsPerSecond": 1, "pollSeconds": 1,
                      "roleArn": "arn:aws:iam::123456789012:role/r", "runId": "r"}}


def pub(identifier, **more):
    return {"publicationId": identifier, "site": f"{identifier}.example", "appsyncEndpoint": f"https://{identifier}aaaaaaaaaaaa.appsync-api.us-east-1.amazonaws.com/graphql", **more}


def test_a_paused_site_and_a_site_in_dry_run_receive_nothing_and_a_monitor_with_no_receiver_is_off():
    assert receives({}) and not receives({"paused": True}) and not receives({"mode": "dry-run"}) and receives({"mode": "live", "paused": False})
    active, routes = routed_publications([{"publicationId": "a", "paused": True}, {"publicationId": "b"}])
    assert [p["publicationId"] for p in active] == ["b"] and routes
    both, routes = routed_publications([{"publicationId": "a", "paused": True}, {"publicationId": "b", "mode": "dry-run"}])
    assert len(both) == 2 and not routes


def test_the_router_config_leaves_a_paused_site_out_and_switches_off_when_every_site_is_paused():
    config = validate_router_config({"mode": "dry-run", "decisions": "direct", "publications": [pub("alpha", paused=True), pub("beta")], "rule": {"all": []}} if False else {"mode": "dry-run", "decisions": "hold", "publications": [pub("alpha", paused=True), pub("beta")]})
    assert [p["publicationId"] for p in config["publications"]] == ["beta"] and config["enabled"] is True
    off = validate_router_config({"mode": "dry-run", "decisions": "hold", "publications": [pub("alpha", paused=True)]})
    assert off["enabled"] is False and [p["publicationId"] for p in off["publications"]] == ["alpha"]


def test_a_site_switch_that_is_not_a_switch_is_refused():
    with pytest.raises(ValueError, match="paused must be true or false"):
        site_routing_state("alpha", {"paused": "yes"})
    with pytest.raises(ValueError, match="mode must be dry-run or live"):
        site_routing_state("alpha", {"mode": "maybe"})
