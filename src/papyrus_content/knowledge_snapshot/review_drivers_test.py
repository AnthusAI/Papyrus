"""The retired ``papyrus knowledge entities accept|reject|merge|list``, ``clusters list|accept|reject`` and ``relations list|accept|reject`` commands, kept as test drivers.

The product no longer has these commands: ``knowledge proposals`` and ``knowledge concepts`` (``mcp_knowledge.py``) review Concepts, clusters and relations through
the hosted tool and the command line. Many tests of the snapshot, the page answer, rejected names and the dedupe rules need a reviewed graph to start from, and
these drivers build one through the same ``entity_review``, ``cluster_review``, ``relation_review`` and ``entity_merge`` functions the product uses. Nothing in
the product imports this module.
"""
from __future__ import annotations


from ..options import normalize_string, parse_options
from ..records import apply_record_changes
from . import commands as _commands
from .actors import Actor, actor_from_options
from .cluster_records import CLUSTER_KIND, decode_metadata
from .cluster_review import accept_cluster_patches, reject_cluster_patches
from .commands import _apply_patches, _node_relations, authoring_client, today, utc_now
from .entity_merge import merge_plan
from .entity_review import REVIEW_STATUSES, EntityReviewError, accept_patches, find_node, reject_patches
from .loaders import current_nodes, links_and_relations, relations_of_nodes
from .page_answer import page_label, page_order_key
from .publish_run import is_extractor_mention
from .relation_review import RELATION_STATES, RelationReviewError, accept_relation_patches, find_relation, reject_relation_patches, review_state
from .review_writes import migration_changes


def _actor_label(actor: Actor) -> str:
    return _commands._actor_label(actor)


def _print_changes(name: str, changes: list[dict]) -> None:
    _commands._print_changes(name, changes)


def _review(flags: list[str], name: str, build) -> None:
    _commands._review(flags, name, build)


def _review_cluster(flags: list[str], name: str, build) -> None:
    _commands._review_cluster(flags, name, build)


def _entity_row(row: dict) -> str:
    return "\t".join(
        [
            str(row.get("nodeKey") or ""),
            str(row.get("status") or ""),
            str(row.get("nodeKind") or ""),
            str(row.get("displayName") or ""),
            str(row.get("id") or ""),
            page_label(row),
        ]
    )


def knowledge_entities_list(flags: list[str]) -> None:
    options = parse_options(flags)
    status = normalize_string(options.get("status")) or "generated"
    if status != "all" and status not in REVIEW_STATUSES:
        raise ValueError("--status must be accepted, generated, rejected or all.")
    kind = normalize_string(options.get("kind"))
    query = (normalize_string(options.get("query")) or "").casefold()
    import_run = normalize_string(options.get("import-run"))
    limit = int(options.get("limit") or 100)
    client = authoring_client(options)
    # With --import-run the nodes of that run come from the import-run index; otherwise the list is every current node.
    nodes = client.list_semantic_nodes_by_import_run_and_node_key(import_run) if import_run else client.list_records("SemanticNode")
    rows = [
        row
        for row in current_nodes(nodes)
        if (status == "all" or row.get("status") == status)
        and (not kind or row.get("nodeKind") == kind)
        and (not import_run or row.get("importRunId") == import_run)
        and (not query or query in str(row.get("displayName") or "").casefold())
    ]
    rows.sort(key=page_order_key)  # the highest page score first, the document count beside it; no threshold
    shown = rows[:limit]
    if options.get("counts"):
        for row in shown:
            links, _ = links_and_relations(relations_of_nodes(client, [row]))
            confirmed = sum(1 for link in links if link.confirmed and link.node_lineage_id == row.get("lineageId"))
            unconfirmed = sum(1 for link in links if not link.confirmed and link.node_lineage_id == row.get("lineageId"))
            print(_entity_row(row) + f"\t{confirmed} confirmed\t{unconfirmed} unconfirmed")
    else:
        for row in shown:
            print(_entity_row(row))
    print(f"knowledge\tentities\tlist\t{len(shown)} of {len(rows)}")


def knowledge_entities_accept(flags: list[str]) -> None:
    def build(options, node, client, _rows, actor):
        mentions = [row for row in relations_of_nodes(client, [node]) if is_extractor_mention(row)]
        return accept_patches(node, mentions, actor=actor, now=utc_now(), confirm_links=not options.get("keep-links-unconfirmed"))

    _review(flags, "accept", build)


def knowledge_entities_reject(flags: list[str]) -> None:
    _review(flags, "reject", lambda options, node, client, rows, actor: reject_patches(node, actor=actor, now=utc_now()))


