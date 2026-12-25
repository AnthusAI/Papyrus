"""Checking a Tactus procedure file for a caller that does not carry Tactus.

The hosted tools function is close to Lambda's size limit, so it does not bundle Tactus. It sends the source to the procedure runner, whose image already has it, and gets
back what registering needs: the input schema, the description and the skill folders the agents name.

The runner answers checks under the alias ``check`` and nothing else there, so a role allowed to invoke only the alias can start no procedure and forge no site's wake. The
source is checked in a process of its own with a time limit and none of the runner's credentials: it is code a caller sent. That process validates the source and never
runs the procedure, and it can neither reach the network nor start another program.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping

CHECKER_FUNCTION_VARIABLE = "PAPYRUS_PROCEDURE_CHECKER_FUNCTION"
CHECK_ALIAS = "check"
CHECK_REQUEST = "checkProcedureSource"
SECONDS_FOR_ONE_CHECK = 14
SECONDS_TO_WAIT_FOR_AN_ANSWER = 18
ENVIRONMENT_OF_THE_CHECKING_PROCESS = ("PATH", "PYTHONPATH", "LD_LIBRARY_PATH", "LAMBDA_TASK_ROOT", "HOME", "LANG")


REFUSED_IN_THE_CHECKING_PROCESS = frozenset({
    "socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo",
    "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty", "pty.spawn",
})


def is_check_invocation(context: Any) -> bool:
    """Whether the runner was invoked under the check alias: read from the ARN Lambda says it was invoked by, never from the message."""
    qualifier = str(getattr(context, "invoked_function_arn", "") or "").split(":")[7:]
    return qualifier == [CHECK_ALIAS]


def close_the_network_to_this_process() -> None:
    """From here on this process can open no connection and start no program, which could open one for it. It cannot be undone."""
    def refuse(event: str, _arguments: tuple) -> None:
        if event in REFUSED_IN_THE_CHECKING_PROCESS:
            raise PermissionError(f"The check of a procedure's source may not use {event}.")

    sys.addaudithook(refuse)


def check_result(source: str) -> dict[str, Any]:
    from .site_procedures import skill_directories, tactus_registry

    try:
        registry = tactus_registry(source)
    except ValueError as invalid:
        return {"ok": False, "problem": str(invalid)}
    return {"ok": True, "declaredInputs": registry.input_schema or {}, "description": registry.description or "", "skillDirectories": skill_directories(registry)}


def answer_check_request(event: Any, *, timeout_seconds: float = SECONDS_FOR_ONE_CHECK) -> dict[str, Any]:
    """The runner's answer under the check alias. A request that is anything else, a wake included, is refused."""
    request = event.get(CHECK_REQUEST) if isinstance(event, dict) and set(event) == {CHECK_REQUEST} else None
    source = request.get("source") if isinstance(request, dict) else None
    if not isinstance(source, str):
        raise ValueError("The check alias answers only a request to check a procedure's source.")
    environment = {name: os.environ[name] for name in ENVIRONMENT_OF_THE_CHECKING_PROCESS if name in os.environ}
    environment["PYTHONPATH"] = os.pathsep.join(os.path.abspath(entry) for entry in (str(Path(__file__).parents[1]), *environment.get("PYTHONPATH", "").split(os.pathsep)) if entry)
    with tempfile.TemporaryDirectory(prefix="papyrus-check-") as folder:
        source_path, result_path = Path(folder, "procedure.tac"), Path(folder, "result.json")
        source_path.write_text(source, encoding="utf-8")
        try:
            finished = subprocess.run([sys.executable, "-m", "papyrus_content.procedure_source_check", str(source_path), str(result_path)], cwd=folder, env=environment, capture_output=True, text=True,
                                      timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            return {"ok": False, "problem": f"Tactus did not finish checking the procedure in {timeout_seconds:g} seconds."}
        if not result_path.is_file():
            print(finished.stderr[-4000:], file=sys.stderr)
            raise RuntimeError(f"The checking process exited {finished.returncode} without a result.")
        return json.loads(result_path.read_text(encoding="utf-8"))


def _invoke_checker(function_name: str, source: str) -> dict[str, Any]:
    import boto3
    from botocore.config import Config

    client = boto3.client("lambda", config=Config(connect_timeout=3, read_timeout=SECONDS_TO_WAIT_FOR_AN_ANSWER, retries={"total_max_attempts": 1}))
    answer = client.invoke(FunctionName=function_name, InvocationType="RequestResponse", Payload=json.dumps({CHECK_REQUEST: {"source": source}}).encode("utf-8"))
    if answer.get("FunctionError"):
        raise RuntimeError(f"The checker failed: {answer['FunctionError']}")
    return json.loads(answer["Payload"].read())


def registry_from_the_checker(source: str, *, environ: Mapping[str, str] | None = None) -> SimpleNamespace:
    """What ``site_procedures.tactus_registry`` gives, asked of the runner: an invalid file is the same ``ValueError``."""
    from .command_runner import Unavailable

    function_name = ((os.environ if environ is None else environ).get(CHECKER_FUNCTION_VARIABLE) or "").strip()
    if not function_name:
        raise Unavailable("This site's hosted tools have no procedure checker, so a procedure file cannot be registered here. Run papyrus procedures register from the command line.")
    try:
        answer = _invoke_checker(function_name, source)
        valid = answer["ok"]
    except Exception as error:   # noqa: BLE001 - whatever stopped the check, nothing was registered, and the cause is for the log
        print(json.dumps({"procedureCheck": "failed", "error": f"{type(error).__name__}: {error}"[:500]}), file=sys.__stderr__)
        raise Unavailable("The procedure could not be checked, so nothing was registered. Try again in a minute, or run papyrus procedures register from the command line.") from None
    if not valid:
        raise ValueError(str(answer.get("problem") or "Tactus could not validate the procedure."))
    return SimpleNamespace(input_schema=answer["declaredInputs"], description=answer["description"], agents={"checked": SimpleNamespace(skills=answer["skillDirectories"])})


if __name__ == "__main__":
    close_the_network_to_this_process()
    Path(sys.argv[2]).write_text(json.dumps(check_result(Path(sys.argv[1]).read_text(encoding="utf-8"))), encoding="utf-8")
