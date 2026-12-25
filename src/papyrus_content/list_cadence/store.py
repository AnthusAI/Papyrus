"""Read and change the list settings document: the ``lists`` kind of the site store, with the guarantees of that store (body in S3, every version kept).

An editor or an admin changes it, whoever the actor: the site's function checks the role (``agent_policy.function``), and nothing here asks whether the actor is a person. Every change carries a reason, which is the version's note. A change
checked against the version it started from: if another admin saved first nothing is written. Changing a list's time is one more version; it changes the schedule
entry at the next reconcile and the next send, and nothing already decided (``announce.py``).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable

from papyrus_content.images.handlers import Caller
from papyrus_content.site_store import SiteSaveConflict, SiteStore

from .settings import RETIRED_FIELDS, ListSettingsError, fresh, retired_in, validate_document, validate_list, without_retired

KIND = "lists"


@dataclass(frozen=True)
class ListState:
    """A document and the version it is. Version 0 is a site that has never saved one: it has no lists."""
    version: int
    document: dict[str, Any]
    retired: dict[str, list[str]] = field(default_factory=dict)   # a retired field the stored document still carries, with the lists that carry it: the next save rewrites the document without it

    def get(self, list_id: str) -> dict[str, Any] | None:
        return self.document["lists"].get(list_id)


class ListSettingsStore:
    def __init__(self, site_store: SiteStore):
        self._store = site_store

    def read(self, tenant_id: str, *, rewriting: bool = False) -> ListState:
        """The live document. One that still stores a retired field (``settings.RETIRED_FIELDS``) is refused in words, so nothing reads it in two ways. ``rewriting`` is for the readers
        that prepare a change (``show``, ``check``) and for the change itself, which saves the document without the field: they get the lists as the save would store them and
        ``ListState.retired`` says what was left out, so nothing is ignored unseen."""
        version = self._store.current_version(tenant_id, KIND)
        if version == 0:
            return ListState(0, fresh())
        stored = self._store.read_version(tenant_id, KIND, version)
        retired = retired_in(stored)
        if retired and not rewriting:
            field, lists = next(iter(retired.items()))
            raise ListSettingsError("retired_field", f"The stored lists still carry {field} on {', '.join(lists)}. {RETIRED_FIELDS[field]} Save any list once with `papyrus announcements lists update` "
                                                     "(the entry without the field): the save rewrites the whole document without it.")
        return ListState(version, validate_document(without_retired(stored)), retired=retired)

    def change(self, tenant_id: str, caller: Caller, reason: str, edit: Callable[[dict], None]) -> ListState:
        if not isinstance(reason, str) or not reason.strip():
            raise ListSettingsError("invalid_input", "A change to a list needs a reason.")
        state = self.read(tenant_id, rewriting=True)
        document = copy.deepcopy(state.document)
        edit(document)
        document = validate_document(document)
        if document == state.document and not state.retired:
            return state
        try:
            version = self._store.save(tenant_id, KIND, document, caller.subject, note=reason.strip(), expected_version=state.version)
        except SiteSaveConflict as error:
            raise ListSettingsError("stale_version", "The list settings changed while this change was being made; read them again.") from error
        return ListState(version, document)

    def set_list(self, tenant_id: str, caller: Caller, list_id: str, entry: dict[str, Any], *, reason: str) -> ListState:
        """Add a list, or replace one whole: a new list with a cadence and a time needs this and nothing else."""
        validate_list(list_id, entry)   # refused before anything is read or written

        def edit(document: dict) -> None:
            document["lists"][list_id] = entry

        return self.change(tenant_id, caller, reason, edit)

    def set_value(self, tenant_id: str, caller: Caller, list_id: str, field: str, value: Any, *, reason: str) -> ListState:
        """Change one field of a list (its time, its zone, its minimum rating). The whole list is checked again, so a change that breaks a rule is refused."""
        def edit(document: dict) -> None:
            if list_id not in document["lists"]:
                raise ListSettingsError("invalid_input", f"{list_id} is not a list of this site.")
            document["lists"][list_id][field] = value

        return self.change(tenant_id, caller, reason, edit)

    def remove_list(self, tenant_id: str, caller: Caller, list_id: str, *, reason: str) -> ListState:
        def edit(document: dict) -> None:
            if list_id not in document["lists"]:
                raise ListSettingsError("invalid_input", f"{list_id} is not a list of this site.")
            del document["lists"][list_id]

        return self.change(tenant_id, caller, reason, edit)


# --- the signed-in lane (PPY-d99539) ---------------------------------------------------------------------------------------------------------------

LIST_OPERATIONS = ("announcements_lists_update", "announcements_lists_delete")


class RemoteListSettingsStore(ListSettingsStore):
    """The list settings as a signed-in person changes them: read from the site store as the local store does, and every change sent to the site's agent-policy function as a plain
    request, because the person's own credentials hold no write on the document (an agent working in their session holds the same ones). ``send(request)`` answers
    ``{"ok": True, "version": n, "document": {...}}`` or ``{"ok": False, "error": code, "message": words}``."""

    def __init__(self, site_store: SiteStore, send: Callable[[dict[str, Any]], dict[str, Any]]):
        super().__init__(site_store)
        self._send = send

    def _change_by_request(self, tenant_id: str, request: dict[str, Any]) -> ListState:
        answer = self._send({"tenantId": tenant_id, **request})
        if not answer.get("ok"):
            raise ListSettingsError(str(answer.get("error") or "invalid_input"), str(answer.get("message") or "The site's function refused the change to the lists."))
        return ListState(int(answer["version"]), answer["document"])

    def change(self, tenant_id, caller, reason, edit):
        raise ListSettingsError("invalid_input", "On the signed-in lane the lists change only through the site function's named changes: set a list or remove one.")

    def set_list(self, tenant_id, caller, list_id, entry, *, reason):
        validate_list(list_id, entry)   # refused before anything is sent
        return self._change_by_request(tenant_id, {"op": "announcements_lists_update", "list": list_id, "entry": entry, "reason": reason})

    def remove_list(self, tenant_id, caller, list_id, *, reason):
        return self._change_by_request(tenant_id, {"op": "announcements_lists_delete", "list": list_id, "reason": reason})


def apply_request(store: ListSettingsStore, tenant_id: str, caller: Caller, request: dict[str, Any]) -> ListState:
    """The function's side: the same change the local store makes. Raises ``ListSettingsError``."""
    operation, list_id, reason = request.get("op"), request.get("list"), request.get("reason")
    if operation not in LIST_OPERATIONS:
        raise ListSettingsError("invalid_input", f"A change to the lists is one of: {', '.join(LIST_OPERATIONS)}.")
    if not isinstance(list_id, str) or not list_id:
        raise ListSettingsError("invalid_input", "Name the list.")
    if not isinstance(reason, str):
        raise ListSettingsError("invalid_input", "A change to a list needs a reason.")
    if operation == "announcements_lists_delete":
        return store.remove_list(tenant_id, caller, list_id, reason=reason)
    entry = request.get("entry")
    if not isinstance(entry, dict):
        raise ListSettingsError("invalid_input", "The list's entry is an object.")
    return store.set_list(tenant_id, caller, list_id, entry, reason=reason)


