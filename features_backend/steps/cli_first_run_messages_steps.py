"""The first-run messages of the command line (features_backend/cli/cli-first-run-messages.feature)."""
from __future__ import annotations

import os
from unittest import mock

from behave import given, then, when

from papyrus_content import cli_user_auth as auth
from papyrus_content import site_selection, story_provenance


class _NoNetwork:
    def __init__(self, context):
        self.context = context

    def open(self, *args, **kwargs):
        self.context.network_calls += 1
        raise OSError("no network in this spec")


@when('the person tries to log in to "{site}"')
def _login(context, site):
    context.network_calls = 0
    context.message = ""
    try:
        auth.discover(site, opener=_NoNetwork(context))
    except auth.AuthError as error:
        context.message = str(error)


@when('the person tries to log in to "{site}" and the site cannot be reached')
def _login_unreachable(context, site):
    _login(context, site)


@then("the login is refused without any network call")
def _no_network(context):
    assert context.message and context.network_calls == 0, (context.message, context.network_calls)


@given('the command line runs from "{prefix}"')
def _prefix(context, prefix):
    context.prefix = prefix


@then('the upgrade command is "{command}"')
def _upgrade(context, command):
    assert site_selection.upgrade_command(context.prefix) == command, site_selection.upgrade_command(context.prefix)


@given("no provenance is declared in the shell")
def _no_provenance(context):
    patcher = mock.patch.dict(os.environ, {}, clear=False)
    patcher.start()
    context.add_cleanup(patcher.stop)
    os.environ.pop(story_provenance.DECLARATION_ENV, None)


@when("a command needs the provenance declaration")
def _needs_provenance(context):
    context.message = ""
    try:
        story_provenance.cli_declaration()
    except ValueError as error:
        context.message = str(error)


@then('the message says "{words}"')
def _says(context, words):
    assert words in context.message, context.message


@then("the message says `{words}`")
def _says_code(context, words):
    assert words in context.message, context.message


@then('the message does not say "{words}"')
def _does_not_say(context, words):
    assert words not in context.message, context.message
