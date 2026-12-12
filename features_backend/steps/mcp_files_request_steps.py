"""Steps for features_backend/mcp/mcp-files-request.feature. The connection steps are those of mcp-unified-tools.feature; the result steps are those of mcp-views.feature."""
import json

from behave import given, then, when

from features_backend.fixtures.tool_session import connection_arguments
from papyrus_content.command_runner import StaffReads


@then('the answer names the Story "{story}", the image type "{image_type}" and the purpose "{purpose}"')
def names_the_story(context, story, image_type, purpose):
    assert context.answer["ok"] is True, context.answer
    assert context.answer["result"]["upload"] == {"story": story, "imageType": image_type, "purpose": purpose}, context.answer
    assert context.answer["result"]["accept"] == ["image"]


@then('the answer names the Reference "{reference}", the image type "{image_type}" and the purpose "{purpose}"')
def names_the_reference(context, reference, image_type, purpose):
    assert context.answer["result"]["upload"] == {"reference": reference, "imageType": image_type, "purpose": purpose}, context.answer


@given("the site would record any upload slot that is asked for")
def record_slots(context):
    context.slots = []
    original = StaffReads.image_create_upload
    StaffReads.image_create_upload = lambda self, principal, **arguments: context.slots.append(arguments) or {}
    context.add_cleanup(lambda: setattr(StaffReads, "image_create_upload", original))


@then("no upload slot was taken")
def no_slot(context):
    assert context.slots == [], context.slots


@then('the text result holds the line "{line}"')
def text_has_line(context, line):
    assert line in context.result["content"][0]["text"], context.result["content"][0]["text"]


@then('the answer refuses with "{words}"')
def refuses_with(context, words):
    assert context.result["isError"] and context.answer["ok"] is False, context.answer
    assert words in context.answer["error"]["message"], context.answer


@when('a reader runs "{command}" on {tool}')
def reader_runs(context, command, tool):
    context.result = context.handler.handler({"operation": "call", "principal": {"kind": "reader", "siteSubject": "ss1_" + "a" * 43}, "name": tool,
                                              "arguments": connection_arguments({"command": command})}, None)


@then("the reader is refused and nothing is answered")
def reader_refused(context):
    assert context.result["isError"], context.result
    assert "upload" not in json.dumps(context.result) and "files request" not in json.dumps(context.result.get("structuredContent", {}).get("result", {}))
