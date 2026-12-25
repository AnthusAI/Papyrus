"""Steps for features_backend/references/reference-decisions-signed-in-cli.feature (PPY-a14b5a)."""
from __future__ import annotations

import shlex
import sys
from pathlib import Path

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from papyrus_content.mcp_reference_curation_test import AGENT, EDITOR, Site  # noqa: E402
from papyrus_content.command_runner import StaffReads  # noqa: E402
from papyrus_content.mcp_tools import call_tool  # noqa: E402
from papyrus_content.story_provenance import editing_as  # noqa: E402

REVISION = {"lineageId": "ref", "expectedCurrentVersionId": "ref-v1", "expectedRevision": "2026-12-07T10:00:00Z"}


def _declaration(name):
    return {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Anthropic", "agentProduct": name, "modelName": "m", "modelVersionStatus": "unavailable"}


def _session(context, status, stars, who, agent_name, *, signed_in):
    context.site = Site(status=status, stars=stars)
    context.staff = StaffReads(context.site, decides_as_signed_in_person=signed_in)
    context.principal = AGENT if agent_name else EDITOR
    context.provenance = _declaration(agent_name) if agent_name else {"actorKind": "person"}


@given('an editor signed in to a site with a pending Reference, run by the agent "{name}"')
def pending_by_agent(context, name):
    _session(context, "pending", None, "agent", name, signed_in=True)


@given("an editor signed in to a site with a pending Reference, run by the person")
def pending_by_person(context):
    _session(context, "pending", None, "person", None, signed_in=True)


@given('an editor signed in to a site with an accepted Reference, run by the agent "{name}"')
def accepted_by_agent(context, name):
    _session(context, "accepted", 3, "agent", name, signed_in=True)


@given("the hosted agent client on a site with a pending Reference")
def hosted_agent(context):
    _session(context, "pending", None, "agent", "Claude", signed_in=False)


def _approve(context):
    with editing_as(context.provenance):
        context.answer = context.staff.reference_approve(context.principal, decision="accept", **REVISION)


@when("the signed-in session approves the Reference")
def signed_in_approves(context):
    _approve(context)


@when("the hosted agent client approves the Reference")
def hosted_approves(context):
    _approve(context)


@when("the signed-in session rates the Reference {stars:d} stars")
def signed_in_rates(context, stars):
    with editing_as(context.provenance):
        context.answer = context.staff.reference_set_rating(context.principal, stars=stars, **REVISION)


@when("the signed-in session clears the Reference's rating")
def signed_in_clears(context):
    with editing_as(context.provenance):
        context.answer = context.staff.reference_clear_rating(context.principal, **REVISION)


def _write(context):
    writes = [(name, variables) for name, variables in context.site.sent]
    assert len(writes) == 1, writes
    return writes[0]


@then('the site was sent the person\'s own approval, naming "{name}" for the via note')
def own_approval_naming(context, name):
    sent, variables = _write(context)
    assert sent == "ReviewReference" and variables["action"] == "accept" and variables["agentLabel"] == name, (sent, variables)


@then("the site was sent the person's own approval, naming nobody for the via note")
def own_approval_naming_nobody(context):
    sent, variables = _write(context)
    assert sent == "ReviewReference" and variables["agentLabel"] is None, (sent, variables)


@then('the site was sent the person\'s own rating of {stars:d} stars, naming "{name}" for the via note')
def own_rating(context, stars, name):
    sent, variables = _write(context)
    assert sent == "SetReferenceStars" and variables["stars"] == stars and variables["agentLabel"] == name, (sent, variables)


@then("the site was sent the person's own rating with no stars")
def own_rating_cleared(context):
    sent, variables = _write(context)
    assert sent == "SetReferenceStars" and variables["stars"] is None, (sent, variables)


@then("the site was not sent the agent route")
def no_agent_route(context):
    assert not any(name.startswith("Agent") for name, _ in context.site.sent), context.site.sent


@then("the site was sent the agent route")
def agent_route(context):
    sent, _variables = _write(context)
    assert sent == "AgentReviewReference", sent


@then("the Reference is accepted")
def accepted(context):
    assert context.answer["reference"]["curationStatus"] == "accepted"


@when('the hosted agent runs "{command}" on the Reference for "{person}", who said "{words}"')
def hosted_agent_runs_for_a_person(context, command, person, words):
    group, action, *flags = shlex.split(command)
    arguments = [group, action, "ref", "--version-id", REVISION["expectedCurrentVersionId"], "--revision", REVISION["expectedRevision"], *flags,
                 "--on-instruction-of", person, "--quote", words]
    context.answer = call_tool(context.principal, "papyrus_write", {"argv": arguments, "provenance": context.provenance}, staff=context.staff)


@then('the site was sent the agent route "{route}" with the instruction of "{person}", their words "{words}" and the agent "{agent}"')
def agent_route_with_instruction(context, route, person, words, agent):
    sent, variables = _write(context)
    assert sent == route, sent
    assert (variables["onInstructionOf"], variables["quote"], variables["agentLabel"]) == (person, words, agent), variables


@then("nothing about an instruction was sent")
def no_instruction(context):
    _sent, variables = _write(context)
    assert not {"onInstructionOf", "quote", "agentLabel"} & set(variables), variables


@when('the signed-in session approves the Reference for "{person}", who said "{words}"')
def signed_in_approves_for_a_person(context, person, words):
    with editing_as(context.provenance):
        context.answer = context.staff.reference_approve(context.principal, decision="accept", onInstructionOf=person, quote=words, **REVISION)


@then('the instruction of "{person}", their words "{words}", went with it')
def instruction_went(context, person, words):
    _sent, variables = _write(context)
    assert (variables["onInstructionOf"], variables["quote"]) == (person, words), variables