# --- the deploy's migration ---------------------------------------------------------------------------------------------------------------------

DEPLOY_MIGRATION = "retired-list-fields"
MIGRATION_BY = "deploy"


def remove_retired_fields(site_store: SiteStore, tenant_id: str) -> dict[str, Any]:
    """Save the stored lists once more without the fields that were removed (``settings.RETIRED_FIELDS``), when the live document still holds any. A schema migration, never a settings
    decision: a retired field has no meaning left, so nothing a person chose changes. Idempotent by content: a document without one is not written, so every deploy can ask. The
    save is checked against the version it read, so a change saved meanwhile is never overwritten (``SiteSaveConflict``: the next deploy asks again). Runs where the lists are
    written, the agent-policy function (``agent_policy/function.py``)."""
    store = ListSettingsStore(site_store)
    version = site_store.current_version(tenant_id, KIND)
    if version == 0:
        return {"listRetired": "no lists"}
    state = store.read(tenant_id, rewriting=True)
    if not state.retired:
        return {"listRetired": "none", "version": state.version}
    try:
        saved = site_store.save(tenant_id, KIND, state.document, MIGRATION_BY, note="removed retired list fields: " + ", ".join(sorted(state.retired)), expected_version=state.version)
    except SiteSaveConflict:
        return {"listRetired": "changed meanwhile", "version": state.version}
    return {"listRetired": "removed", "removed": state.retired, "version": saved}


class RetiredListFieldsFailed(RuntimeError):
    """Asking the site's function to take the retired list fields out failed. Names the site and the reason; nothing was changed and the next deploy asks again."""

    def __init__(self, site: str, cause: Exception) -> None:
        super().__init__(f"The retired list fields of {site} were not removed: {type(cause).__name__}: {cause}. Nothing was changed; the next deploy tries again.")
        self.site = site


def ensure_retired_list_fields_removed(invoke: Callable[[dict[str, Any]], dict[str, Any]], *, tenant_id: str | None, site: str) -> dict[str, Any]:
    """The deploy's step: ask the agent-policy function (the writer of the lists) to take the retired fields out of the stored lists. ``invoke(event)`` is the direct invocation and
    answers the function's JSON. A refusal or a failure raises and the next deploy asks again."""
    try:
        answer = invoke({"deployMigration": DEPLOY_MIGRATION, "tenantId": tenant_id or ""})
        if not answer.get("ok"):
            raise RuntimeError(str(answer.get("message") or answer.get("error") or "refused"))
    except Exception as error:   # noqa: BLE001 - the deploy needs the site and the reason, whatever failed
        raise RetiredListFieldsFailed(site, error) from error
    return {key: value for key, value in answer.items() if key != "ok"}
