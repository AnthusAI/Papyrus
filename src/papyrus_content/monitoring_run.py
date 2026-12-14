"""``papyrus monitors run ID``: run one monitor by hand through the collector, ignoring a mode's interval (PPY-596f35).

The monitor's own record says what it is; this only asks the collector to run it now (``force``). It needs AWS credentials (the operator lane) because it invokes the collector function,
which is the one thing the signed-in data API does not do yet. The site's X read budget applies to an X monitor: a call that would pass it is not made.
"""
from __future__ import annotations

import argparse
import json
from typing import Callable

FUNCTION = "papyrus-monitoring-collector"


def run(argv: list[str], *, invoke: Callable | None = None, out: Callable = print) -> int:
    p = argparse.ArgumentParser(prog="papyrus monitors run")
    p.add_argument("monitor", help="the monitor id")
    p.add_argument("--mode", action="append", choices=("sections", "searches", "trends"), help="an X news monitor: run only this mode (repeat for several)")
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