def knowledge_entities_merge(flags: list[str]) -> None:
    """papyrus knowledge entities merge --from KEY --into KEY --actor ai|human [--actor-name N] [--dry-run]

    Merge a duplicate entity (--from) into the entity that stays (--into): the duplicate is superseded, its name and aliases become aliases of the survivor, and
    its item mentions and relations move to the survivor (``entity_merge.py``). Needs AWS credentials (``--auth iam``), like ``retype``. Afterwards: ``entities registry``,
    ``snapshot``, then ``wiki sync``; the duplicate's page is left as it is (the sync never takes a page down)."""
    options = parse_options(flags)
    duplicate_id, survivor_id = normalize_string(options.get("from")), normalize_string(options.get("into"))
    if not duplicate_id or not survivor_id:
        raise ValueError("knowledge entities merge requires --from <the duplicate's node key, id or lineage id> and --into <the entity that stays>.")
    actor = actor_from_options(options, today(), command="knowledge entities merge")
    client = authoring_client(options)
    rows = client.list_records("SemanticNode")
    try:
        duplicate, survivor = find_node(rows, duplicate_id), find_node(rows, survivor_id)
        records, patches = merge_plan(duplicate, survivor, rows, relations_of_nodes(client, [duplicate, survivor]), actor=actor, now=utc_now())
    except EntityReviewError as error:
        raise ValueError(str(error)) from error
    dry_run = options.get("dry-run") is True
    print(f"knowledge\tentities\tmerge\t{duplicate['nodeKey']} -> {survivor['nodeKey']}\t{survivor.get('status')}\t{'dry-run' if dry_run else 'apply'}\t{_actor_label(actor)}")
    changes = migration_changes(client, records, patches)
    _print_changes("merge", changes)
    print(f"knowledge\tentities\tmerge\tnext\tentities registry, snapshot, then `knowledge wiki sync`; the page of {duplicate['nodeKey']} is left as it is, since the sync never takes a page down")
    if not dry_run:
        apply_record_changes(client, changes)


def _cluster_row(row: dict) -> str:
    metadata = decode_metadata(row.get("summary")) or {}
    accepted_by = metadata.get("acceptedBy") or {}
    return "\t".join(
        [
            str(metadata.get("clusterUid") or row.get("graphEntityId") or ""),
            str(row.get("status") or ""),
            str(row.get("displayName") or ""),
            ", ".join(metadata.get("topTerms") or [])[:60],
            f"{accepted_by.get('actor')}:{accepted_by.get('name') or ''}" if accepted_by else "",
            str(row.get("id") or ""),
        ]
    )


def knowledge_clusters_list(flags: list[str]) -> None:
    options = parse_options(flags)
    status = normalize_string(options.get("status")) or "proposed"
    limit = int(options.get("limit") or 100)
    client = authoring_client(options)
    rows = [
        row
        for row in client.list_records("SteeringProposal")
        if row.get("proposalKind") == CLUSTER_KIND and decode_metadata(row.get("summary")) is not None and (status == "all" or row.get("status") == status)
    ]
    rows.sort(key=lambda row: (str(row.get("displayName") or row.get("title") or "").casefold(), row["id"]))
    for row in rows[:limit]:
        print(_cluster_row(row))
    print(f"knowledge\tclusters\tlist\t{min(limit, len(rows))} of {len(rows)}")


def knowledge_clusters_accept(flags: list[str]) -> None:
    _review_cluster(flags, "accept", lambda options, proposal, actor: accept_cluster_patches(proposal, normalize_string(options.get("name")), actor, now=utc_now()))


def knowledge_clusters_reject(flags: list[str]) -> None:
    _review_cluster(flags, "reject", lambda options, proposal, actor: reject_cluster_patches(proposal, actor, now=utc_now()))


def knowledge_relations_list(flags: list[str]) -> None:
    options = parse_options(flags)
    state = normalize_string(options.get("state")) or "proposed"
    if state != "all" and state not in RELATION_STATES:
        raise ValueError("--state must be proposed, accepted, rejected or all.")
    limit = int(options.get("limit") or 100)
    client = authoring_client(options)
    rows = [row for row in _node_relations(client) if state == "all" or review_state(row) == state]
    rows.sort(key=lambda row: (str(row.get("predicate")), row["id"]))
    for row in rows[:limit]:
        print("\t".join([str(row["id"]), review_state(row), str(row.get("predicate")), str(row.get("subjectLineageId")), str(row.get("objectLineageId"))]))
    print(f"knowledge\trelations\tlist\t{min(limit, len(rows))} of {len(rows)}")


def _review_relation(flags: list[str], name: str, build) -> None:
    options = parse_options(flags)
    identifier = normalize_string(options.get("id"))
    if not identifier:
        raise ValueError(f"knowledge relations {name} requires --id <relation id>.")
    actor = actor_from_options(options, today(), command=f"knowledge relations {name}")
    client = authoring_client(options)
    try:
        row = find_relation(_node_relations(client), identifier)
        patches = build(row, actor)
    except RelationReviewError as error:
        raise ValueError(str(error)) from error
    _apply_patches(client, options, patches, group="relations", name=name, subject=identifier, status=review_state(row), actor=actor)


def knowledge_relations_accept(flags: list[str]) -> None:
    _review_relation(flags, "accept", lambda row, actor: accept_relation_patches(row, actor, now=utc_now()))


def knowledge_relations_reject(flags: list[str]) -> None:
    _review_relation(flags, "reject", lambda row, actor: reject_relation_patches(row, actor, now=utc_now()))
