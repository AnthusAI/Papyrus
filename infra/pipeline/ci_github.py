"""The few GitHub calls the local gate makes, through the `gh` CLI and the login already on this machine. Tests replace it with a fake."""
from __future__ import annotations

import json
import subprocess

CALL_TIMEOUT_SECONDS = 60  # a call that hangs must not stop the worker from watching its run and renewing its lease


class NotFound(Exception):
    """GitHub answered 404."""


class Conflict(Exception):
    """GitHub answered 422: the ref exists (or is gone), or the update is not a fast-forward of what is there."""


class GitHub:
    def __init__(self, repo: str) -> None:
        self.repo = repo

    def _run(self, args: list[str]) -> str:
        """The answer's text. Any failure other than 404 and 422 (no network, a time-out, a server error) is a subprocess.CalledProcessError."""
        try:
            done = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=CALL_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as error:
            raise subprocess.CalledProcessError(124, ["gh", "api", *args], "", f"no answer in {CALL_TIMEOUT_SECONDS}s") from error
        if done.returncode != 0:
            message = done.stderr + done.stdout
            if "HTTP 404" in message:
                raise NotFound(message.strip())
            if "HTTP 422" in message:
                raise Conflict(message.strip())
            raise subprocess.CalledProcessError(done.returncode, ["gh", "api", *args], done.stdout, done.stderr)
        return done.stdout

    def get(self, path: str):
        return json.loads(self._run([f"repos/{self.repo}/{path}"]))

    def get_all(self, path: str) -> list:
        items: list = []
        page = 1
        joiner = "&" if "?" in path else "?"
        while True:
            chunk = self.get(f"{path}{joiner}per_page=100&page={page}")
            items += chunk
            if len(chunk) < 100:
                return items
            page += 1

    def send(self, method: str, path: str, **fields):
        args = ["-X", method, f"repos/{self.repo}/{path}"]
        for key, value in fields.items():
            for item in (value if isinstance(value, list) else [value]):
                args += ["-f", f"{key}{'[]' if isinstance(value, list) else ''}={item}"]
        out = self._run(args)
        return json.loads(out) if out.strip() else {}
