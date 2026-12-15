"""The fuzzy duplicate rules (acronym, surname, containment) of a Concept create, answered from the ``ConceptMatchKey`` index: a client that refuses every
whole-table read proves it, and a finder over the whole kind proves the answers are the operator lane's."""
from __future__ import annotations

import itertools

import pytest

from papyrus_content import concept_match_keys as match_keys
from papyrus_content.concept_candidates import candidates_for_create
from papyrus_content.entity_labels.backfill import backfill_entity_labels
from papyrus_content.entity_labels.fakes import FakeSite
from papyrus_content.entity_labels.primary import sync_node
from papyrus_content.entity_labels.stream import handle_changes
from papyrus_content.knowledge_snapshot.actors import make_actor
from papyrus_content.knowledge_snapshot.entity_add import add_plan
from papyrus_content.knowledge_snapshot.entity_duplicates import DuplicateFinder
from papyrus_content.knowledge_snapshot.entity_review import EntityReviewError

NOW = "2026-12-15T12:00:00Z"
ACTOR = make_actor("ai", None, "2026-12-15")


class IndexOnlySite(FakeSite):
    """The label site with the match key indexes, and every whole-table read refused."""

    def list_records(self, model: str, **_):
        raise AssertionError(f"a whole-table read of {model}")

    safe_list_records = list_records


def slug(name: str) -> str:
    return "-".join(name.lower().split())


def concepts(*entries: tuple[str, str] | tuple[str, str, dict]) -> IndexOnlySite:
    """A site whose stream consumer has run for each ``(kind, name[, extra])``."""
    site = IndexOnlySite()
    for kind, name, *rest in entries:
        node = site.add_node(f"{kind}-{slug(name)}", f"{kind}--{slug(name)}", name, **(rest[0] if rest else {}))
        sync_node(site, node, primary_language="en", now=NOW)
        match_keys.sync_node(site, node, now=NOW)
    site.queries.clear()
    site.writes.clear()
    return site


def create(site: IndexOnlySite, kind: str, name: str, aliases: tuple[str, ...] = ()):
    rows = candidates_for_create(site, kind, name, [name, *aliases])
    return add_plan(kind, name, aliases, rows, actor=ACTOR, now=NOW)


NTSB = ("organization", "National Transportation Safety Board")


def test_an_editor_creating_the_acronym_is_warned_of_the_long_name_without_reading_the_table():
    site = concepts(NTSB)
    with pytest.raises(EntityReviewError, match=r"looks like 'National Transportation Safety Board'"):
        create(site, "organization", "NTSB")
    assert site.scans == 0


def test_the_signed_in_create_operation_refuses_with_the_warning():
    from papyrus_content.story_operations import Caller, Refused, Services, _concept_create

    site = concepts(NTSB)
    with pytest.raises(Refused, match="looks like"):
        _concept_create(site, {"name": "NTSB", "kind": "organization", "actorKind": "ai"}, Caller("agent:1", None, "cli"), Services())
    assert site.scans == 0 and not [write for write in site.writes if write[1] == "SemanticNode"]


def test_the_long_name_is_warned_of_the_acronym_too():
    site = concepts(("organization", "NTSB"))
    with pytest.raises(EntityReviewError, match="looks like 'NTSB'"):
        create(site, "organization", "National Transportation Safety Board")


def test_acronym_of_a_name_with_a_connector_word():
    site = concepts(("organization", "Center for Democracy and Technology"))
    with pytest.raises(EntityReviewError, match="looks like"):
        create(site, "organization", "CDT")


def test_a_surname_is_warned_of_the_only_full_name_and_not_when_two_share_it():
    site = concepts(("person", "Elon Musk"))
    with pytest.raises(EntityReviewError, match="looks like 'Elon Musk'"):
        create(site, "person", "Musk")
    both = concepts(("person", "Elon Musk"), ("person", "Ted Musk"))
    assert create(both, "person", "Musk").created is True   # two people have the surname: the rule does not fire


