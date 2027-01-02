"""Use existing Reference/message factories and authoring APIs for a worker.

Editorial-session intake is owned by PR367; this adapter does not grant access,
fall back to IAM, update curation or fabricate classifier/feedback receipts.
"""
from __future__ import annotations

import json
import weakref

from .tenant_knowledge_keys import own_corpora
from .catalog import catalog_item_with_external_item_id, reference_attachment_records, reference_record
from .ids import hash_short, knowledge_corpus_id
from .monitoring import Monitor, SourceItem, canonical_url
from .reference_citation_stubs import is_machine_retired, restored_fields
from .reference_identity import IdentityIndex
from .records import apply_record_changes, build_record_changes


def _rule_text(rule) -> str:
    """The direct-routing rule in words for the editor's rationale line."""
    if not isinstance(rule, dict):
        return "every collected item"
    reasons = (["a watchlisted author"] if rule.get("authors") else []) \
        + [f"at least {rule[key]} {name}" for key, name in (("minLikes", "likes"), ("minDownloads", "downloads")) if rule.get(key) is not None]
    return " or ".join(reasons) if reasons else "matching the monitor's filters"


IDENTITY_LISTING_FIELDS = "id corpusId versionState versionNumber lineageId sourceUri captureState curationStatus createdAt"


def references_stored_at_exactly(address: str, matching_references: list[dict]) -> list[dict]:
    """Of several References that are one page under today's address rules, the ones stored at the page's own address, when they are one lineage.
    References saved under an older, narrower rule (the same page under a host's page controls) then stop a new arrival no longer."""
    stored_at_the_address = [row for row in matching_references if row.get("sourceUri") == address]
    return stored_at_the_address if len({row.get("lineageId") for row in stored_at_the_address}) == 1 else []


class ReferenceListing:
    """Every Reference row of a backend, read once and kept for the deliveries of one run.

    The identity gate needs to see the whole table to prove that an item is new, and a table is read 100 rows to a request, so reading it again for
    each of a run's deliveries (25 to 40 of them on a web monitor) costs that many times the table. A run reads it once; a row the run creates or
    changes is put into the copy as it happens, so one delivery sees the previous one. A row another writer adds meanwhile is not seen until the next
    run, and the id of a Reference is its address, so a second write of the same address still fails on the conditional create and reuses the row.

    Only the columns the identity gate reads are listed (``IDENTITY_LISTING_FIELDS``), and the gate's index is built once and kept up to date as rows are
    remembered, so a table of thousands of rows is neither held whole nor indexed again for each delivery. A caller that needs a matched Reference's other
    columns reads that one row.
    """

    def __init__(self, client) -> None:
        self._client = weakref.ref(client)
        self._rows: list | None = None
        self._identity_index: IdentityIndex | None = None
        self.reads = 0

    @property
    def client(self):
        """The client the listing reads through, held weakly: ``listing_for`` keeps the listing in a table keyed weakly by that client, and a listing that held its own key
        would keep the client, and every row it listed, for as long as the process lives."""
        client = self._client()
        if client is None:
            raise ReferenceError("the client of this listing is gone")
        return client

    def rows(self) -> list:
        if self._rows is None:
            self._rows = list(self.client.list_records("Reference", fields=IDENTITY_LISTING_FIELDS))
            self.reads += 1
        return self._rows

    def identity_index(self) -> IdentityIndex:
        if self._identity_index is None:
            self._identity_index = IdentityIndex(self.rows())
        return self._identity_index

    def remember(self, row: dict) -> None:
        """Put a row the run just created or changed into the copy, replacing the one with its id."""
        if self._rows is None:
            return
        for position, held in enumerate(self._rows):
            if held.get("id") == row.get("id"):
                if self._identity_index is not None:
                    self._identity_index.remove(held)
                    self._identity_index.add(row)
                self._rows[position] = row
                return
        self._rows.append(row)
        if self._identity_index is not None:
            self._identity_index.add(row)


