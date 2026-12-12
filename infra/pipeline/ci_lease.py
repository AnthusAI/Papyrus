"""The one-run-at-a-time lease, kept on GitHub so that any machine can take over and none holds state (PPY-61aec4).

The lease is the ref `refs/ci-lease/run`. It points at a commit whose message says who holds it and what it is running, or that it is released.
Every change is a fast-forward of the commit the changer last saw (a new commit whose parent is that one), and GitHub refuses a ref update that
is not a fast-forward. So when two machines try to take the lease at the same moment, exactly one update is accepted and the other gets a
conflict; nobody deletes anything, and nobody can overwrite a lease they did not read. A lease whose newest commit is older than the time to
live is expired: a machine that was shut or closed mid-run stops blocking the queue after that long, and a holder that finds its own lease taken
over stops its run. The holder is a random id made when the worker starts, never a host name.

The commit's tree is the tree of the develop tip (any tree that exists in the repository will do). No branch or tag is touched.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime
from typing import Callable

from ci_queue import Conflict, NotFound

REF = "ci-lease/run"
TIME_TO_LIVE_SECONDS = 300
HEARTBEAT_SECONDS = 60


def _parse_time(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


class Lease:
    def __init__(self, github, holder: str | None = None, now: Callable[[], float] = time.time, time_to_live: int = TIME_TO_LIVE_SECONDS) -> None:
        self.github = github
        self.holder = holder or uuid.uuid4().hex[:12]
        self.now = now
        self.time_to_live = time_to_live
        self.sha: str | None = None  # the newest lease commit this holder wrote
        self._tree: str | None = None

    def _base_tree(self) -> str:
        if self._tree is None:
            tip = self.github.get("git/ref/heads/develop")["object"]["sha"]
            self._tree = self.github.get(f"git/commits/{tip}")["tree"]["sha"]
        return self._tree

    def _commit(self, state: str, running: str, parent: str | None) -> str:
        message = f"ci lease {state}\n\nholder: {self.holder}\nrunning: {running}\n"
        fields = {"message": message, "tree": self._base_tree()}
        if parent:
            fields["parents"] = [parent]
        return self.github.send("POST", "git/commits", **fields)["sha"]

    def _read(self) -> dict | None:
        try:
            sha = self.github.get(f"git/ref/{REF}")["object"]["sha"]
        except NotFound:
            return None
        commit = self.github.get(f"git/commits/{sha}")
        fields = dict(line.split(": ", 1) for line in commit["message"].splitlines() if ": " in line)
        return {
            "sha": sha,
            "state": commit["message"].split("\n", 1)[0].removeprefix("ci lease "),
            "holder": fields.get("holder", ""),
            "age": self.now() - _parse_time(commit["committer"]["date"]),
        }

    def acquire(self, running: str) -> bool:
        """Take the lease for a run of `running` (a commit sha). False when another machine holds a live lease or won the race to take it."""
        current = self._read()
        if current is None:
            created = self._commit("held", running, None)
            try:
                self.github.send("POST", "git/refs", ref=f"refs/{REF}", sha=created)
            except Conflict:
                return False
            self.sha = created
            return True
        if current["state"] == "held" and current["age"] <= self.time_to_live and current["holder"] != self.holder:
            return False
        created = self._commit("held", running, current["sha"])
        try:
            self.github.send("PATCH", f"git/refs/{REF}", sha=created)  # accepted only as a fast-forward of what was read
        except Conflict:
            return False
        self.sha = created
        return True

    def refresh(self, running: str) -> bool:
        """Show this machine is alive. False means the lease was taken over: stop the run."""
        if self.sha is None:
            return False
        created = self._commit("held", running, self.sha)
        try:
            self.github.send("PATCH", f"git/refs/{REF}", sha=created)
        except Conflict:
            self.sha = None
            return False
        self.sha = created
        return True

    def release(self) -> None:
        if self.sha is None:
            return
        created = self._commit("released", "", self.sha)
        try:
            self.github.send("PATCH", f"git/refs/{REF}", sha=created)
        except Conflict:
            pass  # taken over already; nothing of ours to release
        self.sha = None
