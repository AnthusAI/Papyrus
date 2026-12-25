from features_backend.fixtures.tool_session import connection_arguments
import json
import os

from behave import given, then, when

from papyrus_content.command_runner import StaffReads



def private_handler():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"
    spec = importlib.util.spec_from_file_location("papyrus_mcp_handler_unified", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EDITOR = {"kind": "staff", "subject": "editor", "idToken": "token"}
ENVIRONMENT = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT",
               "PAPYRUS_SITE_HOST", "PAPYRUS_SITE_ID", "PAPYRUS_MCP_STORY_DRAFT_ENABLED", "PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED")


def connect(context, **environment):
    saved = {key: os.environ.get(key) for key in ENVIRONMENT}
    missing = object()   # a handler the adapter only inherits is removed again, not left behind as a stand-in
    originals = {name: StaffReads.__dict__.get(name, missing) for name in ("reference_approve", "reference_reject", "story_save_revision", "story_get")}

    def restore():
        for key, value in saved.items():
            os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
        for name, function in originals.items():
            if function is missing:
                delattr(StaffReads, name)
            else:
                setattr(StaffReads, name, function)

    context.add_cleanup(restore)
    for key in ENVIRONMENT:
        os.environ.pop(key, None)
    os.environ.update({"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", "PAPYRUS_SITE_HOST": "news.example", "PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true", "PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED": "true", **environment})
    context.handler = private_handler()
    context.calls = []
    for name in ("reference_approve", "reference_reject", "story_save_revision", "story_get"):
        setattr(StaffReads, name, lambda self, principal, _name=name, **arguments: context.calls.append((_name, arguments)) or {"handled": _name})


def call(context, tool, **arguments):
    context.result = context.handler.handler({"operation": "call", "principal": EDITOR, "name": tool, "arguments": connection_arguments(arguments)}, None)
    context.answer = context.result["structuredContent"]


def error(context):
    assert context.result["isError"] and context.answer["ok"] is False, context.answer
    return context.answer["error"]


@given("an editor connected to a site with MCP")
def site_with(context):
    connect(context, PAPYRUS_MCP_REFERENCE_SINGLE_TENANT="true")


@given("an editor connected to a tenant-scoped site without a single-publication declaration")
def site_tenant(context):
    connect(context, PAPYRUS_TENANT_ID="account-one")


@when("the editor lists the tools the site offers")
def list_tools(context):
    context.result = context.handler.handler({"operation": "list", "principal": EDITOR}, None)
    context.tools = {tool["name"]: tool for tool in context.result["tools"]}


@then("the only tools are papyrus and papyrus_write")
def only_two_tools(context):
    assert set(context.tools) == {"papyrus", "papyrus_write"}, set(context.tools)


@then('asking for the old tool "{name}" by name is refused')
def old_tool_refused(context, name):
    call(context, name, lineageId="story-1")
    assert context.result["isError"] and context.answer["code"] == "forbidden" and "papyrus and papyrus_write" in context.answer["message"], context.answer


@then("papyrus is annotated read-only and papyrus_write is annotated as changing data")
def annotations(context):
    assert context.tools["papyrus"]["annotations"]["readOnlyHint"] is True
    assert context.tools["papyrus_write"]["annotations"]["readOnlyHint"] is False
    assert context.tools["papyrus_write"]["annotations"]["destructiveHint"] is True


@when('the editor runs "{command}" on {tool}')
def run_command(context, command, tool):
    call(context, tool, command=command)


@then("the answer lists the groups under newsroom job headings")
def groups_by_job(context):
    text = context.answer["result"]["text"]
    assert text.index("Daily & Discovery") < text.index("Editorial & Visuals") < text.index("Automation") < text.index("System & Navigation")
    assert "  stories " in text and "  guide " in text


@then("it ends by pointing to the group help and the first guide")
def ends_with_next(context):
    lines = context.answer["result"]["text"].splitlines()
    assert lines[lines.index("Next: papyrus <group> --help") + 1] == "New here: papyrus guide getting-started", lines[-4:]


@then("the answer lists the Story commands under their workflow stages tagged read or write")
def stage_help(context):
    text = context.answer["result"]["text"]
    assert text.index("Discover") < text.index("Write & Edit") < text.index("Checklist & Links") < text.index("Publish & Lifecycle")
    assert "show <id>  [read]" in text and "save-revision <id>  [write]" in text