_LISTINGS: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def listing_for(client) -> ReferenceListing | None:
    """The one ``ReferenceListing`` of this client, for a run that delivers many items through it; ``None`` for a client that cannot be tracked."""
    try:
        if client not in _LISTINGS:
            _LISTINGS[client] = ReferenceListing(client)
        return _LISTINGS[client]
    except TypeError:
        return None


class ReferenceIntake:
    def __init__(self, client, monitor: Monitor, *, auth_mode: str, persist=None, listing: ReferenceListing | None = None,
                 tenant_id: str | None = None, canonical_corpus_key: str | None = None):
        if auth_mode != "iam":
            raise ValueError("This Monitor worker requires explicitly configured IAM; editorial-session intake is owned by PR367. No IAM fallback.")
        # `tenant_id` is the tenant the publication names (its router entry's `tenantId`), or None. The client must be scoped to exactly that tenant:
        # a tenant client for a publication that names none, or for another tenant's, is refused, as is a plain client for a tenant publication.
        # Reference, KnowledgeCorpus and KnowledgeImportRun are not tenant models (tenancy.TENANT_MODELS), so under a tenant client they are
        # written and read exactly as without one; the tenant only has to match so the run never mixes one tenant's client with another's publication.
        if (client.endpoint.rstrip("/") != monitor.endpoint.rstrip("/")
                or (getattr(client, "tenant_id", None) or None) != (tenant_id or None)):
            raise ValueError("Monitor endpoint/tenant binding does not match the selected worker client")
        corpora = [r for r in own_corpora(client.list_records("KnowledgeCorpus"), tenant_id) if r.get("role") == "canonical"]
        if (len(corpora) != 1 or corpora[0].get("id") != monitor.corpus_id
                or knowledge_corpus_id({"key": canonical_corpus_key or monitor.publication}, tenant_id) != monitor.corpus_id):
            raise ValueError("Monitor binding requires the publication's single verified canonical KnowledgeCorpus")
        self.client, self.monitor = client, monitor
        self.listing = listing   # a run that delivers many items passes one, so the table is read once (see ReferenceListing); without it each delivery reads the table
        self.persist = persist or (lambda rows: apply_record_changes(client, build_record_changes(client, rows)))

    @staticmethod
    def _machine_decision_note(provenance: dict) -> str:
        """Editors see where a routed item came from: the machine decision recorded in the provenance."""
        decision = provenance.get("machineDecision")
        if not isinstance(decision, dict):
            return ""
        if decision.get("system") == "direct":
            return f" Delivered by the monitor's rule for this source ({_rule_text(decision.get('rule'))}); no machine relevance decision."
        return (f" Machine decision: {decision.get('system')} labelled {decision.get('output')} "
                f"{decision.get('label')} (decision {decision.get('decisionId')}, version {decision.get('version')}).")

    @staticmethod
    def _details_note(item: SourceItem) -> str:
        """For a source with structured details (a Hugging Face model), a short line an editor can scan."""
        d = item.details
        if not d:
            return ""
        if "query" in d:    # a web-search result
            return f" Found by the web search \u201c{d['query']}\u201d."
        if "modelId" not in d:    # a paper (a feed entry or a Hugging Face daily paper): the model fields below do not exist
            parts = [f"{d['upvotes']} upvotes on Hugging Face" if d.get("upvotes") is not None else None,
                     f"{d['comments']} comment{'' if d['comments'] == 1 else 's'}" if d.get("comments") else None]
            text = "; ".join(p for p in parts if p)
            return f" {text[:1].upper()}{text[1:]}." if text else ""
        parts = [d.get("pipelineTag"), f"license {d['license']}" if d.get("license") else None,
                 f"{d['likes']} likes", "built on " + ", ".join(b["modelId"] for b in d["baseModels"][:3]) if d.get("baseModels") else None]
        text = "; ".join(p for p in parts if p)
        return f" {text[:1].upper()}{text[1:]}." if text else ""

    def _discovery_fields(self, item: SourceItem, provenance: dict) -> dict:
        """What a delivery records on the Reference: the monitor, the source's structured details and, for a rule monitor, the rule."""
        decision = provenance.get("machineDecision")
        direct = isinstance(decision, dict) and decision.get("system") == "direct"
        return {"discoveredByMonitorId": self.monitor.id,
                "discoveryDetails": json.dumps(item.details, sort_keys=True) if item.details else None,
                **({"discoveryRule": json.dumps({"system": "direct", "rule": decision.get("rule")}, sort_keys=True)} if direct else {})}

    def __call__(self, item: SourceItem, provenance: dict, extra_records=None, *, reference_id=None, _trusted_selection=False,
                 selected_by: str | None = None, selected_how: str | None = None) -> dict:
        """`extra_records(reference)` may return more records for the same persist batch (the router's lab
        decision relation), so they land with the Reference or not at all.

        A trusted selection is a Reference a person chose (saved on the publication's own X account): it is created accepted with a human vote
        (`curationActorKind` human), recorded as `selected_by` with `selected_how` as its reason, and needs no relevance prediction."""
        if _trusted_selection and not (selected_by and selected_how):
            raise ValueError("A trusted selection names the person or account that chose it and how.")
        for key, value in self.monitor.binding.items():
            if provenance.get(key) != value:
                raise ValueError("Discovery provenance does not match the verified Monitor binding")
        if (provenance.get("sourceId") != item.source_id or provenance.get("fingerprint") != item.fingerprint
                or provenance.get("sourceItemUrl") != item.source_item_url):
            raise ValueError("Discovery provenance does not match the source item")
        matches = []
        addresses = {item.canonical_url}
        for alias in item.aliases:
            try:
                addresses.add(canonical_url(alias))
            except ValueError:
                continue
        if reference_id:
            selected = self.client.get_record("Reference", reference_id)
            if (not selected or selected.get("corpusId") != self.monitor.corpus_id
                    or selected.get("versionState") != "current" or selected.get("sourceUri") != item.canonical_url):
                raise ValueError("Selected Reference no longer matches the imported candidate")
            matches = [selected]
        listing = [] if reference_id else (self.listing.rows() if self.listing is not None else self.client.list_records("Reference"))
        for row in listing:
            if row.get("corpusId") != self.monitor.corpus_id or row.get("versionState") not in {None, "current"}:
                continue
            try:
                same = canonical_url(row.get("sourceUri") or "") in addresses
            except ValueError:
                same = False
            if same:
                matches.append(row)
        if len({row.get("lineageId") for row in matches}) > 1:
            matches = references_stored_at_exactly(item.canonical_url, matches) or matches
        if len({row.get("lineageId") for row in matches}) > 1:
            raise ValueError("Multiple canonical Reference lineages match; editorial resolution is required")
        identity_match = None
        if not matches and not reference_id:
            gate = self.listing.identity_index() if self.listing is not None else IdentityIndex(listing)
            identity_match = gate.existing_for({"sourceUri": item.canonical_url}, corpus_id=self.monitor.corpus_id) or next(
                (found for alias in item.aliases if (found := gate.existing_for({"sourceUri": alias}, corpus_id=self.monitor.corpus_id))), None)
            if identity_match:
                matches = [identity_match]
        if matches and _trusted_selection:
            return {"createdAccepted": False}
        source = catalog_item_with_external_item_id({
            "source_uri": item.canonical_url, "title": item.title, "media_type": item.media_type,
            "published_at": item.published_at, "retrieved_at": provenance["observedAt"],
            "curation_status": "accepted" if _trusted_selection else "pending",
            "ingestion_rationale": "Selected for the newsroom by an editor." if _trusted_selection else
                f"Discovered through {self.monitor.source_name} Monitor {self.monitor.id} for {self.monitor.publication}; pending human review. {item.source_item_url}"
                + self._details_note(item) + self._machine_decision_note(provenance),
        })
        context = {"corpusId": self.monitor.corpus_id,
                   "importRunId": "monitor-" + hash_short([self.monitor.binding, item.source_id, item.fingerprint]),
                   "now": provenance["observedAt"], "actor": "papyrus-monitoring-worker"}
        if matches:
            reference = max(matches, key=lambda row: row.get("versionNumber") or 1)
            if self.listing is not None and not reference_id:
                reference = self.client.get_record("Reference", reference["id"]) or reference
        else:
            proposed = reference_record(source, context)["expected"]
            # The catalog factory builds an import intermediate. Canonical Reference
            # has no metadata column; the monitor and the source's details ride on the Reference itself.
            proposed.pop("metadata", None)
            if _trusted_selection:
                from .reference_vote import HUMAN, vote_fields

                proposed.update(curationStatusUpdatedBy=selected_by, curationStatusReason=selected_how, **vote_fields(HUMAN))
            else:
                proposed.update(self._discovery_fields(item, provenance))
            try:
                # Normal model create is conditional on absent identity; never upsert
                # a Reference, which could reset another worker's human curation.
                self.client.create_record("Reference", proposed)
            except Exception as error:
                if "ConditionalCheckFailed" not in str(error) and "already exists" not in str(error):
                    raise
                existing = self.client.get_record("Reference", proposed["id"])
                if (not existing or existing.get("corpusId") != self.monitor.corpus_id
                        or canonical_url(existing.get("sourceUri") or "") != item.canonical_url):
                    raise
                if _trusted_selection:
                    return {"createdAccepted": False}
            reference = self.client.get_record("Reference", proposed["id"])
            if not reference or reference.get("corpusId") != self.monitor.corpus_id:
                raise ValueError("Reference creation has no verified persisted readback")
            if self.listing is not None:
                self.listing.remember(reference)
        restored = False
        if matches and reference.get("corpusId") == self.monitor.corpus_id and is_machine_retired(reference):
            # The one exception to "never touch curation": a citation stub the machine archived (reference_citation_stubs.py) returns to
            # pending when a monitor finds the paper, so it enters the feeds. The row is read again so a person's archive or reopen in the
            # meantime wins; rejected, or archived by anyone else, never matches is_machine_retired and stays as it is.
            current = self.client.get_record("Reference", reference["id"])
            if is_machine_retired(current):
                fields = restored_fields(current, now=provenance["observedAt"])
                self.client.update_record("Reference", {"id": current["id"], **fields})
                reference, restored = {**current, **fields}, True
                if self.listing is not None:
                    self.listing.remember(reference)
        if matches and (not identity_match or identity_match.get("corpusId") == self.monitor.corpus_id):
            # A Reference some monitor already delivered keeps its first monitor; a new revision of the same source item
            # refreshes the stored details. Only these fields are written, so human curation is never touched.
            fields = self._discovery_fields(item, provenance)
            if not reference.get("discoveredByMonitorId"):
                self.client.update_record("Reference", {"id": reference["id"], **fields})
            elif reference.get("discoveredByMonitorId") == self.monitor.id and item.details:
                self.client.update_record("Reference", {"id": reference["id"], "discoveryDetails": fields["discoveryDetails"]})

        run = {"modelName": "KnowledgeImportRun", "expected": {
            "id": context["importRunId"], "corpusId": self.monitor.corpus_id,
            "importKind": "monitor-discovery", "corpusImportKindKey": f"{self.monitor.corpus_id}#monitor-discovery",
            "status": "imported", "generatedAt": provenance["observedAt"], "importedAt": provenance["observedAt"],
            "itemCount": 1, "referenceCount": 1, "relationCount": 0, "warningCount": 0,
        }}
        extras = list(extra_records(reference)) if extra_records else []
        attachments = [] if identity_match else reference_attachment_records(source, reference, context)
        self.persist([run, *attachments, *extras])
        if _trusted_selection:
            return {"createdAccepted": True, "referenceId": reference["id"]}
        return {"referenceId": reference["id"], "referenceLineageId": reference["lineageId"],
                "referenceVersion": reference.get("versionNumber") or 1,
                "referenceReused": bool(matches), **({"identityMatched": True} if identity_match else {}),
                **({"referenceRestored": True} if restored else {})}