def test_a_full_name_is_warned_of_the_surname_alone_unless_another_full_name_has_it():
    assert_raises = lambda site, name: pytest.raises(EntityReviewError, match="looks like 'Musk'")  # noqa: E731
    site = concepts(("person", "Musk"))
    with assert_raises(site, "Elon Musk"):
        create(site, "person", "Elon Musk")
    crowded = concepts(("person", "Musk"), ("person", "Ted Musk"))
    assert create(crowded, "person", "Elon Musk").created is True


def test_containment_of_an_organization_name():
    site = concepts(("organization", "Redwood Research"))
    with pytest.raises(EntityReviewError, match="looks like 'Redwood Research'"):
        create(site, "organization", "Redwood")
    with pytest.raises(EntityReviewError, match="looks like 'Redwood Research'"):
        create(site, "organization", "Redwood Research Institute")


def test_unrelated_names_other_kinds_and_rejected_concepts_do_not_warn():
    site = concepts(NTSB, ("person", "Elon Musk"), ("organization", "Gone Group", {"status": "rejected"}))
    assert create(site, "organization", "Federal Aviation Administration").created is True
    assert create(site, "organization", "NTSB Watch Group").created is True        # containment is a whole-word start or end only of the SAME name
    assert create(site, "software", "NTSB").created is True                       # a different kind is never a duplicate
    assert create(site, "organization", "GG").created is True                     # the acronym of a rejected Concept
    assert create(site, "person", "Musk Foundation").created is True


def test_a_renamed_or_rejected_concept_leaves_no_stale_warning():
    site = concepts(NTSB)
    node = next(iter(site.tables["SemanticNode"].values()))
    node["displayName"] = "Transportation Board"
    match_keys.sync_node(site, node, now=NOW)
    assert create(site, "organization", "NTSB").created is True
    node["displayName"], node["status"] = "National Transportation Safety Board", "accepted"
    match_keys.sync_node(site, node, now=NOW)
    with pytest.raises(EntityReviewError):
        create(site, "organization", "NTSB")
    node["status"] = "rejected"
    match_keys.sync_node(site, node, now=NOW)
    assert not site.tables["ConceptMatchKey"]
    assert create(site, "organization", "NTSB").created is True


def test_a_leftover_row_of_a_concept_that_stopped_being_a_target_is_ignored():
    site = concepts(NTSB)
    next(iter(site.tables["SemanticNode"].values()))["status"] = "rejected"   # the stream consumer has not caught up
    assert create(site, "organization", "NTSB").created is True


def test_the_cost_of_a_create_does_not_grow_with_the_kind():
    small, large = concepts(NTSB), concepts(NTSB, *(("organization", f"Organization Number {number} Holdings") for number in range(150)))
    create_queries = lambda site: (lambda: (create(site, "organization", "Brand New Name"), len(site.queries))[1])()  # noqa: E731
    assert create_queries(small) == create_queries(large)


NAMES = [
    ("organization", "National Transportation Safety Board"), ("organization", "NTSB"), ("organization", "The NTSB Foundation"), ("organization", "Redwood Research"),
    ("organization", "Redwood"), ("organization", "Center for Democracy and Technology"), ("organization", "CDT"), ("organization", "Research Group"),
    ("organization", "Group"), ("organization", "Anthropic"), ("organization", "The Federal Aviation Administration"), ("organization", "FAA"),
    ("person", "Elon Musk"), ("person", "Musk"), ("person", "Ted Musk"), ("person", "Ada Lovelace"), ("person", "Lovelace"), ("person", "Grace Hopper"),
    ("person", "Hopper"), ("person", "Admiral Grace Hopper"), ("software", "Model Context Protocol"), ("software", "MCP"),
]
CANDIDATES = [*NAMES, ("organization", "NTSB Watch"), ("person", "Hopper Grace"), ("organization", "Safety Board"), ("organization", "Redwood Research Institute"),
              ("organization", "FAA Flight Group"), ("software", "Protocol"), ("person", "Ada"), ("organization", "Transportation Safety Board")]


