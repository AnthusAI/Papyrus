"""Steps for features_backend/agents/parity-a02-packet.feature: the verb through run_command, against the staff door's real frame on in-memory services. No network, login or AWS."""
import os
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import Principal, ToolError, ToolForbidden
from papyrus_content.door_ops.door_fakes import person
from papyrus_content.parity.A02_packet_test import (
    ADMIN_PERSON, EDITOR_AGENT, EDITOR_PERSON, SETTINGS_OF_ANOTHER_SITE, AcceptedUpload, SiteWithPacketsBehindTheStaffDoor, run_packet,
)

SURFACES = {"the command line": "cli", "the hosted tools": None}


def _apply(context, principal, **arguments):
    try:
        run_packet(principal, context.a02_packet_site, **arguments)
    except (ToolError, ToolForbidden) as error:
        context.a02_packet_refusal = str(error)


@given("an A02 packet site with an Assignment and an open form submission")
def step_packet_site(context):
    context.a02_packet_site = SiteWithPacketsBehindTheStaffDoor()
    context.a02_packet_refusal = None
    kept = {name: value for name, value in os.environ.items() if name not in SETTINGS_OF_ANOTHER_SITE}
    patches = [mock.patch.dict(os.environ, kept, clear=True), mock.patch("urllib.request.urlopen", return_value=AcceptedUpload())]
    patches += [mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")) for name in ("client", "resource", "Session")]
    for patch in patches:
        patch.start()
        context.add_cleanup(patch.stop)


@when("an A02 packet editor applies a packet from {surface}")
def step_packet_editor(context, surface):
    _apply(context, EDITOR_PERSON, through=SURFACES[surface])


@when("an A02 packet admin applies a packet from {surface}")
def step_packet_admin(context, surface):
    context.a02_packet_site.identity = person("ada", "admin")
    _apply(context, ADMIN_PERSON, through=SURFACES[surface], site_admin=True)


@when("an A02 packet agent of an editor applies a packet")
def step_packet_agent(context):
    _apply(context, EDITOR_AGENT)


@when("an A02 packet account in no staff group applies a packet")
def step_packet_no_group(context):
    context.a02_packet_site.identity = person("rita")
    _apply(context, Principal("staff", "rita@example.test"))


@when("an A02 packet editor applies a packet under the id of the form submission")
def step_packet_other_message(context):
    _apply(context, EDITOR_PERSON, id="form-1")


@then('the A02 packet is stored once and names "{label}"')
def step_packet_stored(context, label):
    assert context.a02_packet_refusal is None, context.a02_packet_refusal
    [message] = context.a02_packet_site.world.created_messages
    assert (message["messageKind"], message["authorLabel"]) == ("reporting_context_packet", label), message


@then("the A02 packet record says an agent acted for that person")
def step_packet_agent_recorded(context):
    [message] = context.a02_packet_site.world.created_messages
    assert message["provenance"] == {"actorKind": "agent", "onBehalfOfSub": "sub-edie"}, message
    assert {record["actorKind"] for record in context.a02_packet_site.world.records.values()} == {"agent"}


@then('the A02 packet call is refused because "{reason}" and nothing is written')
def step_packet_refused(context, reason):
    assert context.a02_packet_refusal and reason in context.a02_packet_refusal, context.a02_packet_refusal
    assert context.a02_packet_site.wrote_nothing()
    assert context.a02_packet_site.world.messages["form-1"]["status"] == "active"
