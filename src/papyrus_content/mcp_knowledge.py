"""The knowledge commands: proposals (Concepts, topic clusters and relations to approve or reject), Concepts, sections and relations.

These are the handlers of ``papyrus knowledge proposals|concepts|sections|relations``. They are composed into ``StaffReads`` (``command_runner.py``) and reached
through the grammar only. A review is worked out as small patches by the ``knowledge_snapshot`` review modules and written through the site's
``applyKnowledgeReview`` mutation on the signed-in lane (``knowledge_snapshot.review_writes``), which refuses a patch when the row has changed since the
revision the caller read. Merging Concepts moves rows the site's review mutation cannot move, so it runs on the command line with AWS credentials only.

This module must stay light: it never imports ``knowledge_snapshot.commands`` (yaml, projection) on the hosted path. Imports from ``command_runner`` are inside
the functions, because ``command_runner`` imports this module while it is still being defined.
"""
from __future__ import annotations

from datetime import datetime, timezone

from . import request_meter

PROPOSAL_FORMS = "concept:<node key>, relation:<relation id> or cluster:<proposal id>"
DEFAULT_PAGE = 25
STALE = "The proposal changed. Read it again with knowledge proposals show and retry."
MERGE_NEXT = "Rebuild the registry and snapshot, then run the wiki sync; the duplicate's page is left as it is."


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _page(rows: list[dict], limit: int | None, token: str | None) -> tuple[list[dict], str | None]:
    from .command_runner import InvalidArgument

    try:
        start = int(token) if token is not None else 0
    except ValueError:
        start = -1
    if start < 0:
        raise InvalidArgument("Invalid argument: nextToken.", field="nextToken")
    size = limit or DEFAULT_PAGE
    shown = rows[start:start + size]
    return shown, str(start + size) if start + size < len(rows) else None


