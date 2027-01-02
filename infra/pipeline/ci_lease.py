"""One lease per pull request, kept on GitHub, so several machines test different pull requests at once and never the same one (PPY-61aec4, PPY-75386a).

The lease of pull request N is the ref `refs/ci-lease/pr-N`. It points at a commit whose message says who holds it, which head commit it is testing
and since when, or that it is released. Every change is a fast-forward of the commit the changer last saw (a new commit whose parent is that one), and
GitHub refuses a ref update that is not a fast-forward. So when two machines try to take the same pull request at the same moment, exactly one update is
accepted and the other gets a conflict and goes on to the next pull request; nobody can overwrite a lease they did not read. A lease whose newest commit
is older than the time to live is expired: a machine that was shut or closed mid-run stops blocking that pull request after that long, and a holder that
finds its own lease taken over stops its run. The holder is a random id made when the worker starts, never a host name.

A lease ref is deleted only once its pull request is no longer open (`tidy`): nobody takes the lease of a closed pull request, so the delete, which
GitHub cannot make conditional, races with nothing. The commit's tree is the tree of the develop tip (any tree that exists will do). No branch or tag
is touched.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from ci_github import Conflict, NotFound

PREFIX = "ci-lease/pr-"
TIME_TO_LIVE_SECONDS = 300
HEARTBEAT_SECONDS = 60


def ref_of(number: int) -> str:
    return f"{PREFIX}{number}"


def _parse_time(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


@dataclass(frozen=True)
class LeaseState:
    """What a pull request's lease says now."""

    number: int
    sha: str  # the lease commit
    held: bool
    holder: str
    running: str  # the head commit under test
    started: float  # when the run began, seconds since the epoch
    beat: float  # the newest heartbeat
    live: bool  # held, with a heartbeat within the time to live


class LeaseBook:
    """Reads the leases. A lease commit never changes, so each one is fetched once."""

    def __init__(self, github, now: Callable[[], float] = time.time, time_to_live: int = TIME_TO_LIVE_SECONDS) -> None:
        self.github, self.now, self.time_to_live = github, now, time_to_live
        self._commits: dict[str, dict] = {}

    def _state(self, number: int, sha: str) -> LeaseState:
        if sha not in self._commits:
            self._commits[sha] = self.github.get(f"git/commits/{sha}")
        commit = self._commits[sha]
        fields = dict(line.split(": ", 1) for line in commit["message"].splitlines() if ": " in line)
        beat = _parse_time(commit["committer"]["date"])
        held = commit["message"].startswith("ci lease held")
        return LeaseState(
            number=number, sha=sha, held=held, holder=fields.get("holder", ""), running=fields.get("running", ""),
            started=_parse_time(fields["started"]) if fields.get("started") else beat, beat=beat, live=held and self.now() - beat <= self.time_to_live,
        )

    def read(self, number: int) -> LeaseState | None:
        try:
            sha = self.github.get(f"git/ref/{ref_of(number)}")["object"]["sha"]
        except NotFound:
            return None
        return self._state(number, sha)

    def all(self) -> dict[int, LeaseState]:
        found, seen = {}, {}
        for ref in self.github.get(f"git/matching-refs/{PREFIX}"):
            tail = ref["ref"].removeprefix(f"refs/{PREFIX}")
            if tail.isdigit():
                state = self._state(int(tail), ref["object"]["sha"])
                found[state.number] = state
                seen[state.sha] = self._commits[state.sha]
        self._commits = seen  # keep only what is still pointed at
        return found

    def tidy(self, leases: dict[int, LeaseState], open_numbers: set[int]) -> list[int]:
        """Delete the leases of pull requests that are no longer open and that nobody holds. Returns their numbers."""
        gone = [n for n, lease in leases.items() if n not in open_numbers and not lease.live]
        for number in gone:
            try:
                self.github.send("DELETE", f"git/refs/{ref_of(number)}")
            except (Conflict, NotFound):
                pass  # another worker deleted it first
        return gone


class Lease:
    """The one lease a worker holds at a time."""

    def __init__(self, github, holder: str | None = None, now: Callable[[], float] = time.time, time_to_live: int = TIME_TO_LIVE_SECONDS) -> None:
        self.github = github
        self.holder = holder or uuid.uuid4().hex[:12]
        self.now = now
        self.book = LeaseBook(github, now, time_to_live)
        self.number: int | None = None  # the pull request it holds
        self.sha: str | None = None  # the newest lease commit this holder wrote
        self.started = 0.0
        self._tree: str | None = None

    def _base_tree(self) -> str:
        if self._tree is None:
            tip = self.github.get("git/ref/heads/develop")["object"]["sha"]
            self._tree = self.github.get(f"git/commits/{tip}")["tree"]["sha"]
        return self._tree

    def _commit(self, state: str, running: str, parent: str | None) -> str:
        started = datetime.fromtimestamp(int(self.started), timezone.utc).isoformat()
        message = f"ci lease {state}\n\nholder: {self.holder}\nrunning: {running}\nstarted: {started}\n"
        fields = {"message": message, "tree": self._base_tree()}
        if parent:
            fields["parents"] = [parent]
        return self.github.send("POST", "git/commits", **fields)["sha"]

    def acquire(self, number: int, running: str) -> bool:
        """Take pull request `number` for a run of its head commit `running`. False when another machine holds a live lease or won the race to take it."""
        if self.sha is not None:
            raise RuntimeError(f"this worker still holds the lease of #{self.number}")
        current = self.book.read(number)
        if current and current.live and current.holder != self.holder:
            return False
        self.started = self.now()
        created = self._commit("held", running, current.sha if current else None)
        try:
            if current is None:
                self.github.send("POST", "git/refs", ref=f"refs/{ref_of(number)}", sha=created)
            else:
                self.github.send("PATCH", f"git/refs/{ref_of(number)}", sha=created)  # accepted only as a fast-forward of what was read
        except Conflict:
            return False
        self.number, self.sha = number, created
        return True

    def refresh(self, running: str) -> bool:
        """Show this machine is alive. False means the lease was taken over: stop the run."""
        if self.sha is None:
            return False
        created = self._commit("held", running, self.sha)
        try:
            self.github.send("PATCH", f"git/refs/{ref_of(self.number)}", sha=created)
        except Conflict:
            current = self.book.read(self.number)
            if current and current.held and current.holder == self.holder:  # our own update whose answer was lost on the way
                self.sha = current.sha
                return True
            self.number = self.sha = None
            return False
        self.sha = created
        return True

    def release(self) -> None:
        if self.sha is None:
            return
        number, parent = self.number, self.sha
        self.number = self.sha = None  # whatever happens next, this worker no longer relies on it; an unreleased lease expires
        try:
            self.github.send("PATCH", f"git/refs/{ref_of(number)}", sha=self._commit("released", "", parent))
        except Conflict:
            pass  # taken over already; nothing of ours to release
