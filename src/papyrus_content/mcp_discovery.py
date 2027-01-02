"""``stories list``, ``stories search``, ``references list`` and ``references search``: ranked discovery from the site's search document (PPY-388a28).

``StaffDiscovery`` is mixed into ``command_runner.StaffReads``, so the hosted tools and the papyrus command line run the same handlers. They read the search
document (``search_document``) kept in the site's storage bucket and never scan a table. This module imports nothing from ``command_runner`` at load time
(``command_runner`` imports it), so every error class is imported where it is raised.
"""
from __future__ import annotations

import time
from typing import Any

from .staff_groups import STAFF_GROUPS, claim_groups
from .story_public_mapping import with_public_mapping
from .story_reporting import working_rows
from .tenancy import is_shared_stack

PRIMARY_LANGUAGE_TTL_SECONDS = 600.0
_PRIMARY_LANGUAGE: dict[Any, tuple[float, str]] = {}


def primary_language_of(client: Any, *, clock=time.monotonic) -> str:
    """The site's primary language, asked of the site at most once in ten minutes per endpoint."""
    key = getattr(client, "endpoint", None) or id(client)
    found = _PRIMARY_LANGUAGE.get(key)
    if found is None or clock() - found[0] >= PRIMARY_LANGUAGE_TTL_SECONDS:
        found = (clock(), str(client.primary_language()))
        _PRIMARY_LANGUAGE[key] = found
    return found[1]


