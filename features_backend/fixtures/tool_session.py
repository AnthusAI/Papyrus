"""A configured test MCP connection. Production hosts send the same declaration as a header."""
import json

from papyrus_content.mcp_tools import call_tool as domain_call_tool


PERSON = {"actorKind": "person"}
AGENT = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Fixture vendor",
         "agentProduct": "Fixture client", "modelName": "Fixture model", "modelVersionStatus": "unavailable"}
AGENT_ENV = {"PAPYRUS_PROVENANCE": json.dumps(AGENT), "PAPYRUS_ACTOR_KIND": "agent"}


def connection_arguments(arguments, actor=AGENT):
    return {"provenance": actor, **arguments} if isinstance(arguments, dict) else arguments


def call_tool(principal, name, arguments, **kwargs):
    arguments = connection_arguments(arguments, AGENT if principal.is_agent else PERSON)
    return domain_call_tool(principal, name, arguments, **kwargs)