class StaffKnowledge:
    """Knowledge handlers for ``StaffReads``."""

    # --- reading a proposal -------------------------------------------------------------------------------------------------------------------

    def _knowledge_actor(self, principal, actor: str | None, reason: str | None = None):
        from .knowledge_snapshot.actors import ActorError, Actor, clean_reason
        from .command_runner import InvalidArgument

        kind = actor or ("ai" if principal.is_agent else "human")
        if principal.is_agent and kind != "ai":
            raise InvalidArgument("An agent records its decisions as ai.", field="actor")
        try:
            return Actor(actor=kind, name=None, on=_today(), reason=clean_reason(reason))
        except ActorError as error:
            raise InvalidArgument(str(error), field="reason") from None

    def _split(self, identifier: str) -> tuple[str, str]:
        from .command_runner import InvalidArgument

        kind, _, rest = identifier.partition(":")
        if kind not in ("concept", "relation", "cluster") or not rest.strip():
            raise InvalidArgument(f"Invalid argument: id. Name a proposal as {PROPOSAL_FORMS}.", field="id")
        return kind, rest.strip()

    def _node(self, identifier: str) -> dict:
        """The one current Concept a node key, id or lineage id names, found through the indexes (never a table scan)."""
        from .command_runner import InvalidArgument, NotFound, _shown

        found: dict[str, dict] = {}
        row = self.client.get_record("SemanticNode", identifier)
        for candidate in ([row] if row else []) + list(self.client.list_by_index("semanticNodesByNodeKey", identifier)) + list(self.client.list_by_index("semanticNodesByLineage", identifier)):
            if candidate.get("versionState", "current") == "current":
                found[candidate["id"]] = candidate
        if not found:
            raise NotFound(f"Concept {_shown(identifier)} was not found. Name it by node key, id or lineage id.")
        if len(found) > 1:
            raise InvalidArgument(f"{_shown(identifier)} names more than one Concept; use its node key.", field="concept")
        return next(iter(found.values()))

    def _cluster(self, proposal_id: str) -> dict:
        from .knowledge_snapshot.cluster_records import CLUSTER_KIND
        from .command_runner import NotFound, _shown

        row = self.client.get_record("SteeringProposal", proposal_id)
        if not row or row.get("proposalKind") != CLUSTER_KIND:
            raise NotFound(f"Topic cluster {_shown(proposal_id)} was not found.")
        return row

    def _relation(self, relation_id: str) -> dict:
        from .knowledge_snapshot.relation_review import is_node_relation
        from .command_runner import NotFound, _shown

        row = self.client.get_record("SemanticRelation", relation_id)
        if not row or not is_node_relation(row):
            raise NotFound(f"Relation {_shown(relation_id)} was not found.")
        return row

    @staticmethod
    def _concept_row(node: dict) -> dict:
        return {"id": f"concept:{node.get('nodeKey')}", "kind": "concept", "status": node.get("status"), "title": node.get("displayName"), "nodeKind": node.get("nodeKind"),
                "revision": node.get("updatedAt")}

    @staticmethod
    def _cluster_row(row: dict) -> dict:
        from .knowledge_snapshot.cluster_records import decode_metadata

        metadata = decode_metadata(row.get("summary")) or {}
        return {"id": f"cluster:{row['id']}", "kind": "cluster", "status": row.get("status"), "title": row.get("displayName"), "topTerms": metadata.get("topTerms") or [],
                "memberCount": metadata.get("memberCount"), "revision": row.get("updatedAt")}

    @staticmethod
    def _relation_row(row: dict) -> dict:
        from .knowledge_snapshot.relation_review import review_state

        return {"id": f"relation:{row['id']}", "kind": "relation", "predicate": row.get("predicate"), "subjectLineageId": row.get("subjectLineageId"),
                "objectLineageId": row.get("objectLineageId"), "state": review_state(row), "revision": row.get("updatedAt")}

    def _node_relation_rows(self, principal, concept: str | None, every: bool = False) -> list[dict]:
        """The relations between Concepts: those of one Concept, or (``--all``, on the command line only) of every accepted Concept."""
        from .knowledge_snapshot.loaders import relations_of_nodes
        from .knowledge_snapshot.relation_review import is_node_relation
        from .command_runner import InvalidArgument

        if concept:
            return [row for row in relations_of_nodes(self.client, [self._node(concept)]) if is_node_relation(row)]
        if not (every and principal.is_operator):
            raise InvalidArgument("Name a Concept with --concept: relations are listed for one Concept at a time here (the command line also takes --all).", field="concept")
        from .knowledge_snapshot.commands import _node_relations   # the command line only: this import is heavy

        return _node_relations(self.client)

    def knowledge_proposals_list(self, principal, *, kind: str = "concept", status: str = "proposed", concept: str | None = None, importRun: str | None = None,
                                 limit: int | None = None, nextToken: str | None = None, all: bool = False) -> dict:
        from .knowledge_snapshot.cluster_records import CLUSTER_KIND, decode_metadata
        from .knowledge_snapshot.loaders import current_nodes
        from .knowledge_snapshot.page_answer import page_order_key

        self._reference_scope()
        if kind == "concept":
            wanted = {"proposed": "generated"}.get(status, status)
            with request_meter.sweep("knowledge-proposals"):   # no index lists nodes by status: --import-run narrows it to one run's nodes
                nodes = self.client.list_semantic_nodes_by_import_run_and_node_key(importRun) if importRun else self.client.list_records("SemanticNode")
            rows = [row for row in current_nodes(nodes) if (status == "all" or row.get("status") == wanted) and (not importRun or row.get("importRunId") == importRun)]
            rows.sort(key=page_order_key)
            items = [self._concept_row(row) for row in rows]
        elif kind == "cluster":
            with request_meter.sweep("knowledge-proposals"):
                every_proposal = self.client.list_records("SteeringProposal")
            rows = [row for row in every_proposal
                    if row.get("proposalKind") == CLUSTER_KIND and decode_metadata(row.get("summary")) is not None and (status == "all" or row.get("status") == status)]
            rows.sort(key=lambda row: (str(row.get("displayName") or "").casefold(), row["id"]))
            items = [self._cluster_row(row) for row in rows]
        else:
            from .knowledge_snapshot.relation_review import review_state

            relations = [row for row in self._node_relation_rows(principal, concept, bool(all)) if status == "all" or review_state(row) == status]
            relations.sort(key=lambda row: (str(row.get("predicate")), row["id"]))
            items = [self._relation_row(row) for row in relations]
        shown, token = _page(items, limit, nextToken)
        return {"proposals": shown, "total": len(items), "nextToken": token}

    def knowledge_proposal_get(self, principal, *, id: str) -> dict:
        from .knowledge_snapshot.actors import decode_review
        from .knowledge_snapshot.cluster_records import decode_metadata
        from .knowledge_snapshot.loaders import relations_of_nodes
        from .knowledge_snapshot.publish_run import is_extractor_mention, json_object

        self._reference_scope()
        kind, rest = self._split(id)
        if kind == "concept":
            node = self._node(rest)
            mentions = [row for row in relations_of_nodes(self.client, [node]) if is_extractor_mention(row)]
            confirmed = [row for row in mentions if json_object(row.get("metadata")).get("confirmed") is True]
            marks = decode_review(node.get("changeReason"))
            return {"proposal": {**self._concept_row(node), "nodeKey": node.get("nodeKey"), "lineageId": node.get("lineageId") or node["id"], "aliases": node.get("aliases") or [],
                                 "description": node.get("description"), "acceptedBy": marks.accepted_by.to_dict() if marks.accepted_by else None,
                                 "rejectedBy": marks.rejected_by.to_dict() if marks.rejected_by else None},
                    "evidence": {"confirmedMentions": len(confirmed), "unconfirmedMentions": len(mentions) - len(confirmed),
                                 "affected": [{"kind": row.get("subjectKind"), "lineageId": row.get("subjectLineageId")} for row in mentions[:20]]}}
        if kind == "relation":
            from .entity_labels.lookup import current_node
            from .knowledge_snapshot.relation_review import review_state

            row = self._relation(rest)
            metadata = json_object(row.get("metadata"))
            names = {}
            for side in ("subject", "object"):
                found = current_node(self.client, str(row.get(f"{side}LineageId")))
                names[side] = (found or {}).get("displayName")
            return {"proposal": {**self._relation_row(row), "subjectName": names["subject"], "objectName": names["object"]},
                    "evidence": {"explanation": metadata.get("evidence"), "subtype": metadata.get("subtype"), "provenance": metadata.get("provenance"),
                                 "confirmed": review_state(row) == "accepted"}}
        proposal = self._cluster(rest)
        metadata = decode_metadata(proposal.get("summary")) or {}
        return {"proposal": {**self._cluster_row(proposal), "description": proposal.get("description")},
                "evidence": {key: metadata.get(key) for key in ("clusterUid", "event", "topTerms", "memberCount", "earliestPublishedAt", "firstSeen", "weeklySeries", "acceptedBy")}}

    # --- reviewing -------------------------------------------------------------------------------------------------------------------------------

    def _check_revision(self, row: dict, expected: str) -> None:
        from .command_runner import StaleRevision

        if row.get("updatedAt") != expected:
            raise StaleRevision(STALE)

    def _apply(self, patches: list[dict], row_id: str, revision: str) -> dict:
        """Write the patches. The one on the row that was read carries the revision, so the site refuses it when the row has moved since."""
        from .knowledge_snapshot.review_writes import apply_knowledge_patches
        from .command_runner import StaleRevision

        if not patches:
            return {"applied": 0}
        sent = [{**patch, "expected": {**patch["expected"], "expectedUpdatedAt": revision}} if patch["expected"].get("id") == row_id else patch for patch in patches]
        try:
            answer = apply_knowledge_patches(self.client, sent)
        except ValueError as error:
            if "stale_revision" in str(error):
                raise StaleRevision(STALE) from None
            raise
        return {"applied": int(answer.get("applied") or 0)}

    def _review_concept(self, principal, identifier: str, revision: str, *, accept: bool, actor: str | None, reason: str | None = None) -> dict:
        """Adopt (accept) or reject one Concept. Accepting also confirms the links the extractor found to it: the reviewer has said the Concept is real."""
        from .knowledge_snapshot.entity_review import EntityReviewError, accept_patches, reject_patches
        from .knowledge_snapshot.loaders import relations_of_nodes
        from .knowledge_snapshot.publish_run import is_extractor_mention
        from .command_runner import InvalidArgument

        node = self._node(identifier)
        self._check_revision(node, revision)
        who = self._knowledge_actor(principal, actor, None if accept else reason)
        try:
            if accept:
                mentions = [row for row in relations_of_nodes(self.client, [node]) if is_extractor_mention(row)]
                patches = accept_patches(node, mentions, actor=who, now=_now())
            else:
                patches = reject_patches(node, actor=who, now=_now())
        except EntityReviewError as error:
            raise InvalidArgument(str(error)) from None
        return {"node": node, **self._apply(patches, node["id"], revision)}

    def knowledge_proposal_approve(self, principal, *, id: str, expectedRevision: str, name: str | None = None, actor: str | None = None) -> dict:
        from .knowledge_snapshot.cluster_review import ClusterReviewError, accept_cluster_patches
        from .knowledge_snapshot.relation_review import RelationReviewError, accept_relation_patches
        from .command_runner import InvalidArgument

        self._reference_scope()
        kind, rest = self._split(id)
        if name is not None and kind != "cluster":
            raise InvalidArgument("Invalid argument: name. Only a topic cluster is named when it is approved.", field="name")
        if kind == "concept":
            applied = self._review_concept(principal, rest, expectedRevision, accept=True, actor=actor)
        elif kind == "relation":
            row = self._relation(rest)
            self._check_revision(row, expectedRevision)
            try:
                applied = self._apply(accept_relation_patches(row, self._knowledge_actor(principal, actor), now=_now()), row["id"], expectedRevision)
            except RelationReviewError as error:
                raise InvalidArgument(str(error)) from None
        else:
            proposal = self._cluster(rest)
            self._check_revision(proposal, expectedRevision)
            try:
                applied = self._apply(accept_cluster_patches(proposal, name, self._knowledge_actor(principal, actor), now=_now()), proposal["id"], expectedRevision)
            except ClusterReviewError as error:
                raise InvalidArgument(str(error)) from None
        return {"proposal": self.knowledge_proposal_get(principal, id=id)["proposal"], "applied": applied["applied"]}

    def knowledge_proposal_reject(self, principal, *, id: str, expectedRevision: str, reason: str | None = None, actor: str | None = None) -> dict:
        from .knowledge_snapshot.cluster_review import ClusterReviewError, reject_cluster_patches
        from .knowledge_snapshot.relation_review import RelationReviewError, reject_relation_patches
        from .command_runner import InvalidArgument

        self._reference_scope()
        kind, rest = self._split(id)
        if kind == "concept":
            applied = self._review_concept(principal, rest, expectedRevision, accept=False, actor=actor, reason=reason)
        elif kind == "relation":
            row = self._relation(rest)
            self._check_revision(row, expectedRevision)
            try:
                applied = self._apply(reject_relation_patches(row, self._knowledge_actor(principal, actor, reason), now=_now()), row["id"], expectedRevision)
            except RelationReviewError as error:
                raise InvalidArgument(str(error)) from None
        else:
            proposal = self._cluster(rest)
            self._check_revision(proposal, expectedRevision)
            who = self._knowledge_actor(principal, actor, reason)
            try:
                applied = self._apply(reject_cluster_patches(proposal, who, now=_now(), reason=who.reason), proposal["id"], expectedRevision)
            except ClusterReviewError as error:
                raise InvalidArgument(str(error)) from None
        return {"proposal": self.knowledge_proposal_get(principal, id=id)["proposal"], "applied": applied["applied"]}

    # --- Concepts --------------------------------------------------------------------------------------------------------------------------------

    def knowledge_concept_related(self, principal, *, concept: str, limit: int | None = None) -> dict:
        from .link_suggestions import related_concepts
        from .command_runner import InvalidArgument

        self._reference_scope()
        try:
            return related_concepts(self.client, concept, limit=limit or 15)
        except ValueError as error:
            raise InvalidArgument(str(error).splitlines()[0], field="concept") from None

    def knowledge_concept_adopt(self, principal, *, concept: str, expectedRevision: str, actor: str | None = None) -> dict:
        self._reference_scope()
        applied = self._review_concept(principal, concept, expectedRevision, accept=True, actor=actor)
        node = self._node(applied["node"]["id"])
        return {"concept": self._concept_row(node), "applied": applied["applied"]}

    # --- creating and describing a Concept, and giving it a page: the editor's own work, on the signed-in lane (no AWS) ---------------------------------

    def _concept(self, identifier: str) -> dict:
        """The one accepted Concept a node key, hashtag, name or alias names, exactly, as its current row."""
        from .command_runner import InvalidArgument
        from .concept_tags import resolve_concept_exact

        try:
            found = resolve_concept_exact(self.client, identifier)
        except ValueError as error:
            raise InvalidArgument(str(error).splitlines()[0], field="concept") from None
        return self._node(found["id"])

    def _write_concept(self, node: dict, build, principal, actor: str | None) -> dict:
        """Apply the review patches ``build(node, who)`` makes as one write on the Concept row; returns the node as it stands afterwards."""
        from .knowledge_snapshot.entity_review import EntityReviewError
        from .command_runner import InvalidArgument

        who = self._knowledge_actor(principal, actor)
        try:
            patches = build(node, who)
        except EntityReviewError as error:
            raise InvalidArgument(str(error)) from None
        folded: dict = {}
        for patch in patches:
            folded.update(patch["expected"])
        if folded:
            self._apply([{"modelName": "SemanticNode", "expected": {**folded, "id": node["id"]}}], node["id"], node["updatedAt"])
        return self._node(node["id"])

    def _create_of_a_kind(self, principal, *, name: str, kind: str, aliases: str | None, description: str | None, actor: str | None, distinct_from: str | None = None) -> dict:
        """A person, organization or other kind of Concept: the site's own operation makes it (it holds the rights an editor's token lacks), with the operator command's checks."""
        from .command_runner import InvalidArgument
        from .story_operations import call_story_operation

        who = self._knowledge_actor(principal, actor)
        given = {"aliases": aliases, "description": description, "distinctFrom": distinct_from, "actorKind": who.actor, "actorName": who.name}
        # An argument the operation does not need is left out: it refuses an empty text ("aliases is a non-empty text"), so sending "" for a Concept with no other names failed every call.
        answer = call_story_operation(self.client, "concept_create", {"name": name, "kind": kind, **{key: value for key, value in given.items() if isinstance(value, str) and value.strip()}})
        if answer.get("ok") is False:
            error = (answer.get("errors") or [{}])[0]
            raise InvalidArgument(str(error.get("message") or "The site refused to create the Concept."))
        node = answer["concept"]
        return {"concept": node, "created": answer.get("created"), "ambiguous": answer.get("ambiguous") or [],
                "next": f"Give it a page and tag a Story: papyrus knowledge concepts set-page {node['nodeKey']} --set yes; papyrus stories concepts link STORY --concept {node['nodeKey']}"}

    def knowledge_concept_create(self, principal, *, name: str, kind: str | None = None, aliases: str | None = None, description: str | None = None, actor: str | None = None, distinctFrom: str | list | None = None) -> dict:
        """Create an accepted Concept (or find the one that has the name), with its other names and its description. An editor's own Concept goes through the site's mutation; another kind through the site's operation. ``distinctFrom`` names the Concepts a near-duplicate warning flagged that this one is different from (node keys, a list or separated by semicolons)."""
        if kind and kind.strip() and kind.strip() != "editor_concept":
            self._reference_scope()
            joined = "; ".join(distinctFrom) if isinstance(distinctFrom, list) else distinctFrom
            return self._create_of_a_kind(principal, name=name, kind=kind.strip(), aliases=aliases, description=description, actor=actor, distinct_from=joined)
        from .command_runner import InvalidArgument
        from .concept_tags import ACCEPTED
        from .entity_labels.lookup import find_concepts
        from .knowledge_snapshot.entity_add import clean_aliases
        from .knowledge_snapshot.entity_review import EntityReviewError, alias_patches, describe_patches
        from .knowledge_snapshot.keys import contains_email
        from .signed_in_concepts import create_editor_concept

        self._reference_scope()
        typed = " ".join(name.split())
        if contains_email(typed):
            raise InvalidArgument("A Concept's name must not hold an email address.", field="name")
        try:
            extra = clean_aliases([part for part in (aliases or "").split(";") if part.strip()], typed)
        except EntityReviewError as error:
            raise InvalidArgument(str(error), field="aliases") from None
        held = [row for row in find_concepts(self.client, typed) if row.get("status") == ACCEPTED]
        if len(held) > 1:
            raise InvalidArgument(f"{typed!r} already names more than one Concept: " + ", ".join(sorted(str(row.get("nodeKey")) for row in held)) + ". Use one of them.", field="name")
        for alias in extra:
            owners = [row for row in find_concepts(self.client, alias) if row.get("status") == ACCEPTED and (not held or row["id"] != held[0]["id"])]
            if owners:
                raise InvalidArgument(f"The alias {alias!r} already names {owners[0].get('nodeKey')}; add it there, or merge the two Concepts.", field="aliases")
        if held:
            node, created = self._node(held[0]["id"]), False
        else:
            made = create_editor_concept(self.client, typed)
            node, created = self._node(made["lineageId"]), True

        def build(row, who):
            patches, current = [], dict(row)
            for alias in extra:
                for patch in alias_patches(current, alias, [], actor=who, now=_now()):
                    patches.append(patch)
                    current.update(patch["expected"])
            if description and description.strip():
                patches += describe_patches(current, description, actor=who, now=_now())
            return patches

        node = self._write_concept(node, build, principal, actor)
        return {"concept": {**self._concept_row(node), "nodeKey": node.get("nodeKey"), "aliases": node.get("aliases") or [], "description": node.get("description")},
                "created": created, "next": f"Give it a page and tag a Story: papyrus knowledge concepts set-page {node.get('nodeKey')} --set yes; papyrus stories concepts link STORY --concept {node.get('nodeKey')}"}

    def knowledge_concept_describe(self, principal, *, concept: str, text: str, actor: str | None = None) -> dict:
        from .knowledge_snapshot.entity_review import describe_patches

        self._reference_scope()
        node = self._write_concept(self._concept(concept), lambda row, who: describe_patches(row, text, actor=who, now=_now()), principal, actor)
        return {"concept": {**self._concept_row(node), "description": node.get("description")}, "next": f"The page uses the words once they are published: papyrus knowledge concepts publish-page {node.get('nodeKey')}"}

    def knowledge_concept_accept_description(self, principal, *, concept: str, actor: str | None = None) -> dict:
        from .knowledge_snapshot.entity_review import accept_description_patches

        self._reference_scope()
        node = self._write_concept(self._concept(concept), lambda row, who: accept_description_patches(row, actor=who, now=_now()), principal, actor)
        return {"concept": {**self._concept_row(node), "description": node.get("description")}}

    def _publish_page(self, node: dict) -> dict:
        from .command_runner import InvalidArgument, ToolForbidden
        from .story_operations import call_story_operation

        answer = call_story_operation(self.client, "concept_publish_page", {"concept": node["nodeKey"]})
        if answer.get("ok") is False:
            error = (answer.get("errors") or [{}])[0]
            raise InvalidArgument(str(error.get("message") or "The site refused to publish the page."))
        return {key: value for key, value in answer.items() if key != "ok"}

    def knowledge_concept_set_page(self, principal, *, concept: str, set: str, actor: str | None = None) -> dict:
        """yes gives the Concept a public page and publishes it now; no takes the page decision away (a live page stays until it is retired); machine hands it back to the extractor."""
        from .knowledge_snapshot.entity_review import page_decision_patches
        from .command_runner import InvalidArgument

        choices = {"yes": True, "no": False, "machine": None}
        if set not in choices:
            raise InvalidArgument("set is yes, no or machine.", field="set")
        self._reference_scope()
        node = self._write_concept(self._concept(concept), lambda row, who: page_decision_patches(row, choices[set], actor=who, now=_now()), principal, actor)
        out: dict = {"concept": self._concept_row(node), "page": set}
        if set == "yes":
            out["published"] = self._publish_page(node)
        return out

    def knowledge_concept_publish_page(self, principal, *, concept: str) -> dict:
        """Write the Concept's page from its current words and publish it (the site does the writing, with the site's own rights)."""
        self._reference_scope()
        node = self._concept(concept)
        return {"concept": self._concept_row(node), "published": self._publish_page(node)}

    def _concept_structure(self, principal, operation: str, arguments: dict, direct) -> dict:
        """A merge or a kind change, which move rows an editor's token cannot write. A signed-in session (a person's, or an agent working in it) asks the site's own function, which checks the
        editor; AWS credentials (``--auth iam``) write directly. Either way one plan (``concept_structure``) decides the change."""
        from .command_runner import InvalidArgument
        from .concept_structure import ConceptStructureError
        from .signed_in_concepts import on_signed_in_lane

        if on_signed_in_lane(self.client) or not principal.is_operator:
            return self._story_operation(principal, operation, arguments)
        self._reference_scope()
        try:
            return direct()
        except ConceptStructureError as error:
            if str(error).startswith("The Concept changed"):
                from .command_runner import StaleRevision

                raise StaleRevision(str(error)) from None
            raise InvalidArgument(str(error)) from None

    def knowledge_concept_merge(self, principal, *, duplicate: str, into: str, expectedRevision: str, dryRun: bool = False) -> dict:
        """Merge a duplicate Concept into the one that stays: the site's function for a signed-in editor (a person or an agent in that session), or directly with AWS credentials."""
        from .concept_structure import merge_concepts

        return self._concept_structure(principal, "merge_concepts", {"duplicate": duplicate, "into": into, "expectedRevision": expectedRevision, "dryRun": bool(dryRun)},
                                       lambda: merge_concepts(self.client, duplicate, into, expectedRevision, dry_run=bool(dryRun)))

    def knowledge_concept_change_kind(self, principal, *, concept: str, kind: str, dryRun: bool = False) -> dict:
        """Give a Concept another kind: the site's function for a signed-in editor, or directly with AWS credentials."""
        from .concept_structure import change_concept_kind

        return self._concept_structure(principal, "change_concept_kind", {"concept": concept, "kind": kind, "dryRun": bool(dryRun)},
                                       lambda: change_concept_kind(self.client, concept, kind, dry_run=bool(dryRun)))

    # --- sections ---------------------------------------------------------------------------------------------------------------------------------

    @staticmethod
    def _section_row(row: dict) -> dict:
        from .section_ids import slug_of

        return {"id": row.get("id"), "title": row.get("title"), "shortTitle": row.get("shortTitle"), "type": row.get("type"),
                "enabled": row.get("enabled") is not False and row.get("enabledStatus") != "disabled", "sortOrder": row.get("sortOrder"),
                "slug": slug_of(str(row.get("id") or "").split("#")[-1])}

    def knowledge_sections_list(self, principal, *, includeDisabled: bool = False) -> dict:
        from .reference_section import available_sections, sections_of

        self._reference_scope()
        rows = sections_of(self.client)
        shown = sorted(rows, key=lambda row: (row.get("sortOrder") or 0, str(row.get("id")))) if includeDisabled else available_sections(rows)
        return {"sections": [self._section_row(row) for row in shown]}

    def _find_section(self, section: str) -> dict:
        """The section a slug, id or name means, found through the enabled-status index (never a table scan)."""
        from .command_runner import InvalidArgument, NotFound, _shown
        from .reference_section import available_sections, sections_of
        from .section_ids import match_section

        self._reference_scope()
        rows = sections_of(self.client)
        try:
            found = match_section(rows, section)
        except ValueError as error:
            raise InvalidArgument(str(error), field="section") from None
        if found is None:
            names = ", ".join(str(row.get("id")) for row in available_sections(rows)) or "none"
            raise NotFound(f"Section {_shown(section)} was not found. Available sections: {names}.")
        self._reference_belongs(found)
        return dict(found)

    def knowledge_section_get(self, principal, *, section: str) -> dict:
        found = self._find_section(section)
        return {"section": {**{key: value for key, value in found.items() if value is not None}, **self._section_row(found), "revision": found.get("updatedAt")}}

    def knowledge_section_create(self, principal, *, id: str, title: str, editorialMission: str, editorialPolicy: str, shortTitle: str | None = None,
                                 type: str = "canonical", sortOrder: int | None = None, enabled: bool = False) -> dict:
        """Create a section. It starts hidden (enabled false) unless asked, so a new section changes nothing a reader sees until someone turns it on."""
        import re

        from .command_runner import InvalidArgument
        from .newsroom_sections import build_newsroom_section_records, normalize_newsroom_section_seed
        from .reference_section import sections_of
        from .section_ids import slug_of

        self._reference_scope()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", id):
            raise InvalidArgument("Invalid argument: id. Use lowercase letters, digits and hyphens, starting with a letter or digit.", field="id")
        rows = sections_of(self.client)
        prefixes = {str(row.get("id")).rpartition("#")[0] for row in rows if "#" in str(row.get("id"))}
        bare = [row for row in rows if "#" not in str(row.get("id"))]
        section_id = f"{next(iter(prefixes))}#{id}" if len(prefixes) == 1 and not bare else id
        taken = [row for row in rows if row.get("id") == section_id or slug_of(str(row.get("id")).split("#")[-1]) == id
                 or str(row.get("title") or "").strip().casefold() == title.strip().casefold()]
        if taken:
            raise InvalidArgument(f"A section like that already exists ({taken[0].get('id')}).", field="id")
        try:
            seed = normalize_newsroom_section_seed({
                "id": section_id, "title": title, "shortTitle": shortTitle or title, "type": type, "editorialMission": editorialMission, "editorialPolicy": editorialPolicy,
                "enabled": bool(enabled), "sortOrder": sortOrder or max([int(row.get("sortOrder") or 0) for row in rows] + [0]) + 1,
            }, len(rows), "knowledge sections create")
        except ValueError as error:
            raise InvalidArgument(str(error)) from None
        record = build_newsroom_section_records([seed])[0]["expected"]
        if getattr(self.client, "tenant_id", None):
            record["tenantId"] = self.client.tenant_id
        try:
            self.client.create_record("NewsroomSection", record)
        except RuntimeError as error:
            if "ConditionalCheckFailed" in str(error) or "conditional request failed" in str(error).lower():
                raise InvalidArgument("A section like that already exists.", field="id") from None
            raise
        return {"section": self._section_row(record), "note": "" if record["enabled"] else "The section is hidden. Turn it on when it is ready."}

    def _section_text_file(self, name: str) -> str | None:
        """The text of a file the command line named for a section field (``--editorial-policy-file``); a hosted tool has none and takes the text itself."""
        from .command_runner import InvalidArgument

        path = (getattr(self, "local_inputs", None) or {}).get(name)
        if path is None:
            return None
        try:
            from pathlib import Path

            return Path(path).read_text(encoding="utf-8")
        except OSError as error:
            raise InvalidArgument(f"Cannot read {path}: {error.strerror or error}.", field=name) from None

    def knowledge_section_update(self, principal, *, id: str, editorialMission: str | None = None, editorialPolicy: str | None = None, assignmentGuidance: str | None = None,
                                 killCriteria: str | None = None, enabled: bool | None = None, dryRun: bool = False) -> dict:
        """Change a section's mission, policy, assignment guidance, kill criteria or whether it shows. Only the fields given change; text that equals what is stored is not a
        change. Empty guidance or kill criteria clears it; mission and policy can never be empty. ``dryRun`` reports the changes and writes nothing."""
        from .command_runner import InvalidArgument
        from .publishing import utc_now_iso
        from .section_editing import plan_section_update, section_update_payload

        current = self._find_section(id)
        given = {"editorialMission": editorialMission, "editorialPolicy": editorialPolicy, "assignmentGuidance": assignmentGuidance, "killCriteria": killCriteria}
        for field in given:
            from_file = self._section_text_file(f"{field}File")
            if from_file is not None:
                if given[field] is not None:
                    raise InvalidArgument(f"Give {field} or {field}File, not both.", field=field)
                given[field] = from_file
        try:
            changes = plan_section_update(current, given, enabled)
        except ValueError as error:
            raise InvalidArgument(str(error)) from None
        shown = [{"field": field, "before": current.get(field), "after": value} for field, value in changes.items()]
        answer = {"section": self._section_row(current), "changes": shown, "dryRun": bool(dryRun)}
        if not changes:
            return {**answer, "unchanged": True, "dryRun": False}
        if dryRun:
            return answer
        patch = section_update_payload(str(current["id"]), changes, utc_now_iso())
        self.client.update_record("NewsroomSection", patch)
        return {**answer, "section": self._section_row({**current, **patch}), "revision": patch["updatedAt"]}

    def knowledge_section_concepts_list(self, principal, *, section: str) -> dict:
        """The core concepts every agent working in a section knows, in the order they were added."""
        from .section_concepts import list_section_concepts

        found = self._find_section(section)
        return {"section": found["id"], "concepts": list_section_concepts(self.client, found)}

    def knowledge_section_concept_link(self, principal, *, section: str, concept: str, note: str | None = None, create: bool = False, displayName: str | None = None,
                                       dryRun: bool = False) -> dict:
        """Add a core concept to a section (or change its note). The concept is found by name, alias, hashtag or node key; ``create`` makes an editor concept when none has the name."""
        from .command_runner import InvalidArgument
        from .section_concepts import link_section_concept

        found = self._find_section(section)
        try:
            return link_section_concept(self.client, found, concept, note=note, create=bool(create), display_name=displayName, apply=not dryRun)
        except ValueError as error:
            raise InvalidArgument(str(error), field="concept") from None

    def knowledge_section_concept_unlink(self, principal, *, section: str, concept: str, dryRun: bool = False) -> dict:
        """Remove a core concept from a section."""
        from .command_runner import InvalidArgument
        from .section_concepts import unlink_section_concept

        found = self._find_section(section)
        try:
            return unlink_section_concept(self.client, found, concept, apply=not dryRun)
        except ValueError as error:
            raise InvalidArgument(str(error), field="concept") from None

    # --- relations --------------------------------------------------------------------------------------------------------------------------------

    def knowledge_relations_list(self, principal, *, state: str = "proposed", concept: str | None = None, limit: int | None = None, nextToken: str | None = None,
                                 all: bool = False) -> dict:
        self._reference_scope()
        result = self.knowledge_proposals_list(principal, kind="relation", status=state, concept=concept, limit=limit, nextToken=nextToken, all=all)
        return {"relations": result["proposals"], "total": result["total"], "nextToken": result["nextToken"]}
