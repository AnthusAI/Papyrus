"""Steps for features_backend/guidance/help-says-why-withheld.feature: help through ``call_unified_tool`` for a site whose client refuses every request."""
from __future__ import annotations

from behave import given, then, when

from features_backend.fixtures.tool_session import call_tool
from papyrus_content.command_registry import GRAMMAR
from papyrus_content.command_runner import Principal, StaffReads
from papyrus_content.grammar_help import render_help
from papyrus_content.help_context import CODES
from papyrus_content.hosted_commands import hosted_commands

AGENT = Principal("staff", "an-agent", is_agent=True)


class NoSite:
    """A site that must not be asked anything."""

    def __init__(self, tenant_id=None):
        self.tenant_id, self.asked = tenant_id, []

    def graphql(self, query, variables=None):
        self.asked.append(query)
        raise AssertionError("help asked the site")


def _site(context, *, tenant=None, system=False):
    staff = StaffReads(NoSite(tenant))
    staff.available_commands = hosted_commands({"PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true"}, tenant=tenant, single_publication=False, shared_stack=False)
    if system:
        staff.available_commands |= {"system costs show", "system deployments show"}
    context.help_staff = staff


@given("a site whose hosted tools offer Story drafts and no Reference decisions")
def offers_drafts(context):
    _site(context)


@given("the site offers its system reads")
def system_reads(context):
    _site(context, system=True)


@given("the site is one of several publications on its backend")
def several(context):
    _site(context, tenant="alpha")


def _ask(context, words):
    answer = call_tool(AGENT, "papyrus", {"argv": [*words.split(), "--help"]}, staff=context.help_staff)
    assert answer["ok"], answer
    return answer["result"]


@when('an agent asks the hosted tools for help with "{words}"')
def ask(context, words):
    context.asked_words, context.help = words, _ask(context, words)


@when('an agent asks the hosted tools for help with ""')
def ask_top(context):
    context.asked_words, context.help = "", _ask(context, "")


@then("the help starts with the command's own reference")
def own_reference(context):
    reference = render_help(tuple(context.asked_words.split()), lambda verb: True, surface="cli")
    assert context.help["text"].startswith(reference), context.help["text"]


@then('the help says "{words}"')
def help_says(context, words):
    assert words in context.help["text"], context.help["text"]


@then('the help does not name "{words}"')
def help_silent(context, words):
    assert words not in context.help["text"], context.help["text"]


@then('the reason has the code "{code}" and the alternative "{instead}"')
def reason(context, code, instead):
    (found,) = context.help["context"]
    assert code in CODES and found["code"] == code and found.get("instead", "none") == instead, found


@then("the help has no reason")
def no_reason(context):
    assert "context" not in context.help and "On this connection" not in context.help["text"], context.help


def _offered(context, verb):
    return verb.words in context.help_staff.available_commands and not verb.cli_function and verb.lane == "editorial"


@then('the list names every command of "{group}" the tools do not offer, each with its reason, and none that they do')
def list_whole(context, group):
    lines = context.help["text"].splitlines()
    named = {line.strip().rsplit("  [", 1)[0] for line in lines if line.startswith("  ") and not line.startswith("    ")}
    assert named == {" ".join(verb.path[1:]) for verb in GRAMMAR if verb.noun == group and not _offered(context, verb)}, named
    assert sum(line.startswith("    It ") for line in lines) == len(named), lines


@then("every withheld command's help begins with the command line's own reference, unchanged")
def references_fixed(context):
    context.alternatives = set()
    withheld = [verb for verb in GRAMMAR if not _offered(context, verb)]
    assert len(withheld) > 100
    for verb in withheld:
        shown = _ask(context, verb.words)
        assert shown["text"].startswith(render_help(verb.path, lambda _: True, surface="cli")), verb.words
        assert shown["context"][0]["code"] in CODES, verb.words
        context.alternatives |= {shown["context"][0]["instead"]} if "instead" in shown["context"][0] else set()


@then("every alternative named is a command the hosted tools offer")
def alternatives_offered(context):
    assert context.alternatives and all(words.removeprefix("papyrus ") in context.help_staff.available_commands for words in context.alternatives), context.alternatives


@then("help asked nothing of the site")
def nothing_asked(context):
    assert context.help_staff.client.asked == []


@when('an agent sends the withheld command "{line}" to the hosted tools')
def runs(context, line):
    context.ran_withheld = call_tool(AGENT, "papyrus", {"command": line}, staff=context.help_staff)


@then('the run is refused as "{code}"')
def run_refused(context, code):
    assert context.ran_withheld["ok"] is False and context.ran_withheld["error"]["code"] == code, context.ran_withheld
