"""Steps for features_backend/cli/cli-visuals-system-grammar.feature. The typing, exit code, error and help steps are those of cli-grammar-front-end.feature."""
from __future__ import annotations

import shlex
from unittest.mock import patch

from behave import given, then

from papyrus_content import cli as content_cli
from papyrus_content import user_auth_mode


@given("the operator uses AWS credentials")
def operator(context):
    context.ran = []
    for target, name, value in ((user_auth_mode, "iam_requested", lambda: True), (content_cli, "load_dotenv", lambda: None),
                                (content_cli, "dispatch", lambda group, command, flags: context.ran.append((group, command, list(flags))))):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)


@then('the CLI error shows the usage line "{text}"')
def usage_shows(context, text):
    assert f"Usage: {text}" in context.grammar_cli.err, context.grammar_cli.err


@then('the editorial command "{line}" is still served by the old commands')
def old_dispatch(context, line):
    from papyrus_content import grammar_cli

    assert not grammar_cli.claims(shlex.split(line)[1:])


@then('the command that ran is "{words}" with the flags "{flags}"')
def ran(context, words, flags):
    group, command = words.split()
    assert context.grammar_cli.status == 0 and context.ran == [(group, command, flags.split())], (context.grammar_cli.err, context.ran)


@then("no content command ran")
def nothing_ran(context):
    assert context.ran == []


@then('the CLI output lists "{words}" under the stage "{stage}"')
def lists_stage(context, words, stage):
    section = context.grammar_cli.out.split(f"\n{stage}\n", 1)[1]
    assert f"  {words}" in section, context.grammar_cli.out
