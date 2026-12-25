"""One-time move of monitor definitions into the monitoring table's records (PPY-596f35, slice b). Dry run first; idempotent.

What lives only outside the table today, and where it goes:

* The monitors file (``monitors.txt``, one monitor id per line, kept in Git until PPY-480dea removed it) becomes the roster rows (``MONITORS`` / ``MONITOR#<id>``) that ``monitor_settings.Roster`` lists.
* The saved-posts entries of the stack parameter ``BookmarkMonitorConfig`` (an SSM parameter, version-pinned in ``infra/pipeline/stacks.json``) become the monitor's own ``binding`` and
  ``xRead`` fields of its ``MONITOR#<id>`` / ``CONFIG`` record.
* The router configs are already in the table (the stack's applier wrote them at every release until PPY-480dea removed it). Nothing is copied. The applier, the files and the
  parameter are gone (no dual source, no fallback read): after this move a monitor lives only in its records.

``plan`` never writes; ``apply`` writes the same actions. The SSM text is read by the caller and passed in, so no account or endpoint is in this repository, and the printed plan names no
account id or endpoint.
"""
from __future__ import annotations

import json
from typing import Any, Mapping

from . import monitor_types
from .monitor_roster import Roster
from .monitoring import SOURCE_TYPES

SAVED = ("x-bookmarks", "x-likes")
READ_KEYS = ("connectionFunction", "cycleCap", "cycleDay", "postPrice", "userPrice")


def _roster_ids(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def plan(roster: Roster, *, monitors_txt: str, saved_posts: str | None) -> dict:
    """The actions the move would take, and the problems that stop it (every one listed)."""
    actions, problems = [], []
    have = set(roster.ids())
    for monitor_id in _roster_ids(monitors_txt):
        config = roster.get(monitor_id, "CONFIG")
        if monitor_id in have:
            actions.append({"monitor": monitor_id, "do": "roster", "state": "unchanged"})
        elif config is None:
            actions.append({"monitor": monitor_id, "do": "roster", "state": "skipped", "why": "it has no CONFIG record (a router-only entry); the router config stays as it is"})
        else:
            actions.append({"monitor": monitor_id, "do": "roster", "state": "add", "sourceType": monitor_types.type_of(config)})
    entries: Mapping[str, Any] = json.loads(saved_posts) if saved_posts else {}
    for monitor_id, entry in sorted(entries.items()):
        config = roster.get(monitor_id, "CONFIG")
        binding = (entry or {}).get("binding") or {}
        if config is None or monitor_types.type_of(config) not in SAVED:
            problems.append(f"{monitor_id}: the saved-posts entry has no x-bookmarks or x-likes monitor record to move into")
            continue
        missing = [key for key in READ_KEYS if (entry or {}).get(key) is None]
        wanted_binding = {"publication": binding.get("publication"), "corpusId": binding.get("corpus_id"), "endpoint": binding.get("endpoint"), "tenantId": binding.get("tenant_id"),
                          "siteId": binding.get("site_id"), "accountId": binding.get("account_id")}
        if missing or any(not value for value in wanted_binding.values()):
            problems.append(f"{monitor_id}: the saved-posts entry lacks {', '.join(missing + [k for k, v in wanted_binding.items() if not v])}")
            continue
        wanted_read = {key: entry[key] if key in ("connectionFunction", "cycleDay") else str(entry[key]) for key in READ_KEYS}
        state = "unchanged" if config.get("binding") == wanted_binding and config.get("xRead") == wanted_read else "write"
        actions.append({"monitor": monitor_id, "do": "binding+xRead", "state": state, "binding": wanted_binding if state == "write" else None, "xRead": wanted_read if state == "write" else None})
    return {"actions": actions, "problems": problems}


def shown(result: dict) -> list[str]:
    """Printable lines: what moves, never an account id or an endpoint."""
    return [f"{a['monitor']}: {a['do']} {a['state']}{' (' + a['why'] + ')' if a.get('why') else ''}" for a in result["actions"]] + [f"PROBLEM {p}" for p in result["problems"]]


def apply(roster: Roster, result: dict) -> dict:
    if result["problems"]:
        raise ValueError("The move is not applied while it has problems: " + "; ".join(result["problems"]))
    done = []
    for action in result["actions"]:
        if action["state"] in ("unchanged", "skipped"):
            continue
        monitor_id = action["monitor"]
        if action["do"] == "roster":
            config = roster.get(monitor_id, "CONFIG") or {}
            roster.register(monitor_id, str(action.get("sourceType") or monitor_types.type_of(config)), config.get("ownerPublication"))
        else:
            config = roster.get(monitor_id, "CONFIG")
            roster.put(monitor_id, "CONFIG", {**{k: v for k, v in config.items() if k not in ("pk", "sk")}, "binding": action["binding"], "xRead": action["xRead"]})
        done.append(monitor_id)
    return {"applied": done}


def command(argv: list[str], *, table=None, out=print) -> int:
    """``papyrus monitors migrate [--apply] --monitors-file FILE [--saved-posts-parameter NAME] [--saved-posts-version N]``."""
    import argparse

    p = argparse.ArgumentParser(prog="papyrus monitors migrate")
    p.add_argument("--monitors-file", required=True, help="a text file of monitor ids, one per line (the roster to seed)")
    p.add_argument("--saved-posts-parameter", help="the SSM parameter holding the saved-posts entries (read once, never written)")
    p.add_argument("--saved-posts-version", type=int)
    p.add_argument("--apply", action="store_true", help="write the moves; without it nothing is written")
    args = p.parse_args(argv)
    from .monitoring_web_queries import monitoring_table

    table = table or monitoring_table()
    saved = None
    if args.saved_posts_parameter:
        import boto3

        name = f"{args.saved_posts_parameter}:{args.saved_posts_version}" if args.saved_posts_version else args.saved_posts_parameter
        saved = boto3.client("ssm").get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    roster = Roster(table)
    with open(args.monitors_file) as handle:
        result = plan(roster, monitors_txt=handle.read(), saved_posts=saved)
    for line in shown(result):
        out(line)
    if not args.apply:
        out("Dry run: nothing was written. Run again with --apply to write these moves.")
        return 1 if result["problems"] else 0
    if result["problems"]:
        out("Nothing was written: fix the problems above first.")
        return 2
    out(json.dumps(apply(roster, result)))
    return 0
