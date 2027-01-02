"""`papyrus procedures convert-run-bodies`: there is nothing left to convert, by design (PPY-8b131e).

It once moved the input, normalized input, output and error that runs recorded before PPY-8b131e out of their rows and into each run's stored body
(run_bodies.py). That finished on every site, and the four fields were then dropped from the data schema, so no run row can hold a body any more
and the command has nothing to read. It is kept so that a script or a runbook that still calls it gets a plain answer instead of an unknown command.
It reads nothing and writes nothing.
"""
from __future__ import annotations

import json

COMMAND = "procedures convert-run-bodies"
STATUS = "nothing-to-convert"
REASON = "run rows hold no body fields; a run's input, output and error are its stored body"


def convert_all(client=None, *, apply: bool = False, now: str | None = None) -> dict[str, object]:
    """Always the same answer, and no call to the backend."""
    return {"status": STATUS, "reason": REASON, "converted": 0, "filled": 0, "already": 0, "runs": 0}


def procedures_convert_run_bodies(flags: list[str]) -> None:
    """`papyrus procedures convert-run-bodies [--json]`"""
    from .options import parse_options

    options = parse_options(flags)
    result = convert_all()
    if options.get("json"):
        print(json.dumps({"ok": True, "command": COMMAND, **result}, indent=2, sort_keys=True))
        return
    print(f"procedures\tconvert-run-bodies\t{STATUS}\t{REASON}")
