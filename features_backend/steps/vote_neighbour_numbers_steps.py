"""Steps for the neighbourhood a vote records (features_backend/references/vote-neighbour-numbers.feature)."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.reference_neighbours import vote_neighbour_numbers  # noqa: E402
from papyrus_content.reference_neighbours_test import Index  # noqa: E402
from papyrus_content.reference_vote import latest_vote, vote_fields  # noqa: E402

TARGET = "being-voted-on"


def _index(accepted: int, rejected: int, *, with_target: bool = True) -> Index:
    vectors, status = ({TARGET: [1.0, 0.0]}, {TARGET: "accepted"}) if with_target else ({}, {})
    for number in range(accepted):
        vectors[f"a{number}"], status[f"a{number}"] = [1.0, 0.05 * (number + 1)], "accepted"
    for number in range(rejected):
        vectors[f"x{number}"], status[f"x{number}"] = [0.2, 1.0 + number], "rejected"
    return Index(vectors, status)


@given("an index holding {accepted:d} accepted References and {rejected:d} rejected ones around a Reference being voted on")
def step_index(context, accepted, rejected):
    context.vote_index = _index(accepted, rejected)


@given("an index with no vector for the Reference being voted on")
def step_empty(context):
    context.vote_index = _index(0, 0, with_target=False)


@when("a person votes and the neighbourhood is recorded")
def step_record(context):
    context.vote_numbers = vote_neighbour_numbers(context.vote_index, lineage_id=TARGET, corpus_id="corpus", now="2026-12-13T00:00:00Z")


@then("the vote's nearest accepted similarity is high and its nearest rejected similarity is low")
def step_maxima(context):
    assert context.vote_numbers["maxSimilarityAccepted"] > 0.99 and context.vote_numbers["maxSimilarityRejected"] < 0.3, context.vote_numbers


@then("the vote's nearest accepted similarity is high and its nearest rejected similarity is none")
def step_maxima_none(context):
    assert context.vote_numbers["maxSimilarityAccepted"] > 0.99 and context.vote_numbers["maxSimilarityRejected"] is None, context.vote_numbers


@then("the vote's accepted share among the {count:d} nearest decided References is {percent:d}%")
def step_share(context, count, percent):
    assert context.vote_numbers["knnCount"] == count and round(context.vote_numbers["knnAcceptedShare"] * 100) == percent, context.vote_numbers


@then("the vote's accepted share is none because only {count:d} decided neighbours exist")
def step_no_share(context, count):
    assert context.vote_numbers["knnAcceptedShare"] is None and context.vote_numbers["knnCount"] == count, context.vote_numbers


@then("the Reference being voted on is not among the neighbours counted")
def step_not_self(context):
    assert context.vote_numbers["knnCount"] == 10   # 12 accepted + 3 rejected exist besides it, and it is accepted in the index too


@then('the vote records the neighbourhood as not available because "{reason}"')
def step_unavailable(context, reason):
    assert context.vote_numbers["available"] is False and reason in context.vote_numbers["reason"], context.vote_numbers


@given("a person's vote that recorded its neighbourhood")
def step_person_vote(context):
    numbers = {"schema": "reference-vote-neighbours/v1", "available": True, "maxSimilarityAccepted": 0.81, "cyclotronConfidence": 0.62}
    context.vote_row = {"id": "r-v1", "lineageId": "r", "curationStatus": "accepted", "curationStatusUpdatedAt": "2026-12-13T00:00:00Z",
                        **vote_fields("human", neighbours=numbers)}


@then("reading the Reference's latest vote shows the neighbourhood")
def step_reads(context):
    assert latest_vote(context.vote_row)["neighbours"]["maxSimilarityAccepted"] == 0.81


@when("a machine's vote is written over it")
def step_machine_vote(context):
    context.vote_row.update(vote_fields("cyclotron"))


@then("the Reference's vote fields clear the neighbourhood")
def step_cleared(context):
    assert context.vote_row["curationNeighbours"] is None and latest_vote(context.vote_row)["neighbours"] is None
