"""Record a person's instruction on votes an agent already cast, from a saved list.

Votes cast through an agent before ``--on-instruction-of`` existed carry ``curationDelegation: null``, so the router
never sent them to the Cyclotron. When a person said in words that those votes were their decisions, this writes that
instruction (their name, their words, who relayed them) onto each listed Reference, and nothing else: the status,
the reason, the author, the time and the actor kind stay exactly as they were. The vote stays an agent's vote on the
record; with a named person and words it counts as theirs (``reference_vote.vote_standing``).

The list is a saved JSON array of the Reference records as they were (``id`` and their vote fields). A record that has
changed since the list was saved, or already carries a delegation, is skipped and counted. ``--undo`` puts each listed
record's saved delegation back, so the whole step can be reversed from the same list. ``--dry-run`` counts and writes
nothing.
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from .reference_vote import _delegation_of

#: The vote fields that must still be what the list saved, or the vote was changed by someone since and is not touched.
GUARDED = ("curationStatus", "curationActorKind", "curationStatusUpdatedBy", "curationStatusUpdatedAt", "curationStatusReason")


def delegation(name: str, quote: str, relayed_by: str) -> dict[str, str]:
    """The stored instruction, in the shape ``references reject --on-instruction-of`` records."""
    name, quote = name.strip(), quote.strip()
    if not name or not quote:
        raise ValueError("Name the person (--on-instruction-of) and quote their words (--quote).")
    return {"onInstructionOf": name, "instruction": quote, "relayedBy": relayed_by.strip() or "agent"}


def run(client: Any, saved: Sequence[Mapping[str, Any]], *, apply: bool, instruction: Mapping[str, str] | None = None,
        undo: bool = False) -> dict[str, Any]:
    """Record ``instruction`` on each saved Reference (or, with ``undo``, restore each one's saved delegation)."""
    counts: Counter[str] = Counter()
    writes: list[dict[str, Any]] = []
    for row in saved:
        counts["listed"] += 1
        current = client.get_record("Reference", row["id"])
        if not current:
            counts["missing"] += 1
            continue
        if undo:
            wanted = row.get("curationDelegation") or None
            if (_delegation_of(current.get("curationDelegation")) or None) == (_delegation_of(wanted) or None):
                counts["alreadyAsSaved"] += 1
                continue
            writes.append({"id": row["id"], "curationDelegation": wanted})
            continue
        if any((current.get(field) or None) != (row.get(field) or None) for field in GUARDED):
            counts["changedSince"] += 1
            continue
        if _delegation_of(current.get("curationDelegation")):
            counts["alreadyRecorded"] += 1
            continue
        writes.append({"id": row["id"], "curationDelegation": json.dumps(dict(instruction), sort_keys=True)})
    if apply:
        for write in writes:
            client.update_record("Reference", write)
    return {"dryRun": not apply, "undo": undo, **{key: counts[key] for key in ("listed", "missing", "changedSince", "alreadyRecorded", "alreadyAsSaved")},
            "planned": len(writes), "written": len(writes) if apply else 0}


def references_record_instruction(flags: list[str]) -> None:
    """papyrus references record-instruction --from <saved.json> --on-instruction-of <name> --quote <words> [--relayed-by <who>] [--undo] [--dry-run]."""
    from pathlib import Path

    from .graphql_authoring import create_authoring_client
    from .options import parse_options, resolve_mutation_apply

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "references record-instruction")
    undo = bool(options.get("undo"))
    saved = json.loads(Path(str(options["from"])).read_text(encoding="utf-8"))
    instruction = None if undo else delegation(str(options.get("on-instruction-of") or ""), str(options.get("quote") or ""),
                                              str(options.get("relayed-by") or "agent"))
    client, _ = create_authoring_client()
    result = run(client, saved, apply=apply, instruction=instruction, undo=undo)
    label = "references\trecord-instruction"
    print(f"{label}\tmode\t{'apply' if apply else 'dry-run'}{' (undo)' if undo else ''}")
    for key in ("listed", "missing", "changedSince", "alreadyRecorded", "alreadyAsSaved", "planned", "written"):
        print(f"{label}\t{key}\t{result[key]}")
