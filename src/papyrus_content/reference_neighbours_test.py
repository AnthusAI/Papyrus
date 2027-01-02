"""Neighbour evidence over a synthetic index (docs/reference-auto-section.md, "Neighbours"): who votes, how the vote is weighed, when the gate lets a Section stand."""
import json

import pytest

from papyrus_content import reference_neighbours as neighbours
from papyrus_content.reference_neighbours import (SECTION_AGREEMENT_SHARE, agreement_with_editors, evidence_sentence, neighbour_gate, person_filed_section,
                                                  remote_section_neighbours, section_neighbours, vote_neighbour_numbers, weighted_shares)
from papyrus_content.site_auto_section import proposal_for
from papyrus_knowledge_query.vector_index import reference_summary_vector_key

SECURITY, MUSIC = "alpha#security", "alpha#music"
TITLES = {SECURITY: "Security", MUSIC: "Music"}


class Index:
    """A site's vector index: one vector per Reference, queried by cosine distance and the metadata filter's status and corpus."""

    def __init__(self, vectors, status):
        self.vectors, self.status, self.queries = vectors, status, []

    def get_vector(self, key):
        return next((v for lineage, v in self.vectors.items() if reference_summary_vector_key(lineage) == key), None)

    def query_by_vector(self, vector, top_k, metadata_filter):
        clauses = {next(iter(c)): next(iter(c.values())) for c in metadata_filter["$and"]}
        self.queries.append((top_k, clauses))
        wanted = clauses["curationStatus"]["$eq"]
        rows = []
        for lineage, other in self.vectors.items():
            if self.status.get(lineage) != wanted:
                continue
            dot = sum(a * b for a, b in zip(vector, other))
            norm = (sum(a * a for a in vector) * sum(b * b for b in other)) ** 0.5
            rows.append({"key": reference_summary_vector_key(lineage), "distance": 1 - dot / norm,
                         "metadata": {"referenceLineageId": lineage, "referenceId": f"{lineage}-v1", "curationStatus": wanted}})
        return sorted(rows, key=lambda row: row["distance"])[:top_k]


class Rows:
    """The Reference rows, read one at a time by id (current_reference)."""

    def __init__(self, rows):
        self.rows, self.reads = rows, []

    def get_record(self, model, record_id):
        self.reads.append(record_id)
        return next((dict(row) for row in self.rows if row["id"] == record_id), None)

    def list_by_index(self, index, key):
        return [dict(row) for row in self.rows if row["lineageId"] == key]


def accepted(lineage, section=None, kind="human", status="accepted"):
    row = {"id": f"{lineage}-v1", "lineageId": lineage, "versionState": "current", "curationStatus": status, "corpusId": "corpus"}
    if section:
        row.update(curationSectionId=section, curationSectionActorKind=kind)
    return row


def world(sections, *, target_vector=(1.0, 0.0), spread=0.02):
    """Neighbours n0.. at growing angles from the target, each filed in the given (section, actor kind) pairs; the target is accepted with no Section."""
    vectors, rows, status = {"target": list(target_vector)}, [accepted("target")], {"target": "accepted"}
    for number, (section, kind) in enumerate(sections):
        lineage = f"n{number}"
        vectors[lineage] = [1.0, spread * (number + 1)]
        rows.append(accepted(lineage, section, kind))
        status[lineage] = "accepted"
    return Index(vectors, status), Rows(rows)


def test_only_a_person_filed_section_counts_and_a_legacy_one_counts_as_a_persons():
    assert person_filed_section(accepted("a", SECURITY, "human")) == SECURITY
    assert person_filed_section(accepted("a", SECURITY, "")) == SECURITY, "a Section recorded before the actor kind existed is a person's"
    for kind in ("cyclotron", "agent", "rule"):
        assert person_filed_section(accepted("a", SECURITY, kind)) is None
    assert person_filed_section(accepted("a")) is None
    assert person_filed_section(accepted("a", SECURITY, status="pending")) is None
    assert person_filed_section({**accepted("a", SECURITY), "versionState": "superseded"}) is None