@pytest.mark.parametrize("size", [2, 3, 4])
def test_the_indexed_answer_is_the_answer_over_the_whole_kind(size):
    """Every candidate, against every set of ``size`` existing names drawn from a pool: the hit (rule and Concept) from the indexes is the one a finder over all of them makes."""
    pool = NAMES[:12] + NAMES[12:19] + NAMES[19:]
    checked = 0
    for chosen in itertools.islice(itertools.combinations(pool, size), 0, None, 7):
        site = concepts(*chosen)
        everything = list(site.tables["SemanticNode"].values())
        for kind, name in CANDIDATES:
            wanted = DuplicateFinder(everything).find(kind, name)
            found = match_keys.find_fuzzy_duplicate(site, kind, name)
            if wanted is not None and wanted.rule in match_keys.FUZZY_CHECKS:
                assert found is not None and (found.rule, found.key) == (wanted.rule, wanted.key), (chosen, kind, name)
            elif wanted is None:
                assert found is None, (chosen, kind, name)
            checked += 1
    assert checked > 100


def test_the_stream_consumer_files_a_concept_and_brings_it_true_when_it_changes_or_goes():
    site = IndexOnlySite()
    site.tables["EditorialCheckSettings"] = {}
    row = site.add_node("o", "organization--ntsb", "National Transportation Safety Board", language="en")
    totals = handle_changes([{"event": "INSERT", "old": None, "new": row}], site, now=NOW)
    assert totals["matchKeysCreated"] > 0 and site.tables["ConceptMatchKey"]
    assert match_keys.find_fuzzy_duplicate(site, "organization", "NTSB") is not None
    again = handle_changes([{"event": "MODIFY", "old": row, "new": dict(row)}], site, now=NOW)
    assert again["matchKeysCreated"] == again["matchKeysDeleted"] == 0
    renamed = {**row, "displayName": "Safety Board"}
    handle_changes([{"event": "MODIFY", "old": row, "new": renamed}], site, now=NOW)
    assert match_keys.find_fuzzy_duplicate(site, "organization", "NTSB") is None
    removed = handle_changes([{"event": "REMOVE", "old": renamed, "new": None}], site, now=NOW)
    assert removed["matchKeysDeleted"] > 0 and not site.tables["ConceptMatchKey"]


def test_an_old_version_going_away_does_not_delete_the_current_versions_keys():
    site = concepts(NTSB)
    current = next(iter(site.tables["SemanticNode"].values()))
    older = {**current, "id": current["id"] + "-old", "versionState": "superseded"}
    handle_changes([{"event": "REMOVE", "old": older, "new": None}], site, now=NOW)
    assert site.tables["ConceptMatchKey"]


def test_the_backfill_files_the_concepts_that_exist_and_a_dry_run_writes_nothing():
    site = IndexOnlySite()
    site.graphql = lambda query, variables=None: {"listSemanticNodes": {"items": [dict(row) for row in site.tables["SemanticNode"].values()], "nextToken": None}}
    site.add_node("o", "organization--ntsb", "National Transportation Safety Board", language="en")
    site.add_node("p", "person--elon-musk", "Elon Musk", language="en")
    dry = backfill_entity_labels(site, apply=False, now=NOW)
    assert dry["matchKeysCreated"] > 0 and not site.tables["ConceptMatchKey"]
    done = backfill_entity_labels(site, apply=True, now=NOW)
    assert done["matchKeysCreated"] == dry["matchKeysCreated"] and site.tables["ConceptMatchKey"]
    assert backfill_entity_labels(site, apply=True, now=NOW)["matchKeysCreated"] == 0   # resumable: a second pass writes nothing
    assert match_keys.find_fuzzy_duplicate(site, "organization", "NTSB") is not None
