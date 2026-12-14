"""``papyrus monitors x-news-configure``, ``x-news-run`` and ``x-news-status``: set up and run an X news monitor (PPY-596f35).

The monitor is one item of the monitoring table (``MONITOR#<id>`` / ``CONFIG``, source type ``x-news``), like every collector monitor. These commands change its modes (``sections``,
``searches``, ``trends``) and each mode's frequency and lookback window, run it by hand and show when each mode is next due. They need AWS credentials (the operator lane), write
unless ``--dry-run``, and never touch the stack's schedule or the site's X budget: a monitor is read by the shared tick only when the stack's own setting names it.
"""
from __future__ import annotations

import argparse
import json
import time
from typing import Callable

from .monitoring_cloud import DynamoStore, _validate_config, pk

FUNCTION = "papyrus-monitoring-collector"
DEFAULT_INTERVAL_SECONDS = 43_200   # the shared tick: twice a day


def _truth(text: str) -> bool:
    if text.lower() not in {"1", "true", "yes", "on", "0", "false", "no", "off"}:
        raise argparse.ArgumentTypeError("use true or false")
    return text.lower() in {"1", "true", "yes", "on"}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="papyrus monitors x-news-configure")
    p.add_argument("--monitor", required=True, help="the monitor id, for example news-mom")
    p.add_argument("--mode", choices=("sections", "searches", "trends"), required=True)
    p.add_argument("--settings-file", help="a JSON file with the monitor's \"binding\" (publication, corpusId, endpoint, tenantId, siteId, accountId) and \"xRead\" (connectionFunction, cycleCap, "
                                           "cycleDay, postPrice, userPrice, optionally newsStoryPrice and trendsPrice): makes the monitor, or replaces those two settings. Keep the file out of Git.")
    p.add_argument("--every-days", type=int, help="run this mode when this many days have passed since its last run (default 7)")
    p.add_argument("--window-hours", type=int, help="look back this many hours, 1 to 720 (default: the same as --every-days)")
    p.add_argument("--section", action="append", help="sections: search for this Section id (repeat for several); leave out for every enabled Section")
    p.add_argument("--all-sections", action="store_true", help="sections: search for every enabled Section")
    p.add_argument("--base-results", type=int, help="sections: stories asked for the busiest Section (thinner Sections ask for more)")
    p.add_argument("--count-days", type=int, help="sections: count each Section's recent References over this many days (default 30)")
    p.add_argument("--query", action="append", help="searches: a search to run (repeat for several; replaces the list)")
    p.add_argument("--max-results", type=int, help="searches: stories asked for each search")
    p.add_argument("--follow-with-news", type=_truth, help="trends: also search news for each trend")
    p.add_argument("--news-results-per-trend", type=int)
    p.add_argument("--off", action="store_true", help="turn this mode off (its settings are kept)")
    p.add_argument("--dry-run", action="store_true", help="show the config this would write and write nothing")
    return p


def apply_settings(item: dict, args: argparse.Namespace) -> dict:
    modes = {k: dict(v) for k, v in (item.get("newsModes") or {}).items()}
    mode = modes.setdefault(args.mode, {})
    for flag, key in (("every_days", "everyDays"), ("window_hours", "windowHours"), ("base_results", "baseResults"), ("count_days", "countDays"),
                      ("max_results", "maxResults"), ("follow_with_news", "followWithNews"), ("news_results_per_trend", "newsResultsPerTrend")):
        if getattr(args, flag) is not None:
            mode[key] = getattr(args, flag)
    if args.all_sections:
        mode["sectionIds"] = None
    if args.section:
        mode["sectionIds"] = args.section
    if args.query:
        mode["queries"] = args.query
    mode["enabled"] = not args.off
    return {**item, "newsModes": modes}


def configure(argv: list[str], *, table=None, out: Callable = print) -> int:
    args = parser().parse_args(argv)
    from .monitoring_web_queries import monitoring_table

    table = table or monitoring_table()
    key = {"pk": pk(args.monitor), "sk": "CONFIG"}
    item = table.get_item(Key=key, ConsistentRead=True).get("Item")
    given = json.loads(open(args.settings_file).read()) if args.settings_file else {}
    if item is None:
        if not given:
            out(f"There is no monitor {args.monitor}. Pass --settings-file with its binding and xRead to make it.")
            return 2
        item = {**key, "sourceType": "x-news", "sourceUrl": "https://api.x.com", "intervalSeconds": DEFAULT_INTERVAL_SECONDS, "enabled": True}
    elif item.get("sourceType") != "x-news":
        out(f"{args.monitor} is a {item.get('sourceType')} monitor, not an x-news monitor.")
        return 2
    try:
        updated = apply_settings({**item, **{k: v for k, v in given.items() if k in ("binding", "xRead")}}, args)
        _validate_config(updated)
    except ValueError as error:
        out(f"Refused: {error}")
        return 2
    out(json.dumps({k: v for k, v in updated.items() if k not in ("pk", "sk", "binding")}, sort_keys=True, default=str))   # the binding names accounts: never echoed
    if args.dry_run:
        out("Dry run: nothing was written.")
        return 0
    table.put_item(Item=json.loads(json.dumps(updated, default=str), parse_float=__import__("decimal").Decimal))
    out(f"Wrote {args.monitor}. The shared schedule reads it only when the stack's own setting names it; until then it runs when you run it.")
    return 0


def status(argv: list[str], *, table=None, now: float | None = None, out: Callable = print) -> int:
    p = argparse.ArgumentParser(prog="papyrus monitors x-news-status")
    p.add_argument("--monitor", required=True)
    args = p.parse_args(argv)
    from .announcements.x_news import status_of, validate_modes
    from .monitoring_web_queries import monitoring_table

    table = table or monitoring_table()
    config = table.get_item(Key={"pk": pk(args.monitor), "sk": "CONFIG"}, ConsistentRead=True).get("Item")
    if not config or config.get("sourceType") != "x-news":
        out(f"{args.monitor} is not an x-news monitor.")
        return 2
    state = DynamoStore(table).get_state(args.monitor) or {}
    shown = status_of(validate_modes(config.get("newsModes")), state.get("modes"))
    out(json.dumps({"monitor": args.monitor, "enabled": config.get("enabled") is not False, "lastStatus": state.get("lastStatus"), "modes": shown}, sort_keys=True, default=str))
    return 0


def run(argv: list[str], *, invoke: Callable | None = None, out: Callable = print) -> int:
    p = argparse.ArgumentParser(prog="papyrus monitors x-news-run")
    p.add_argument("--monitor", required=True)
    p.add_argument("--mode", action="append", choices=("sections", "searches", "trends"), help="run only this mode (repeat for several); the interval is ignored")
    p.add_argument("--function", default=FUNCTION)
    args = p.parse_args(argv)
    if invoke is None:
        import boto3

        def invoke(event):
            answer = boto3.client("lambda").invoke(FunctionName=args.function, InvocationType="RequestResponse", Payload=json.dumps(event).encode())
            if answer.get("FunctionError"):
                raise RuntimeError("The monitor run failed; read its RUN# receipt.")
            return json.loads(answer["Payload"].read())
    out(json.dumps(invoke({"monitorId": args.monitor, "force": True, **({"modes": args.mode} if args.mode else {})}), sort_keys=True, default=str))
    return 0


def x_news_configure_command(argv: list[str]) -> int:
    return configure(argv)


def x_news_status_command(argv: list[str]) -> int:
    return status(argv)


def x_news_run_command(argv: list[str]) -> int:
    return run(argv)