def test_the_ten_nearest_editor_filed_references_vote_weighted_by_similarity():
    index, rows = world([(SECURITY, "human")] * 8 + [(MUSIC, "human")] * 2)
    evidence = section_neighbours(rows, index, rows.rows[0])
    assert evidence["available"] and evidence["k"] == 10 and len(evidence["neighbours"]) == 10
    assert evidence["counts"] == {SECURITY: 8, MUSIC: 2}
    assert evidence["majority"]["sectionId"] == SECURITY and evidence["majority"]["count"] == 8
    assert evidence["shares"][SECURITY] > 0.7 and abs(sum(evidence["shares"].values()) - 1) < 1e-3
    assert [n["similarity"] for n in evidence["neighbours"]] == sorted((n["similarity"] for n in evidence["neighbours"]), reverse=True)
    assert evidence_sentence(evidence, TITLES) == "8 of the 10 closest editor-filed References are in Security, 2 in Music."


def test_a_machines_section_never_votes_so_the_selector_never_learns_from_itself():
    # The nearest ten were all filed by the machine; only the farther editor-filed ones count.
    index, rows = world([(MUSIC, "cyclotron")] * 5 + [(MUSIC, "agent")] * 5 + [(SECURITY, "human")] * 10)
    evidence = section_neighbours(rows, index, rows.rows[0])
    assert evidence["counts"] == {SECURITY: 10}
    assert evidence_sentence(evidence, TITLES) == "All 10 of the closest editor-filed References are in Security."
    assert evidence["examined"] == 20


def test_the_reference_is_never_its_own_neighbour_and_each_row_is_read_once_nearest_first_until_ten_vote():
    index, rows = world([(SECURITY, "human")] * 14)
    evidence = section_neighbours(rows, index, rows.rows[0])
    assert evidence["available"] and "target-v1" not in rows.reads
    assert len(rows.reads) == 10, "reading stops when ten editor-filed neighbours are found: a bounded number of point reads, never a scan"
    top_k, clauses = index.queries[0]
    assert top_k == neighbours.CANDIDATE_POOL == 100 and clauses["curationStatus"] == {"$eq": "accepted"} and clauses["corpusId"] == {"$eq": "corpus"}


@pytest.mark.parametrize("filed, code", [(5, "too_few_editor_filed")])
def test_too_few_editor_filed_neighbours_is_not_available_and_says_how_many(filed, code):
    index, rows = world([(SECURITY, "human")] * filed + [(MUSIC, "cyclotron")] * 20)
    evidence = section_neighbours(rows, index, rows.rows[0])
    assert evidence["available"] is False and evidence["code"] == code
    assert "only 5 of the 25 nearest accepted References" in evidence["reason"]


def test_a_reference_without_a_vector_is_not_available_with_the_reason_not_an_empty_result():
    index, rows = world([(SECURITY, "human")] * 10)
    lonely = accepted("lonely")
    evidence = section_neighbours(rows, index, lonely)
    assert evidence == {"schema": "section-neighbours/v1", "available": False, "code": "no_vector",
                        "reason": "this Reference has no summary vector in the site's index yet"}
    assert index.queries == []


def test_the_gate_lets_a_section_stand_only_when_it_is_the_majority_with_at_least_the_measured_share():
    index, rows = world([(SECURITY, "human")] * 8 + [(MUSIC, "human")] * 2)
    evidence = section_neighbours(rows, index, rows.rows[0])
    passes = neighbour_gate(evidence, SECURITY, TITLES)
    assert passes["available"] and passes["passes"] and "8 of the 10 closest" in passes["reason"]
    against = neighbour_gate(evidence, MUSIC, TITLES)
    assert not against["passes"] and "favour Security" in against["reason"]
    split_index, split_rows = world([(SECURITY, "human")] * 6 + [(MUSIC, "human")] * 4)
    split = section_neighbours(split_rows, split_index, split_rows.rows[0])
    assert 0.5 < split["majority"]["share"] < SECTION_AGREEMENT_SHARE
    low = neighbour_gate(split, SECURITY, TITLES)
    assert not low["passes"] and "below the 70% cut" in low["reason"]


