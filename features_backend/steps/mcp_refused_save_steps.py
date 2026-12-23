"""Steps for "Text the site refuses is an error" in features_backend/mcp/mcp-story-version-safety.feature. The connection is the one of mcp-unified-tools.feature."""
import json

from behave import given, then, when

from features_backend.fixtures.tool_session import connection_arguments

EDITOR = {"kind": "staff", "subject": "editor", "idToken": "token"}


@given("the site refuses the text because its page would not render, with two problems")
def refuses(context):
    from papyrus_content.command_runner import StaffReads
    from papyrus_content.mcp_story_writes import StaffStoryWrites

    # The connection stands in for the save, and takes its stand-in away again; this scenario needs the real one, over a site that refuses.
    StaffReads.story_save_revision = StaffStoryWrites.story_save_revision
    answer = {"ok": False, "errors": [{"code": "citation-key", "message": "Unknown citation key 'zhou2025'.", "line": 12},
                                      {"code": "markus-validation", "message": "line 16: Unknown directive 'references'.", "line": 16}]}
    context.handler.UserPoolClient.graphql = lambda self, query, variables=None: {"agentSaveStoryDraft": json.dumps(answer)}


@when("the agent saves that text on papyrus_write")
def saves(context):
    command = {"argv": ["stories", "save-revision", "story-1", "--version-id", "story-1-v1", "--reason", "A clearer opening"], "body": "Text [@zhou2025]."}
    context.result = context.handler.handler({"operation": "call", "principal": EDITOR, "name": "papyrus_write", "arguments": connection_arguments(command)}, None)
    context.answer = context.result["structuredContent"]


@then("the tool call is an error that says nothing was saved")
def is_an_error(context):
    assert context.result.get("isError") is True and context.answer["ok"] is False, context.result
    assert context.answer["error"]["message"].startswith("Nothing was saved."), context.answer


@then("it names both problems and the line of each")
def names_both(context):
    message = context.answer["error"]["message"]
    assert "Line 12: Unknown citation key 'zhou2025'." in message and "line 16: Unknown directive 'references'." in message, message
