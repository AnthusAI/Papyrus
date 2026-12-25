"""A parity module as a group item writes it: an editor read offered on a shared stack, an admin write with a file input and a file output, and a person-only verb kept off the hosted tools.

It exists so the discovery, the role gate, the audit record and the hosted availability are tested against a real module, never against the real registry's contents.
"""
from ...command_registry import STAFF, STRING, Positional, RegisteredCommand, Verb
from ..roles import ADMIN, EDITOR, ParityDeclaration

HANDLER_CALLS: list[dict] = []

MOVED = {
    "parityexample notes list": ParityDeclaration(least_role=EDITOR, offered_on_shared_stack=True, offered_on_tenant_backend_without_owned_rows=True),
    "parityexample notes purge": ParityDeclaration(least_role=ADMIN, file_inputs={"manifestFile": "manifest-file"}, file_outputs={"reportFile": "report.text"}),
    "parityexample notes secret": ParityDeclaration(least_role=ADMIN, person_only=True, offered_on_hosted_tools=False),
}

COMMANDS = (
    RegisteredCommand("parityexample", "notes-list", STAFF, "parity_example_notes_list", {}, {"limit": {"type": "integer", "minimum": 1}}),
    RegisteredCommand("parityexample", "notes-purge", STAFF, "parity_example_notes_purge", {"id": STRING}, writes="writes"),
    RegisteredCommand("parityexample", "notes-secret", STAFF, "parity_example_notes_secret", {"id": STRING}, writes="writes"),
)


def _verb(command: str, summary: str, *, positionals=(), **fields) -> Verb:
    return Verb(f"parityexample:{command}", "parityexample", command.split("-")[1], "work", summary, summary, (f"papyrus parityexample notes {command.split('-')[1]}",),
                sub_noun="notes", positionals=positionals, **fields)


VERBS = (
    _verb("notes-list", "List the example notes."),
    _verb("notes-purge", "Purge one example note.", positionals=(Positional("id", "id"),)),
    _verb("notes-secret", "Set an example secret.", positionals=(Positional("id", "id"),)),
)


def parity_example_notes_list(staff, principal, **arguments):
    HANDLER_CALLS.append({"words": "parityexample notes list", **arguments})
    return {"notes": []}


def parity_example_notes_purge(staff, principal, **arguments):
    HANDLER_CALLS.append({"words": "parityexample notes purge", "manifestFileText": getattr(staff, "local_inputs", {}).get("manifestFile"), **arguments})
    return {"purged": arguments["id"]}


def parity_example_notes_secret(staff, principal, **arguments):
    HANDLER_CALLS.append({"words": "parityexample notes secret", **arguments})
    return {"set": True}


HANDLERS = {
    "parity_example_notes_list": parity_example_notes_list,
    "parity_example_notes_purge": parity_example_notes_purge,
    "parity_example_notes_secret": parity_example_notes_secret,
}