@then("the answer shows the usage line, the required note, an example and that it runs on papyrus_write")
def verb_help(context):
    text = context.answer["result"]["text"]
    assert text.splitlines()[0] == "papyrus references reject <id> --version-id VALUE --revision VALUE --note VALUE [--reason-code duplicate|low_quality|other|out_of_scope|policy_exclusion|provenance|unavailable] [--on-instruction-of VALUE] [--quote VALUE]"
    assert "--note  text, required" in text and "papyrus references reject ref-123" in text and "Run with papyrus_write" in text


@then("the answer is the Markdown of that guide")
def guide_markdown(context):
    assert context.answer["result"]["topic"] == "curate-references" and context.answer["result"]["text"].startswith("# Curate References")


@then('the answer is the error "{code}" naming {tool}')
def wrong_tool(context, code, tool):
    assert error(context)["code"] == code and f"Run it with {tool}." in error(context)["message"]


@then('the answer is the error "unknown_command" suggesting "{word}" with the usage of the stories group')
def suggestion(context, word):
    failure = error(context)
    assert failure["code"] == "unknown_command" and f"Did you mean '{word}'?" in failure["message"] and failure["usage"].startswith("papyrus stories <")


@then("nothing was run")
def nothing_ran(context):
    assert context.calls == []


@then('the answer is the error "missing_argument" for "{flag}" with the usage line of references approve')
def missing(context, flag):
    failure = error(context)
    assert failure["code"] == "missing_argument" and failure["message"] == f"Missing {flag}."
    assert failure["usage"] == "papyrus references approve <id> --version-id VALUE --revision VALUE [--note VALUE] [--reason-code duplicate|low_quality|other|out_of_scope|policy_exclusion|provenance|unavailable] [--on-instruction-of VALUE] [--quote VALUE]"


@when("the editor saves a revision whose command line holds shell syntax and whose body holds the Markdown")
def save_with_body(context):
    call(context, "papyrus_write", command="stories save-revision story-1 --version-id v1 --reason '$(touch /tmp/x); `id`'", body="# Headline\n\nText; $(not run)")


@then("the Story handler receives the Markdown as its body and the shell syntax as plain text")
def body_received(context):
    assert context.answer["ok"] is True
    assert context.calls == [("story_save_revision", {"lineageId": "story-1", "expectedCurrentVersionId": "v1", "reason": "$(touch /tmp/x); `id`", "body": "# Headline\n\nText; $(not run)"})]


@when("the editor approves one Reference and rejects another on papyrus_write")
def approve_and_reject(context):
    call(context, "papyrus_write", command="references approve ref-1 --version-id v1 --revision r1")
    call(context, "papyrus_write", argv=["references", "reject", "ref-2", "--version-id", "v2", "--revision", "r2", "--note", "Off topic"])


@then("the decision handler receives accept for the first and reject for the second")
def decisions(context):
    assert [(name, arguments["lineageId"], arguments["decision"]) for name, arguments in context.calls] == [("reference_approve", "ref-1", "accept"), ("reference_reject", "ref-2", "reject")]


@then('the answer is the error "unavailable"')
def unavailable(context):
    assert error(context)["code"] == "unavailable"


@then("the help of the site does not list the references group")
def help_hides_references(context):
    call(context, "papyrus", command="help")
    assert "references" not in context.answer["result"]["text"] and "stories" in context.answer["result"]["text"]


@when("the editor approves a Reference whose revision has changed")
def stale(context):

    def conflict(self, principal, **arguments):
        raise context.handler.GraphQLRequestError("stale_revision: changed")

    StaffReads.reference_approve = conflict
    call(context, "papyrus_write", command="references approve ref-1 --version-id old --revision old")


@then('the answer is the error "stale_revision" with the usage line of references approve')
def stale_answer(context):
    failure = error(context)
    assert failure["code"] == "stale_revision" and failure["usage"].startswith("papyrus references approve <id> --version-id VALUE --revision VALUE")
    json.dumps(context.result)


@then('the answer is the error "unknown_site"')
def unknown_site(context):
    assert error(context)["code"] == "unknown_site"


@then('the result names the view "story" and carries the commands the view may offer, in the site\'s words')
def story_view_commands(context):
    assert context.result["_meta"]["papyrus"]["view"] == "story"
    offered = context.result["_meta"]["papyrus"]["availableCommands"]
    assert {"stories show", "stories procedure show", "references approve", "references reject", "references set-rating", "reviews answer"} <= set(offered), offered


@then("a result that is not a Story or a Reference carries none")
def no_view_commands(context):
    call(context, "papyrus", command="help")
    assert "_meta" not in context.result


@then("the view commands include no Reference or review command")
def tenant_view_commands(context):
    offered = context.result["_meta"]["papyrus"]["availableCommands"]
    assert "stories show" in offered and not [words for words in offered if words.startswith(("references ", "reviews "))], offered
