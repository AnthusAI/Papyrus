"""Steps for features_backend/cli/picture-work-needs-sign-in.feature: picture work is refused on the AWS lane, before anything reaches the site (PPY-7ddedb).

``its usage is "..."`` is the step of refusal_usage_steps.py, which reads ``context.usage``."""
from __future__ import annotations

import io
import json
import os
import shlex

from behave import given, then, when

from papyrus_content import grammar_cli


class SiteThatMustNotBeReached:
    """A client whose every use fails the scenario: the refusal comes before any call to the site."""

    def __init__(self):
        self.touched: list[str] = []

    def __getattr__(self, name):
        self.touched.append(name)
        raise AssertionError(f"the site was reached ({name})")


class QuietSite:
    """A signed-in client that answers nothing: the command gets past its lane and fails later, at the site."""

    tenant_id, endpoint = None, None

    def __getattr__(self, name):
        raise RuntimeError("the site has nothing for this test")


def _set_environment(context, name, value):
    saved = os.environ.get(name)
    context.add_cleanup(lambda: os.environ.pop(name, None) if saved is None else os.environ.__setitem__(name, saved))
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


@given("the command line is on the AWS lane, as papyrus --auth iam sets it")
def aws_lane(context):
    _set_environment(context, "PAPYRUS_GRAPHQL_AUTH", "iam")
    _set_environment(context, "PAPYRUS_SITE", None)
    context.site = SiteThatMustNotBeReached()
    context.chosen = None


@given("the command line is on the signed-in lane")
def signed_in_lane(context):
    _set_environment(context, "PAPYRUS_GRAPHQL_AUTH", "user")
    context.site = QuietSite()
    context.chosen = None


@given('the run chose the signed-in site "{host}"')
def chose_site(context, host):
    from papyrus_content.site_selection import Choice

    context.chosen = host
    original = grammar_cli._site_for
    grammar_cli._site_for = lambda verb, site: Choice(type("Config", (), {"graphql_endpoint": f"https://{host}/graphql", "site_host": host})(), "named")
    context.add_cleanup(lambda: setattr(grammar_cli, "_site_for", original))
    import papyrus_content.cli_user_auth as cli_user_auth

    original_host = cli_user_auth.site_host
    cli_user_auth.site_host = lambda config: config.site_host
    context.add_cleanup(lambda: setattr(cli_user_auth, "site_host", original_host))


@when('the operator types "{command}", asking for JSON')
def run_json(context, command):
    out, err = io.StringIO(), io.StringIO()
    # A chosen site goes through the real site choice; otherwise the client is handed in, as a test transport is.
    client = None if context.chosen else context.site
    try:
        context.status = grammar_cli.run([*shlex.split(command), "--json"], client=client, out=out, err=err)
    except Exception as error:   # noqa: BLE001 - the signed-in run fails later, at the site; only the lane refusal matters here
        context.status, context.envelope = 1, {"ok": False, "error": {"code": "site", "message": str(error)}}
        return
    context.envelope = json.loads(out.getvalue() or err.getvalue() or "{}")


@then('the refusal is "{code}" and says picture work runs on a sign-in')
def refused(context, code):
    error = context.envelope["error"]
    assert context.envelope["ok"] is False and error["code"] == code, context.envelope
    assert "picture work" in error["message"] and "sign-in" in error["message"] and "--auth iam" in error["message"], error
    context.usage = error["usage"]


@then("nothing reached the site")
def nothing_reached(context):
    assert not context.site.touched, context.site.touched


@then("every images command and stories save-revision-from-files is marked sign-in only")
def all_marked(context):
    from papyrus_content.command_registry import GRAMMAR

    picture = [verb for verb in GRAMMAR if verb.noun == "images" or verb.route == "stories:save-revision-from-files"]
    assert len(picture) > 10 and all(verb.sign_in_only for verb in picture), [verb.route for verb in picture if not verb.sign_in_only]
    context.picture_routes = {verb.route for verb in picture}
    context.picture_verbs = picture


@then("each one's command-line help says it is sign-in only and names papyrus login")
def help_says(context):
    from papyrus_content.grammar_help import _cli_lane

    for verb in context.picture_verbs:
        lane = _cli_lane(verb)
        assert "sign-in only (papyrus login)" in lane, (verb.route, lane)


@then("every other command marked sign-in only says so in its help too")
def others_say_so(context):
    from papyrus_content.command_registry import GRAMMAR
    from papyrus_content.grammar_help import _cli_lane

    marked = {verb.route: verb for verb in GRAMMAR if verb.sign_in_only}
    assert context.picture_routes <= set(marked), sorted(context.picture_routes - set(marked))
    for route, verb in marked.items():
        assert "sign-in only (papyrus login)" in _cli_lane(verb), (route, _cli_lane(verb))


@then("the answer is not the AWS lane refusal")
def not_lane_refusal(context):
    message = json.dumps(context.envelope)
    assert "picture work, which runs on your sign-in" not in message, context.envelope
