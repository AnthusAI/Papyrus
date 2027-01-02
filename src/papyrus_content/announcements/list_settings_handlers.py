"""The list settings operations on the signed-in lane (PPY-d99539): show the site's lists, check a list without saving it, set a list and remove one.

The lists are the ``lists`` document of the site store (``list_cadence``): a list's cadence, time, time zone, rule, working document and rung. Reading and checking need
no write and are open to an agent at any rung. Setting and removing are an editor's or an admin's, whoever the actor (a person or an agent acting for one); on the signed-in lane the
change is a request to the site's agent-policy function, which checks the credential and writes with its own role, so the same operation table row serves the command line, the MCP
tools and the console.
"""
from __future__ import annotations

import copy
from typing import Any, Callable, Mapping

from papyrus_content.editorial_context import hosted_publication
from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome
from papyrus_content.list_cadence.settings import ListSettingsError, validate_document, validate_list
from papyrus_content.list_cadence.store import ListSettingsStore, ListState

CODES = {"blocked": "blocked", "not_authorized": "not_authorized", "retired_field": "constraint_conflict", "stale_version": "stale_version", "invalid_input": "invalid_input", "below_quality_floor": "constraint_conflict"}


def _tenant(client: Any) -> str:
    tenant = getattr(client, "tenant_id", None)
    if not tenant:
        raise ImageOperationError("service_unavailable", "The site's tenant is not known: sign in to the site so the lists of one site are read.")
    return str(tenant)


def _publication(client: Any) -> str:
    try:
        return hosted_publication(client)["key"]
    except ValueError as error:
        raise ImageOperationError("service_unavailable", str(error)) from error


def refused(error: ListSettingsError) -> ImageOperationError:
    return ImageOperationError(CODES.get(error.code, "invalid_input"), error.message, details={"code": error.code})


def shown(state: ListState, only: str | None = None) -> dict[str, Any]:
    lists = state.document["lists"]
    if only is not None:
        if only not in lists:
            raise ImageOperationError("not_found", f"{only} is not a list of this site.")
        lists = {only: lists[only]}
    return {"version": state.version, "lists": lists, **({"retired": state.retired} if state.retired else {})}


def lists_show(client: Any, arguments: dict, caller: Caller, store: ListSettingsStore) -> Outcome:
    try:
        return Outcome(shown(store.read(_tenant(client), rewriting=True), arguments.get("list")), _publication(client))
    except ListSettingsError as error:
        raise refused(error) from error


def check(state: ListState, list_id: str, entry: Mapping[str, Any] | None) -> dict[str, Any]:
    """What the lists would be with this list set (or, with no entry, removed), every check a save makes run, nothing written. Raises ``ListSettingsError``."""
    document = copy.deepcopy(state.document)
    if entry is None:
        if list_id not in document["lists"]:
            raise ListSettingsError("invalid_input", f"{list_id} is not a list of this site.")
        del document["lists"][list_id]
    else:
        validate_list(list_id, dict(entry))
        document["lists"][list_id] = dict(entry)
    after = validate_document(document)
    before = state.document["lists"].get(list_id)
    stored = after["lists"].get(list_id)
    changed = {name: {"from": (before or {}).get(name), "to": (stored or {}).get(name)} for name in sorted(set(before or {}) | set(stored or {})) if (before or {}).get(name) != (stored or {}).get(name)}
    return {"version": state.version, "list": list_id, "action": "remove" if entry is None else ("add" if before is None else "change"), "changed": changed, "unchanged": not changed,
            "entry": stored, **({"retired": state.retired} if state.retired else {})}


def landing_page_section_refusal(client: Any, entry: Any) -> ListSettingsError | None:
    """A delivery list's ``archiveSection`` must be a section of this site, said when the settings are saved and not when an issue is sent. None when the list names none or the section exists."""
    section = entry.get("archiveSection") if isinstance(entry, dict) else None
    if section is None:
        return None
    from papyrus_content.reference_section import sections_of

    rows = [row for row in sections_of(client) if row.get("id")]
    # A section's id carries the site ("machines-on-machines#issues") but a list names it by its slug ("issues"), the form a Story's section takes.
    known = sorted({str(row["id"]).rpartition("#")[2] for row in rows} | {str(row.get("slug")) for row in rows if row.get("slug")})
    if section in known:
        return None
    return ListSettingsError("invalid_input", f"archiveSection {section!r} is not a section of this site (it has: {', '.join(known) or 'none'}). Make the section first, or name one of these.")


def lists_check(client: Any, arguments: dict, caller: Caller, store: ListSettingsStore) -> Outcome:
    try:
        missing = landing_page_section_refusal(client, arguments.get("entry"))
        if missing is not None:
            raise missing
        return Outcome(check(store.read(_tenant(client), rewriting=True), arguments["list"], arguments["entry"]), _publication(client))
    except ListSettingsError as error:
        raise refused(error) from error


def lists_update(client: Any, arguments: dict, caller: Caller, store: ListSettingsStore) -> Outcome:
    tenant = _tenant(client)
    try:
        missing = landing_page_section_refusal(client, arguments.get("entry"))
        if missing is not None:
            raise missing
        before = store.read(tenant, rewriting=True)
        state = store.set_list(tenant, caller, arguments["list"], arguments["entry"], reason=arguments["reason"])
    except ListSettingsError as error:
        raise refused(error) from error
    return Outcome({**shown(state, arguments["list"]), "changed": state.version != before.version}, _publication(client))


def lists_delete(client: Any, arguments: dict, caller: Caller, store: ListSettingsStore) -> Outcome:
    tenant = _tenant(client)
    try:
        before = store.read(tenant, rewriting=True)
        state = store.remove_list(tenant, caller, arguments["list"], reason=arguments["reason"])
    except ListSettingsError as error:
        raise refused(error) from error
    return Outcome({"version": state.version, "lists": state.document["lists"], "changed": state.version != before.version}, _publication(client))


def lists_switch_check(client: Any, arguments: dict, caller: Caller, store: ListSettingsStore) -> Outcome:
    """A dry run of switching a weekly list to an issue Story (``list_cadence.switch_check``): reads and writes nothing."""
    from papyrus_content.announcements.records import now_iso
    from papyrus_content.list_cadence.switch_check import switch_check

    try:
        return Outcome(switch_check(client, store.read(_tenant(client)), arguments["list"], arguments.get("issueType"), now_iso()), _publication(client))
    except ListSettingsError as error:
        raise refused(error) from error


LIST_SETTINGS_HANDLERS: dict[str, Callable[..., Outcome]] = {"announcements_lists_show": lists_show, "announcements_lists_check": lists_check, "announcements_lists_update": lists_update,
                                                             "announcements_lists_delete": lists_delete, "announcements_lists_switch_check": lists_switch_check}


def signed_in_handlers(client_factory: Callable[[], Any] | None = None, store_factory: Callable[[Any], ListSettingsStore] | None = None) -> dict[str, Handler]:
    """Each call opens the signed-in person's own client and the site's list settings store: the signed-in lane's, whose changes are requests to the site's function."""
    def factory():
        if client_factory is not None:
            return client_factory()
        from papyrus_content.graphql_authoring import create_authoring_client

        return create_authoring_client()[0]

    def store(client):
        if store_factory is not None:
            return store_factory(client)
        from papyrus_content.agent_definitions.cli import list_settings_store_for_site

        return list_settings_store_for_site(client)

    def wrap(function):
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = factory()
            return function(client, arguments, caller, store(client))
        return handler

    return {name: wrap(function) for name, function in LIST_SETTINGS_HANDLERS.items()}
