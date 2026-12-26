"""Steps for features_backend/cli/parity-adapter.feature: the parity adapter with fake clients and fake wrapped functions. No network, login or AWS."""
import json
import sys
import threading
import types

from behave import given, then, when

from papyrus_content import proposals_commands
from papyrus_content.command_runner import InvalidArgument, Principal
from papyrus_content.graphql_authoring import create_authoring_client
from papyrus_content.grammar import readers
from papyrus_content.grammar._wrapped import wrapped
from papyrus_content.parity.adapter import PagingRule, move_wrapped_verb
from papyrus_content.parity.roles import EDITOR, ParityDeclaration

FUNCTIONS = "papyrus_content.parity_adapter_feature_functions"
PERSON = Principal("staff", "ed@example.test")
ROWS = [{"id": "p1", "state": "draft", "kind": "rename", "createdAt": "2026-12-01", "title": "One"},
        {"id": "p2", "state": "editor_review", "kind": "merge", "createdAt": "2026-12-02", "title": "Two"}]


class Client:
    def __init__(self, name, rows=()):
        self.name, self.rows, self.tenant_id = name, list(rows), None

    def graphql(self, query, variables):
        return {"listProposals": {"items": self.rows, "nextToken": None}}


def _functions():
    if FUNCTIONS in sys.modules:
        return sys.modules[FUNCTIONS]
    module = types.ModuleType(FUNCTIONS)

    def who(argv):
        print(f"client={create_authoring_client()[0].name}")

    def copy_file(argv):
        text = open(argv[argv.index("--source") + 1], encoding="utf-8").read()
        open(argv[argv.index("--out") + 1], "w", encoding="utf-8").write(text.upper())

    def paged(argv):
        limit = int(argv[argv.index("--limit") + 1])
        start = int(argv[argv.index("--next-token") + 1]) if "--next-token" in argv else 0
        print(json.dumps({"items": list(range(start, start + limit)), "nextToken": str(start + limit)}))

    def slow(argv):
        threading.Event().wait(1)

    for function in (who, copy_file, paged, slow):
        setattr(module, function.__name__, function)
    sys.modules[FUNCTIONS] = module
    return module


def _verb(name, options):
    _functions()
    return wrapped("fakegroup", name, f"{FUNCTIONS}:{name.replace('-', '_')}", "work", "Summary.", "Help.", lane="cli", writes=False, options=options)


def _hosted(client):
    return types.SimpleNamespace(client=client)


@given('the wrapped command "{words}" is moved onto the caller\'s token')
def step_moved(context, words):
    context.move = move_wrapped_verb(next(verb for verb in readers.VERBS if verb.words == words), ParityDeclaration(least_role=EDITOR))


@when('a person whose site holds two proposals runs it with state "{state}"')
def step_run_list(context, state):
    original = proposals_commands.create_authoring_client
    proposals_commands.create_authoring_client = create_authoring_client
    try:
        context.answer = context.move.handler(_hosted(Client("alice", ROWS)), PERSON, state=state)
    finally:
        proposals_commands.create_authoring_client = original


@then("the answer text is the line the function printed for the draft proposal")
def step_text(context):
    assert context.answer["text"] == "p1\tdraft\trename\t2026-12-01\tOne\n", context.answer


@then("the adapter exit code is {code:d}")
def step_exit(context, code):
    assert context.answer["exitCode"] == code


@given("a wrapped function that prints the name of its client")
def step_who(context):
    context.move = move_wrapped_verb(_verb("who", {}))


@when('the callers "{first}" and "{second}" each run it')
def step_each(context, first, second):
    context.answers = {}

    def call(name):
        context.answers[name] = context.move.handler(_hosted(Client(name)), PERSON)["text"]

    threads = [threading.Thread(target=call, args=(name,)) for name in (first, second)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]


@then("each answer names its own caller")
def step_own(context):
    assert context.answers == {name: f"client={name}\n" for name in context.answers} and len(context.answers) == 2


@given('a wrapped function that declares the flag "{flag}"')
def step_flag(context, flag):
    context.move = move_wrapped_verb(_verb("who", {flag: {"type": "string"}}))


@when('a hosted caller gives "{flag}"')
def step_gives(context, flag):
    context.refusal = None
    try:
        context.move.handler(_hosted(Client("a")), PERSON, **{flag: "x"})
    except InvalidArgument as error:
        context.refusal = str(error)


@then("the call is refused as not available on the hosted tools")
def step_refused(context):
    assert context.refusal and "is not available on the hosted tools" in context.refusal


@given("a wrapped function that upper-cases a source file into an output file")
def step_files(context):
    context.move = move_wrapped_verb(_verb("copy-file", {"source": {"type": "string"}, "out": {"type": "string"}}),
                                     ParityDeclaration(file_inputs={"sourceFile": "source"}, file_outputs={"outFile": "out"}))


@when('a hosted caller gives the body "{text}"')
def step_body(context, text):
    context.answer = context.move.handler(_hosted(Client("a")), PERSON, body=text)


@then('the answer holds the file "{name}" with the text "{text}"')
def step_file_answer(context, name, text):
    assert context.answer[name] == text


@given("a wrapped function that pages by next token")
def step_pages(context):
    options = {"limit": {"type": "integer", "minimum": 1}, "next-token": {"type": "string"}}
    context.move = move_wrapped_verb(_verb("paged", options), paging=PagingRule(batch_size=3))


@when("a hosted caller runs it with a limit of {limit:d}")
def step_limit(context, limit):
    context.answer = context.move.handler(_hosted(Client("a")), PERSON, limit=limit)


@then('the answer holds {count:d} items and a continue token "{token}"')
def step_items(context, count, token):
    assert len(json.loads(context.answer["text"])["items"]) == count and context.answer["continueToken"] == token


@then('the answer says to continue with --after "{token}"')
def step_continue(context, token):
    assert f"continue with --after {token}" in context.answer["message"]


@given("a wrapped function that runs longer than the hosted time limit")
def step_slow(context):
    context.move = move_wrapped_verb(_verb("slow", {}), seconds_on_the_connector=0.05)


@when("a hosted caller runs it")
def step_run_slow(context):
    context.refusal = None
    try:
        context.move.handler(_hosted(Client("a")), PERSON)
    except Exception as error:   # noqa: BLE001
        context.refusal = str(error)


@then("the call is refused as running too long")
def step_too_long(context):
    assert context.refusal and "ran too long" in context.refusal
    threading.Event().wait(1.1)