def test_without_evidence_the_gate_does_not_block_and_says_the_check_was_not_available():
    gate = neighbour_gate({"available": False, "code": "no_vector", "reason": "this Reference has no summary vector in the site's index yet"}, SECURITY, TITLES)
    assert gate["passes"] and not gate["available"] and gate["reason"].startswith("not available, this Reference has no summary vector")
    assert not neighbour_gate(None, SECURITY, TITLES)["available"]


LEARNED = {"threshold": 0.9, "votes": 40, "heldOut": 60, "rate": 1.0, "lowerBound": 0.91, "targetPrecision": 0.9, "proofId": "p"}
SECTIONS = {SECURITY: {"id": SECURITY, "title": "Security"}, MUSIC: {"id": MUSIC, "title": "Music"}}


def _relation(label, confidence):
    return {"id": "relation-1", "confidence": confidence, "modelVersion": "3",
            "metadata": json.dumps({"label": label, "classifier": "section-selector-x", "cyclotronId": "c", "probabilities": {label: confidence}})}


def test_a_confident_selector_sets_the_section_only_when_the_neighbours_agree_and_says_why():
    reference = {"id": "r-v1", "lineageId": "r"}
    index, rows = world([(SECURITY, "human")] * 9 + [(MUSIC, "human")])
    agree = section_neighbours(rows, index, rows.rows[0])
    set_ = proposal_for(reference, _relation(SECURITY, 0.95), LEARNED, SECTIONS, agree)
    assert set_["action"] == "set" and set_["neighbourCheck"]["passes"]
    assert "Neighbour check: 9 of the 10 closest editor-filed References are in Security, 1 in Music." in set_["reason"]
    disagree = proposal_for(reference, _relation(MUSIC, 0.95), LEARNED, SECTIONS, agree)
    assert disagree["action"] == "leave" and not disagree["neighbourCheck"]["passes"] and "left for an editor" in disagree["reason"]
    unsure = proposal_for(reference, _relation(SECURITY, 0.5), LEARNED, SECTIONS, agree)
    assert unsure["action"] == "leave" and unsure["neighbourCheck"] is None, "the neighbour gate applies only to a choice that cleared the threshold"
    unavailable = proposal_for(reference, _relation(SECURITY, 0.95), LEARNED, SECTIONS, {"available": False, "code": "no_vector", "reason": "no vector"})
    assert unavailable["action"] == "set" and "Neighbour check: not available, no vector." in unavailable["reason"]
    unasked = proposal_for(reference, _relation(SECURITY, 0.95), LEARNED, SECTIONS)
    assert unasked["action"] == "set" and unasked["neighbourCheck"]["available"] is False


def test_the_machine_clears_its_own_section_when_the_neighbours_no_longer_support_it():
    index, rows = world([(MUSIC, "human")] * 10)
    evidence = section_neighbours(rows, index, rows.rows[0])
    tagged = {"id": "r-v1", "lineageId": "r", "curationSectionId": SECURITY, "curationSectionActorKind": "cyclotron", "curationSectionDecisionRelationId": "relation-old"}
    cleared = proposal_for(tagged, _relation(SECURITY, 0.95), LEARNED, SECTIONS, evidence)
    assert cleared["action"] == "clear" and "favour Music" in cleared["reason"]


