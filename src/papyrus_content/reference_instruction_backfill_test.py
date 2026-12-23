"""The instruction backfill records a person's words on an agent's earlier votes and nothing else."""
import json

import pytest

from papyrus_content import reference_instruction_backfill as backfill
from papyrus_content.reference_vote import vote_fields, vote_standing


class FakeClient:
    def __init__(self, references):
        self.references = {row["id"]: dict(row) for row in references}
        self.updates = []

    def get_record(self, model, record_id):
        assert model == "Reference"
        return self.references.get(record_id)

    def update_record(self, model, payload):
        assert model == "Reference"
        self.updates.append(payload)
        self.references[payload["id"]].update(payload)

WORDS = backfill.delegation("Ryan", "These are my decisions.", "Claude Code")


def saved(n, **fields):
    return {"id": f"r{n}-v1", "curationStatus": "rejected", "curationStatusUpdatedBy": "p via signed-in",
            "curationStatusUpdatedAt": "t", "curationStatusReason": "Why.", **vote_fields("agent"), **fields}


def test_it_records_the_instruction_and_changes_nothing_else():
    rows = [saved(1), saved(2)]
    client = FakeClient([dict(r) for r in rows])
    result = backfill.run(client, rows, apply=True, instruction=WORDS)
    assert (result["planned"], result["written"]) == (2, 2)
    for row in rows:
        after = client.references[row["id"]]
        assert vote_standing(after) == "person" and after["curationStatusReason"] == "Why."
        assert set(client.updates[0]) == {"id", "curationDelegation"}


def test_a_dry_run_writes_nothing():
    rows = [saved(1)]
    client = FakeClient([dict(r) for r in rows])
    assert backfill.run(client, rows, apply=False, instruction=WORDS)["planned"] == 1 and client.updates == []


def test_a_vote_changed_since_or_already_carrying_an_instruction_is_skipped():
    rows = [saved(1), saved(2), saved(3)]
    live = [dict(rows[0], curationStatus="accepted"), dict(rows[1], curationDelegation=json.dumps({"delegationId": "d"})), dict(rows[2])]
    client = FakeClient(live)
    result = backfill.run(client, rows, apply=True, instruction=WORDS)
    assert (result["changedSince"], result["alreadyRecorded"], result["written"]) == (1, 1, 1)


def test_undo_restores_the_saved_delegation():
    rows = [saved(1)]
    client = FakeClient([dict(rows[0])])
    backfill.run(client, rows, apply=True, instruction=WORDS)
    result = backfill.run(client, rows, apply=True, undo=True)
    assert result["written"] == 1 and vote_standing(client.references["r1-v1"]) == "machine"


def test_the_instruction_needs_a_name_and_words():
    with pytest.raises(ValueError):
        backfill.delegation("Ryan", " ", "x")
