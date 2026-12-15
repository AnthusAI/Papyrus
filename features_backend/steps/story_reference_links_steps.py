"""A Reference linked to a Story shows on its Related findings rail (features_backend/stories/story-reference-links.feature).

The link is made through ``run_story_operation``, the one entry point the command line and the connector both reach (``storyCommand``), as each caller; the rail is read through the
projector's own ``_related_references`` over the relations that link wrote; the migration is the command's own functions."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import reference_link_migration  # noqa: E402
from papyrus_content.concept_tags import audit_story_links  # noqa: E402
from papyrus_content.story_link_operations import link_stories  # noqa: E402
from papyrus_content.story_operations_links_test import AGENT, CLI, GRACE, World  # noqa: E402
from test_surfable_site import rail  # noqa: E402

LINEAGE = "item-big"
TODAY = "2026-12-14T09:00:00Z"


def reference_row(identifier: str, status: str = "accepted", **extra) -> dict:
    return {"id": identifier, "lineageId": f"lin-{identifier}", "versionNumber": 1, "versionState": "current", "curationStatus": status, "curationStatusUpdatedAt": "2026-12-01T00:00:00Z",
            "title": f"Title {identifier}", "sourceUri": f"https://www.example.org/{identifier}", **extra}


def ensure_reference(context, identifier: str, **extra) -> None:
    context.world.client.tables.setdefault("Reference", {})[identifier] = reference_row(identifier, **extra)


def relations(context) -> list[dict]:
    return context.world.relations()


def metadata_of(row: dict) -> dict:
    return json.loads(row["metadata"])


def shown(context, front: dict | None = None, bucket: str = "none") -> list[str]:
    return rail(front or getattr(context, "front", {}), list(context.world.client.tables["Reference"].values()), relations(context), bucket=bucket, lineage=LINEAGE)


def link(context, reference: str, caller=GRACE, **extra) -> dict:
    return context.world.run("link_reference", caller, lineageId=LINEAGE, reference=reference, **extra)


@given('a site with a published Story "A big story" and accepted, pending and rejected References')
def _site(context):
    context.world = World()
    for identifier in ("ref-c", "ref-d"):
        ensure_reference(context, identifier)
    context.front = {}


@when('an editor links "{one}" from the command line and an agent links "{other}" from the connector')
def _both(context, one, other):
    link(context, one, CLI)
    link(context, other, AGENT)


@then('both are stored as a Story-to-Reference "{predicate}" link of the same kind, and only the Reference and who added it differ')
def _same(context, predicate):
    first, second = sorted(relations(context), key=lambda row: row["objectId"])
    assert (first["predicate"], second["predicate"]) == (predicate, predicate)
    shape = lambda row: {key: value for key, value in row.items() if key not in ("id", "operationId", "objectId", "objectLineageId", "objectStateKey", "objectSubjectStateKey", "predicateObjectStateKey", "objectVersionKey", "metadata")}   # noqa: E731
    assert shape(first) == shape(second)
    first_meta, second_meta = metadata_of(first), metadata_of(second)
    assert (first_meta["kind"], second_meta["kind"]) == ("story.reference", "story.reference")
    assert (first_meta["addedBy"], second_meta["addedBy"]) == ("Grace Editor via cli", "agent:sub-1")
    assert {key for key in first_meta if first_meta[key] != second_meta.get(key)} <= {"addedBy", "updatedBy"}, (first_meta, second_meta)


@then('the command line and the connector take the command "{words}" from one registered definition, with the role optional')
def _one_definition(context, words):
    from papyrus_content.command_registry import GRAMMAR, REGISTRY

    noun, *rest = words.split()
    verbs = [verb for verb in GRAMMAR if verb.words == words]
    commands = [command for command in REGISTRY if (command.group, command.command) == (noun, "-".join(rest))]
    assert len(verbs) == 1 and len(commands) == 1, (verbs, commands)
    assert "role" in commands[0].optional and "role" not in commands[0].required and commands[0].optional["role"].get("enum") is None


@when('the editor links "{one}" with no role and "{other}" with the role "{role}"')
def _roles(context, one, other, role):
    link(context, one)
    link(context, other, role=role)


@then('the stored roles are none and "{role}"')
def _stored_roles(context, role):
    roles = {row["objectId"]: metadata_of(row).get("role") for row in relations(context)}
    assert roles == {"ref-a": None, "ref-b": role}, roles


@then('linking "{reference}" again with the role "{role}" changes its role and a link that is based_on is never weakened')
def _relink(context, reference, role):
    assert link(context, reference, role=role)["outcome"] == "updated"
    assert {row["objectId"]: metadata_of(row).get("role") for row in relations(context)}[reference] == role
    link(context, "ref-c", role="based_on")
    link(context, "ref-c", role="consulted")
    assert metadata_of(next(row for row in relations(context) if row["objectId"] == "ref-c"))["role"] == "based_on"


@when('the editor links "{reference}" from the command line')
def _link_cli(context, reference):
    context.answer = link(context, reference, CLI)


@then("the Story's page is asked to render again")
def _rerendered(context):
    assert context.world.rerenders and context.world.rerenders[-1] == [LINEAGE], context.world.rerenders


@then('linking "{reference}" again asks for nothing more')
def _no_more(context, reference):
    before = len(context.world.rerenders)
    assert link(context, reference, CLI)["outcome"] == "exists"
    assert len(context.world.rerenders) == before


@given('the Story is linked to "{one}" as cited, to "{two}" with no role, to "{three}" as based_on and to "{four}" as "{label}"')
def _four(context, one, two, three, four, label):
    link(context, one, role="cited"), link(context, two), link(context, three, role="based_on"), link(context, four, role=label)


@then('the rail shows "{ids}" and each carries its role')
def _rail_with_roles(context, ids):
    found = rail(context.front, list(context.world.client.tables["Reference"].values()), relations(context), bucket="none", lineage=LINEAGE, entries=True)
    assert sorted(entry["referenceId"] for entry in found) == sorted(ids.split(", ")), found
    assert {entry["referenceId"]: entry["role"] for entry in found} == {"ref-a": "cited", "ref-b": None, "ref-c": "based_on", "ref-d": "background"}


@given('the Story is linked to "{one}", "{two}" and "{three}"')
def _three(context, one, two, three):
    for reference in (one, two, three):
        link(context, reference)


@then('the rail shows "{ids}"')
def _rail(context, ids):
    assert sorted(shown(context)) == sorted(ids.split(", ")), shown(context)


@given('the Story is linked to "{one}" as cited and to "{two}" as consulted')
def _two(context, one, two):
    link(context, one, role="cited"), link(context, two, role="consulted")


@given('the Story\'s citations list holds the address of "{reference}"')
def _citations(context, reference):
    context.front = {"citations": {"key": {"type": "webpage", "title": "Listed", "URL": f"https://example.org/{reference}/?utm_source=x#top"}}}


@given("the Story is linked to four References rated five, four and two stars and one unrated, the five-star one older than the four-star one")
def _rated(context):
    ratings = {"ref-five": ("2026-12-01T00:00:00Z", 5), "ref-four": ("2026-12-14T00:00:00Z", 4), "ref-two": ("2026-12-14T00:00:00Z", 2), "ref-none": ("2026-12-14T00:00:00Z", None)}
    for identifier, (accepted, stars) in ratings.items():
        ensure_reference(context, identifier, curationStatusUpdatedAt=accepted, **({"starRating": stars} if stars else {}))
        link(context, identifier)


@then("the rail shows the five-star Reference, the four-star one, the unrated one and the two-star one in that order, with no star in what the page receives")
def _order(context):
    found = rail({}, list(context.world.client.tables["Reference"].values()), relations(context), bucket="none", lineage=LINEAGE, entries=True)
    ordered = [entry["referenceId"] for entry in found if entry["referenceId"] in ("ref-five", "ref-four", "ref-two", "ref-none")]
    assert ordered == ["ref-five", "ref-four", "ref-none", "ref-two"], ordered
    assert "star" not in json.dumps(found).lower()


@then("with the site's weekly bucket a four-star Reference from today is above a five-star one from years ago")
def _decay(context):
    from papyrus_content.quality_ranking import utc_today

    ensure_reference(context, "ref-old-five", curationStatusUpdatedAt="2020-01-01T00:00:00Z", starRating=5)
    ensure_reference(context, "ref-new-four", curationStatusUpdatedAt=f"{utc_today().isoformat()}T00:00:00Z", starRating=4)
    link(context, "ref-old-five"), link(context, "ref-new-four")
    ordered = [identifier for identifier in shown(context, {}, bucket="week") if identifier in ("ref-old-five", "ref-new-four")]
    assert ordered == ["ref-new-four", "ref-old-five"], ordered


@when('the editor unlinks "{reference}"')
def _unlink(context, reference):
    context.world.rerenders.clear()
    context.answer = context.world.run("unlink_reference", GRACE, lineageId=LINEAGE, reference=reference)
    assert context.answer["outcome"] == "retracted", context.answer


@when('an agent calls papyrus_link_stories with see_also_references "{reference}"')
def _old_field(context, reference):
    try:
        link_stories(context.world.client, {"story": "big", "see_also_stories": ["post-1"], "see_also_references": [reference]}, actor="Grace Editor")
        context.refused = None
    except ValueError as error:
        context.refused = str(error)


@then("the call is refused as an unknown argument and nothing is written")
def _refused(context):
    assert context.refused and "Unknown argument(s)" in context.refused and "see_also_references" in context.refused and "did you mean" not in context.refused.lower(), context.refused
    assert relations(context) == []


def old_edge(reference: str, note: str) -> dict:
    lineage = f"lin-{reference}"
    meta = json.dumps({"kind": "item.reference-link", "addedBy": "Grace Editor", "addedAt": "2026-11-01T00:00:00Z", "note": note, "provenance": "derived"})
    return {"id": f"old-{reference}", "relationState": "current", "predicate": "see_also", "subjectKind": "item", "subjectId": "item-big-v1", "subjectLineageId": LINEAGE,
            "objectKind": "reference", "objectId": reference, "objectLineageId": lineage, "subjectStateKey": f"item#{LINEAGE}#current", "objectStateKey": f"reference#{lineage}#current",
            "objectSubjectStateKey": f"reference#{lineage}#current#item", "predicateObjectStateKey": f"see_also#reference#{lineage}#current", "newsroomFeedKey": "reference-links",
            "metadata": meta}


@given('the Story has an old see-also link to "{one}" and "{two}", and "{two2}" is already linked as cited')
def _old(context, one, two, two2):
    for reference in (one, two):
        context.world.client.tables.setdefault("SemanticRelation", {})[f"old-{reference}"] = old_edge(reference, f"Note on {reference}")
    link(context, two, role="cited")


@when("the operator runs the migration as a dry run")
def _dry(context):
    context.rows = reference_link_migration.plan(context.world.client, reference_link_migration.legacy_edges(context.world.client))
    context.report = reference_link_migration.report_of(context.rows, reference_link_migration.evidence_roles(context.world.client))
    context.before = json.dumps(context.world.client.tables["SemanticRelation"], sort_keys=True)


@then("it reports {edges:d} see-also edges, {to_link:d} to link and {linked:d} already linked, and writes nothing")
def _report(context, edges, to_link, linked):
    assert (context.report["seeAlsoEdges"], context.report["toLink"], context.report["alreadyLinked"]) == (edges, to_link, linked), context.report
    assert json.dumps(context.world.client.tables["SemanticRelation"], sort_keys=True) == context.before


@when("the operator runs the migration with apply")
def _apply(context):
    client = context.world.client
    context.outcome = reference_link_migration.apply(client, reference_link_migration.plan(client, reference_link_migration.legacy_edges(client)))


@then('"{reference}" is linked with the role "{role}" carrying the old note, and "{other}" is still cited')
def _converted(context, reference, role, other):
    by_reference = {row["objectId"]: metadata_of(row) for row in relations(context) if row["predicate"] == "uses_evidence"}
    assert by_reference[reference]["role"] == role and by_reference[reference]["note"] == f"Note on {reference}" and by_reference[reference]["addedBy"] == "Grace Editor"
    assert by_reference[other]["role"] == "cited"


@then("the old edges are retired and the rail shows \"{one}\" and \"{two}\"")
def _retired(context, one, two):
    old = [row for row in relations(context) if row["predicate"] == "see_also"]
    assert old and all(row["relationState"] == "superseded" and row["subjectStateKey"].endswith("#superseded") for row in old)
    assert context.outcome == {"linked": 1, "retired": 2, "failed": 0}, context.outcome
    assert sorted(shown(context)) == sorted([one, two])


@then("running the migration again finds no see-also edge and writes nothing")
def _again(context):
    client = context.world.client
    before = json.dumps(client.tables["SemanticRelation"], sort_keys=True)
    assert reference_link_migration.legacy_edges(client) == []
    assert reference_link_migration.apply(client, reference_link_migration.plan(client, [])) == {"linked": 0, "retired": 0, "failed": 0}
    assert json.dumps(client.tables["SemanticRelation"], sort_keys=True) == before


@when("the story links are checked")
def _check(context):
    context.findings = audit_story_links(context.world.client, [LINEAGE])


@then('it reports a "{problem}" problem for each old edge and nothing else')
def _problems(context, problem):
    assert sorted((finding["problem"], finding["relationId"]) for finding in context.findings) == [(problem, "old-ref-a"), (problem, "old-ref-b")], context.findings