class StaffDiscovery:
    #: The caller's Cognito groups, set by the hosted tools function from the verified ID token (possibly empty). The hosted path refuses a caller with neither
    #: ``editor`` nor ``admin``. None is the command line: it has no groups to check, because the data API's and the storage bucket's own access rules decide.
    groups: frozenset[str] | None = None
    #: A ``SearchDocumentReader`` (or a stand-in), set by the hosted tools function; None reads the signed-in person's storage bucket (the command line).
    search_store: Any = None
    #: Set by the hosted tools function when its site has no search document bucket (PPY-27f8fb): search then answers "not built" instead of reading the command line's bucket.
    search_document_not_wired: bool = False

    def story_list(self, principal, *, stage=None, status=None, type=None, since=None, includeTranslations=False, limit=20, nextToken=None) -> dict:
        from .story_reference_list import list_time_zone, story_list_page

        from .command_runner import checked_type_argument

        self._require_staff(principal)
        type = checked_type_argument(type)
        page = story_list_page(self.client, stage=stage, status=status, type=type, since=since, limit=limit, next_token=nextToken,
                               time_zone=list_time_zone(self.client, since, hosted=self.groups is not None), include_translations=bool(includeTranslations))
        return {**page, "stories": with_public_mapping(page["stories"])}   # the public id and address beside each lineage id

    def story_search(self, principal, *, query, stage=None, status=None, type=None, section=None, minStars=None, since=None, includeArchived=False,
                     language=None, sort="quality", limit=20, nextToken=None) -> dict:
        from .command_runner import checked_type_argument

        type = checked_type_argument(type)
        found = self._story_named_by_address(principal, query)
        if found is not None:   # the words are a Story's public id or address: that Story (PPY-1db4fe9c)
            return found
        page = self._discover(principal, "stories", query, dict(stage=stage, status=status, type=type, section=section, minStars=minStars, since=since,
                                                              includeArchived=includeArchived, language=language), sort, limit, nextToken)
        return {**page, "stories": with_public_mapping(page["stories"])}   # the public id and address beside each lineage id

    def _story_named_by_address(self, principal, query) -> dict | None:
        """``stories search`` given one public id or one address (a public page, a pre-switch slug page or a console address) answers with that Story, read by key: the
        search document is not read, so it works on a site that has none. ``None`` when the words are not one of those forms."""
        from .command_runner import NotFound
        from .story_reference import PUBLIC_ID, parse_story_reference, resolve_story_arguments

        words = " ".join(str(query or "").split())
        reference = None if not words or " " in words else parse_story_reference(words)
        if reference is None:
            return None
        self._require_staff(principal)
        try:
            arguments, resolved = resolve_story_arguments(self, "stories search", {"story": {}}, {"story": words})
        except NotFound:
            if reference.kind == PUBLIC_ID:   # eight hex characters no Story has are an ordinary search word
                return None
            raise
        lineage = arguments["story"]
        rows = working_rows(self._story_versions(lineage))
        if not rows:
            raise NotFound(f"Story {lineage!r}, named by {words!r}, was not found.")
        from .item_stars import item_stars
        from .search_document import query as search_query

        row = rows[0]
        story = search_query.story_row({**row, "starRating": item_stars(row), "dek": row.get("deck")}, 1.0, ["address"])
        story = {name: value for name, value in story.items() if name != "score"}
        return {"stories": with_public_mapping([story]), "total": 1, "nextToken": None, "sort": "address", "resolvedFrom": resolved}

    def reference_list(self, principal, *, status=None, since=None, sort=None, limit=20, nextToken=None, backend=None) -> dict:
        from .story_reference_list import list_time_zone, reference_list_page

        if backend is not None:   # --backend is the command line's choice of where to list from; the grammar takes it out before the tool runs
            from .command_runner import InvalidArgument

            raise InvalidArgument("Invalid argument: backend. It is only available on the command line.", field="backend")
        self._require_staff(principal)
        self._reference_scope()
        return reference_list_page(self.client, status=status, since=since, sort=sort, limit=limit, next_token=nextToken,
                                   time_zone=list_time_zone(self.client, since, hosted=self.groups is not None))

    def ideas_leads_list(self, principal, *, limit=20, nextToken=None) -> dict:
        """The story leads of the last run that found any (``ideas/lead_file.py``): one object read, never the publication."""
        from .command_runner import InvalidArgument

        stored = self._leads_file(principal)
        leads = stored["leads"] if stored else []
        try:
            start = int(nextToken) if nextToken is not None else 0
        except ValueError:
            raise InvalidArgument("Invalid argument: nextToken.", field="nextToken") from None
        page = leads[start:start + (limit or 20)]
        more = start + len(page) < len(leads)
        return {"planId": stored["planId"] if stored else None, "producedAt": stored["producedAt"] if stored else None, "count": len(leads),
                "leads": [self._lead_row(lead) for lead in page], "nextToken": str(start + len(page)) if more else None,
                "note": "The story leads the router's daily run found, as they were when they last changed, written once to the site's storage; counts describe that run's read. Nothing is drafted by reading them."
                if stored else "No run has written story leads for this site yet. The router writes them once a day; a day it could not is an open flag (papyrus reviews list)."}

    def ideas_leads_show(self, principal, *, id) -> dict:
        from .command_runner import NotFound

        stored = self._leads_file(principal)
        found = next((lead for lead in (stored["leads"] if stored else []) if lead["leadId"] == id), None)
        if found is None:
            raise NotFound(f"Story lead {' '.join(str(id).split())[:80]!r} was not found in the last run's story leads.")
        return {"planId": stored["planId"], "producedAt": stored["producedAt"], "lead": found}

    @staticmethod
    def _lead_row(lead: dict) -> dict:
        return {**{key: lead[key] for key in ("leadId", "signal", "anchor", "window", "correctedPValue", "acceptedReferences", "idea") if key in lead},
                "show": f"papyrus ideas leads show {lead['leadId']}"}

    def _leads_file(self, principal) -> dict | None:
        from . import ideas as _ideas  # noqa: F401 - the package that holds lead_file
        from .command_runner import Unavailable
        from .ideas import lead_file
        from .search_document.store import reader_for_cli

        if self.search_store is not None or self.search_document_not_wired:
            self._require_staff(principal)
        if is_shared_stack():
            raise Unavailable("Story leads are written for a dedicated site, not yet for a shared stack's tenants.")
        store = self.search_store
        if store is None:
            if self.search_document_not_wired:
                raise Unavailable("This site's storage bucket is not wired for story leads yet.")
            store = reader_for_cli()
        return lead_file.read(store.s3, store.bucket)

    def _require_staff(self, principal) -> None:
        from .command_runner import ToolForbidden

        if self.groups is None:   # the command line: the data API's access rules decide
            return
        if not principal.is_operator and not ({group.lower() for group in claim_groups(self.groups)} & STAFF_GROUPS):
            raise ToolForbidden("Finding Stories and References is for editors and admins.")

    def reference_search(self, principal, *, query, status=None, section=None, minStars=None, minPrediction=None, since=None, sort="quality", limit=20,
                         nextToken=None) -> dict:
        return self._discover(principal, "references", query, dict(status=status, section=section, minStars=minStars, minPrediction=minPrediction, since=since),
                              sort, limit, nextToken)

    def _search_store(self, principal, kind: str):
        """The search document's reader, checked: staff only on the hosted path, the document is wired and built. Raises ``SearchNotBuilt`` and ``ToolForbidden``."""
        from .command_runner import SearchNotBuilt
        from .search_document.store import reader_for_cli

        store = self.search_store   # the hosted tools function sets it (its environment's reader) and the caller's groups
        if store is not None or self.search_document_not_wired:
            self._require_staff(principal)
        if store is None:
            if self.search_document_not_wired:   # a hosted site whose search document bucket is not wired yet: the command is offered and says so
                raise SearchNotBuilt("Search is not built on this site yet; an operator runs papyrus system search-document rebuild --write.")
            store = reader_for_cli()   # the command line: the storage bucket's access rule decides who may read
        if kind == "references" and not is_shared_stack():
            # A shared stack's document is the caller's tenant's own (search_document.document_prefix), built from rows routed by their tenant-prefixed
            # feed keys, so its References are that tenant's whatever the rows' own keys say; elsewhere the backend must show it owns them.
            self._reference_scope()
        if store.built() is None:
            tenant = getattr(store, "tenant", None) if is_shared_stack() else None
            if tenant:
                raise SearchNotBuilt(f"Search is not built for this publication yet; an operator runs papyrus system search-document rebuild --tenant {tenant} --write.")
            raise SearchNotBuilt("Search is not built on this site yet; an operator runs papyrus system search-document rebuild --write.")
        return store

    def _discover(self, principal, kind: str, query: str | None, filters: dict, sort: str, limit: int | None, next_token: str | None) -> dict:
        from .editorial_context import find_section
        from .command_runner import InvalidArgument
        from .search_document.query import discover

        store = self._search_store(principal, kind)
        if filters.get("language") is not None:
            if not isinstance(filters["language"], str) or not filters["language"].strip():
                raise InvalidArgument("Invalid argument: language.", field="language")
            filters["language"] = filters["language"].strip()
        if filters.get("section"):
            section = find_section(self.client, filters["section"])
            if not section:
                raise InvalidArgument(f"Invalid argument: section. No section is named {' '.join(str(filters['section']).split())[:80]!r}.", field="section")
            filters["section"] = section["id"]
        return discover(store.entries(kind), kind=kind, query=query, filters=filters, sort=sort, limit=limit or 20, next_token=next_token,
                        primary_language=primary_language_of(self.client) if kind == "stories" else "", document_updated_at=store.document_updated_at(kind))
