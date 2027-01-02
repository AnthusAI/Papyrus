"""Steps for features_backend/cli/cli-references-knowledge-editorial-operator-verbs.feature. The typing, exit code, error, help and stage steps are those of
cli-grammar-front-end.feature and cli-visuals-system-grammar.feature; the signed-in concept steps are those of cli-concepts-signed-in.feature. No network, login or AWS."""
from __future__ import annotations

from features_backend.fixtures.tool_session import call_tool as configured_tool
import importlib
import json
import shlex
import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import command_runner, signed_in_concepts  # noqa: E402
from papyrus_content.command_registry import BY_PATH, PARITY  # noqa: E402
from features_backend.steps.cli_concepts_signed_in_steps import run, sent  # noqa: E402
from features_backend.steps.cli_grammar_front_end_steps import Backend, _world  # noqa: E402

PACK = {"text": "Mission: Plain reporting.\nPolicy: Name the source.", "contextHash": "sha256:abc", "entries": []}
LINK = {"reference": "ref-1", "to": "ref-2", "predicate": "supports", "outcome": "created", "relationId": "relation-1"}


def _target(words: str):
    verb = BY_PATH[tuple(words.split())]
    function = verb.cli_function or PARITY.handlers[verb.command.handler].plan.function   # a verb moved onto the caller's token still runs its function
    module, _, name = function.partition(":")
    return importlib.import_module(module if module.startswith(("papyrus_content.", "papyrus.")) else f"papyrus_content.{module}"), name


@given('the function behind "{words}" records what it is given')
def records(context, words):
    _world(context)
    if not hasattr(context, "recorded"):
        context.recorded = {}
    module, name = _target(words)
    context.recorded[words] = []
    started = patch.object(module, name, lambda argv, words=words: context.recorded[words].append(list(argv)))
    started.start()
    context.add_cleanup(started.stop)


@then('the function behind "{words}" was given "{given_words}"')
def was_given(context, words, given_words):
    assert context.recorded[words] == [shlex.split(given_words)], (context.recorded[words], context.grammar_cli.err)


@then('the function behind "{words}" was never called')
def never_called(context, words):
    assert context.recorded[words] == [], context.recorded[words]


def _handler(context, name, answer):
    _world(context)
    started = patch.object(command_runner.StaffReads, name, lambda self, principal, **arguments: dict(answer))
    started.start()
    context.add_cleanup(started.stop)


@given('the hosted handler of "references related link" answers with a link that was written')
def link_handler(context):
    _handler(context, "reference_link_reference", LINK)


@given('the hosted handler of "guidelines context show" answers with a context pack')
def pack_handler(context):
    _handler(context, "guideline_editorial_context", PACK)


def _tool(tool: str, command: str):
    staff = command_runner.StaffReads(Backend())
    staff.site_admin = True
    staff.site_names = frozenset({"x"})
    return configured_tool(command_runner.Principal("staff", "x", is_agent=True), tool, {"command": command}, staff=staff)


@then('the CLI output is the result papyrus_write returns for "{command}"')
def same_result(context, command):
    assert json.loads(context.grammar_cli.out) == _tool("papyrus_write", command), context.grammar_cli.out


@then('the papyrus tool refuses "{command}" because it writes')
def refuses_write(context, command):
    answer = _tool("papyrus", command)
    assert answer["ok"] is False and answer["error"]["code"] == "wrong_tool" and "papyrus_write" in answer["error"]["message"], answer


@then('the papyrus tool returns the same pack for "{command}"')
def same_pack(context, command):
    answer = _tool("papyrus", command)
    assert answer["ok"] is True and answer["result"] == PACK, answer


@then('papyrus_write refuses "{command}" because it only reads')
def refuses_read(context, command):
    answer = _tool("papyrus_write", command)
    assert answer["ok"] is False and answer["error"]["code"] == "wrong_tool" and "Run it with papyrus." in answer["error"]["message"], answer


@when('the editor creates a concept with "papyrus references create-concept {line}"')
def create_concept(context, line):
    context.site.calls.clear()
    run(context, lambda flags, **kwargs: signed_in_concepts.references_create_concept(flags, **kwargs), shlex.split(line), client=context.client)
    assert context.error is None, context.error


@then('the CLI asks the site to tag the Reference "{reference}" with the new concept')
def tags_with_new_concept(context, reference):
    calls = sent(context)
    fields = [field for field, _ in calls]
    assert fields.index("createEditorConcept") < fields.index("createReferenceLink"), calls
    variables = [variables for field, variables in calls if field == "createReferenceLink"][-1]
    assert variables["subjectLineageId"] == reference and variables["objectKind"] == "semanticNode" and variables["predicate"] == "tagged_with", calls
