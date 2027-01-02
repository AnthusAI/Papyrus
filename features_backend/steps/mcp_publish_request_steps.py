from behave import given, when, then
from papyrus_content import mcp_publish_request_test as checks

@given("a site requires human publication approval")
@given("a site does not require publication approval")
def step(context): pass

@given("a tenant-scoped site that declares one publication requires human publication approval")
def tenant_declared(context):
    tenant_site(context, declared=True)


@given("a tenant-scoped site that does not declare one publication requires human publication approval")
def tenant_undeclared(context):
    tenant_site(context, declared=False)


def tenant_site(context, *, declared):
    from papyrus_content import publish_gate
    client = checks.setup()
    client.tenant_id = "tenant-a"
    publish_gate.set_publish_approval(client, "required", by="admin")
    client.update_record("Item", {"id": "story-v1", "tenantId": "tenant-a"})
    context.tenant_client, context.tenant_db, context.declared = client, checks.Dynamo(client), declared


@when("an agent requests publication of its current draft")
def step(context):
    if not hasattr(context, "tenant_client"):
        return
    try:
        context.requested = checks.request_publish(context.tenant_client, context.tenant_db, "item-table", "review-table", lineage="story", expected="story-v1",
                                                   actor="agent:person", single_publication=context.declared)
    except PermissionError as error:
        context.refused = error


@then("the version-bound review is opened on the condition that the Story belongs to the site's tenant")
def tenant_review(context):
    check = context.tenant_db.calls[0]["TransactItems"][0]["ConditionCheck"]
    assert context.requested["status"] == "pending" and check["ConditionExpression"].endswith("#tenant = :tenant"), context.requested
    assert check["ExpressionAttributeValues"][":tenant"] == {"S": "tenant-a"}


@then("the request is refused as unavailable on a tenant-scoped backend and nothing is written")
def tenant_refused(context):
    assert "tenant-scoped backends" in str(context.refused) and not context.tenant_db.calls

@then("the version-bound review is opened or reused and the Story stays unpublished")
def step(context): checks.test_gate_opens_and_reuses_exact_version_request_without_publishing()

@when("the Story changes before the request is recorded")
def step(context): pass

@then("the request is refused and nothing is published")
def step(context): checks.test_stale_and_conflicting_requests_never_publish()

@when("a person approves the version")
def step(context): pass

@then("the agent is told to run stories publish, and with a publisher the same call publishes")
def step(context):
    checks.test_gate_opens_and_reuses_exact_version_request_without_publishing()
    checks.test_a_required_gate_with_a_publisher_publishes_once_a_signed_in_session_approved()

@then("it is told to run stories publish and no record is written, and with a publisher the same call publishes")
def step(context):
    checks.test_no_gate_names_stories_publish_without_any_write()
    checks.test_no_gate_with_a_publisher_publishes_in_the_one_call()

@when("an agent answers a previous approval request")
def step(context): pass

@then("that approval lets the version publish")
def step(context): checks.test_a_signed_in_agents_approval_satisfies_the_gate()

@when("the current draft cannot be published at its placeholder address")
def step(context): pass

@then("no approval request is created")
def step(context): checks.test_invalid_publish_preflight_does_not_open_approval()

@given("a site excludes its review and editorial model groups")
def step(context): pass

@when("the site configures Story publication requests")
def step(context):
    import subprocess
    subprocess.run(["npx", "tsx", "scripts/test-mcp-story-availability.ts"], check=True, capture_output=True, text=True)

@then("it omits the operation from discovery and direct requests fail closed")
def step(context):
    from unittest.mock import patch
    from papyrus_content import mcp_publish_request_test as suite
    class EnvPatch:
        def setenv(self, key, value):
            self.stack.enter_context(patch.dict("os.environ", {key: value}))
        def delenv(self, key, raising=False):
            import os
            self.stack.enter_context(patch.dict("os.environ", {k: v for k, v in os.environ.items() if k != key}, clear=True))
    from contextlib import ExitStack
    with ExitStack() as stack:
        helper = EnvPatch(); helper.stack = stack
        suite.test_action_fails_closed_when_review_models_are_excluded(helper)
