from behave import given, when, then
from papyrus_content.mcp_story_atomic_test import test_two_same_version_saves_have_one_winner, test_conflicting_new_id_is_not_overwritten
from features_backend.fixtures.tool_session import call_tool
from papyrus_content.command_runner import Principal, StaffReads, ToolForbidden
from papyrus_content.mcp_tools import list_tools


@given("a Story has a single current version")
def step(context):
    pass

@when("two drafts are saved against that same expected version")
def step(context):
    test_two_same_version_saves_have_one_winner()

@then("only one becomes the new current version")
@then("the other is refused without changing the Story")
def step(context):
    pass

@when("another write claims the planned new version ID")
def step(context):
    test_conflicting_new_id_is_not_overwritten()

@then("the draft is refused without changing the Story")
def step(context):
    pass

@given("the site has a gate-aware publish operation")
def step(context):
    class Spy(StaffReads):
        calls = []

        def story_publish(self, principal, **arguments):
            Spy.calls.append(arguments)
            raise ToolForbidden("A person must approve this Story before it is published.")

    Spy.calls = []
    context.staff = Spy(object())
    context.staff.site_names = frozenset({"site"})

@when("an agent discovers the site's tools")
def step(context):
    context.agent = Principal(kind="staff", subject="person", is_agent=True)
    context.tools = {tool["name"]: tool for tool in list_tools(context.agent, staff=context.staff)}

@then("publishing on papyrus is refused as a write")
def step(context):
    answer = call_tool(context.agent, "papyrus", {"argv": ["stories", "publish", "story-1", "--version-id", "story-1-v1"]}, staff=context.staff)
    assert answer["ok"] is False and answer["error"]["code"] == "wrong_tool" and "papyrus_write" in answer["error"]["message"], answer
    assert context.staff.calls == []

@then("publishing on papyrus_write reaches the site's publish operation and the site's refusal is passed on")
def step(context):
    try:
        call_tool(context.agent, "papyrus_write", {"argv": ["stories", "publish", "story-1", "--version-id", "story-1-v1"]}, staff=context.staff)
    except ToolForbidden as error:
        assert "approve" in str(error)
    else:
        raise AssertionError("the site's refusal was swallowed")
    assert context.staff.calls == [{"lineageId": "story-1", "expectedCurrentVersionId": "story-1-v1"}]

@when("the site's draft operation checks the current version in its transaction")
def step(context):
    from papyrus_content.mcp_story_transaction_test import test_atomic_request_binds_current_lineage_revision_tenant_and_new_id
    test_atomic_request_binds_current_lineage_revision_tenant_and_new_id()

@then("the transaction checks the tenant and revision and refuses an existing new ID")
def step(context):
    from papyrus_content.mcp_story_transaction_test import test_transaction_collision_is_reported_as_stale
    test_transaction_collision_is_reported_as_stale()

@when("an agent tries to save a draft containing an image")
def step(context):
    from papyrus_content.mcp_story_transaction_test import test_images_are_refused_before_transaction
    test_images_are_refused_before_transaction()

@then("no Story transaction is sent")
def step(context):
    pass