def test_agreement_with_editors_counts_unavailable_apart_and_reports_the_cut():
    index, rows = world([(SECURITY, "human")] * 8 + [(MUSIC, "human")] * 2)
    evidence = section_neighbours(rows, index, rows.rows[0])
    report = agreement_with_editors([(evidence, SECURITY), (evidence, SECURITY), (evidence, MUSIC),
                                     ({"available": False, "code": "no_vector", "reason": "x"}, SECURITY)])
    assert report["held"] == 4 and report["notAvailable"] == {"no_vector": 1}
    assert report["overall"] == {"n": 3, "agreed": 2, "rate": 0.6667}
    assert report["atOrAboveCut"]["n"] == 3 and report["belowCut"]["n"] == 0 and report["cut"] == SECTION_AGREEMENT_SHARE and report["k"] == 10


def test_similarity_weights_never_count_a_negative_similarity():
    assert weighted_shares([{"sectionId": "a", "similarity": 0.9}, {"sectionId": "b", "similarity": -0.5}]) == {"a": 1.0, "b": 0.0}
    assert weighted_shares([{"sectionId": "a", "similarity": -0.1}]) == {}


def test_the_remote_lookup_asks_the_sites_function_and_a_site_that_cannot_answer_is_not_available():
    answers = {"referenceNeighbours": json.dumps({"ok": True, "evidence": {"available": True, "k": 10}})}

    class Client:
        sent = []

        def graphql(self, query, variables):
            self.sent.append(json.loads(variables["input"]))
            if isinstance(answers, Exception):
                raise answers
            return answers

    client = Client()
    assert remote_section_neighbours(client)({"lineageId": "ref-1"}) == {"available": True, "k": 10}
    assert client.sent == [{"kind": "section", "referenceId": "ref-1"}]
    failing = Client()
    answers = neighbours.GraphQLRequestError("FieldUndefined: Field 'referenceNeighbours'")
    missing = remote_section_neighbours(failing)({"lineageId": "ref-1"})
    assert missing["available"] is False and missing["code"] == "lookup_failed" and "FieldUndefined" in missing["reason"]


def test_a_vote_records_the_neighbourhood_from_the_vectors_alone_and_never_the_reference_itself():
    vectors = {"target": [1.0, 0.0]}
    status = {"target": "accepted"}
    for number in range(12):
        vectors[f"a{number}"], status[f"a{number}"] = [1.0, 0.05 * (number + 1)], "accepted"
    for number in range(3):
        vectors[f"x{number}"], status[f"x{number}"] = [0.2, 1.0 + number], "rejected"
    index = Index(vectors, status)
    numbers = vote_neighbour_numbers(index, lineage_id="target", corpus_id="corpus", now="2026-12-13T00:00:00Z")
    assert numbers["available"] and numbers["schema"] == "reference-vote-neighbours/v1"
    assert numbers["maxSimilarityAccepted"] > 0.99 and numbers["maxSimilarityRejected"] < 0.3
    assert numbers["knnCount"] == 10 and numbers["knnAcceptedShare"] == 1.0, "the ten nearest decided are all accepted"
    assert numbers["computedAt"] == "2026-12-13T00:00:00Z" and "whoever decided" in numbers["scope"]
    assert [clauses["curationStatus"] for _top, clauses in index.queries] == [{"$eq": "accepted"}, {"$eq": "rejected"}]


def test_a_vote_with_few_decided_neighbours_has_the_maxima_but_no_knn_share_and_none_for_a_status_with_no_vectors():
    index = Index({"target": [1.0, 0.0], "a": [1.0, 0.1]}, {"target": "pending", "a": "accepted"})
    numbers = vote_neighbour_numbers(index, lineage_id="target", corpus_id=None)
    assert numbers["maxSimilarityAccepted"] > 0.99 and numbers["maxSimilarityRejected"] is None
    assert numbers["knnAcceptedShare"] is None and numbers["knnCount"] == 1


def test_a_vote_on_a_reference_with_no_vector_records_not_available_with_the_reason():
    numbers = vote_neighbour_numbers(Index({}, {}), lineage_id="target", corpus_id="corpus")
    assert numbers["available"] is False and numbers["code"] == "no_vector" and "no summary vector" in numbers["reason"]
