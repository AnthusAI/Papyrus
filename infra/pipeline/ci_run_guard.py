"""What keeps one machine's runs of the suite in order: one at a time, ended when they stall or run too long, and cleaned up after (PPY-d7531a, PPY-75386a).

On 2026-12-21 a run sat for over 12 hours with every child process at 0% CPU while its worker kept the lease alive, and nothing else was tested. So a run
must show progress: CPU time used by its process tree, or growth of its logs. Time is read from the monotonic clock, which stands still while the Mac
sleeps, so a sleep is neither a stall nor time spent.
"""
from __future__ import annotations

import fcntl
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Callable

STALL_MINUTES = 10
MAXIMUM_MINUTES = 90  # recent suites took 18 to 30 minutes, at background priority under load
STALLED = "stalled"
TOO_LONG = "over the time limit"
IDLE_SHARE = 0.01  # of one core: a hung run's timers use a little CPU, and that is not progress
GRACE_SECONDS = 10
STATE_DIRECTORY = Path.home() / ".papyrus"
KEPT_LOGS = 20
OWNER_MARK = "ci-worker-owner"
SCRATCH_PREFIX = "ci-worker-"


class Watchdog:
    """Says when a run has to be ended. Fed with the total CPU seconds and log bytes of the run so far."""

    def __init__(self, started: float, stall_seconds: float = STALL_MINUTES * 60, maximum_seconds: float = MAXIMUM_MINUTES * 60) -> None:
        self.started, self.stall_seconds, self.maximum_seconds = started, stall_seconds, maximum_seconds
        self.since, self.cpu, self.log_bytes = started, 0.0, 0

    def observe(self, now: float, cpu_seconds: float, log_bytes: int) -> str | None:
        if log_bytes != self.log_bytes or cpu_seconds - self.cpu >= self.stall_seconds * IDLE_SHARE:
            self.since, self.cpu, self.log_bytes = now, cpu_seconds, log_bytes
        if now - self.started >= self.maximum_seconds:
            return f"{TOO_LONG} of {self.maximum_seconds / 60:.0f} min"
        if now - self.since >= self.stall_seconds:
            return f"{STALLED}: no CPU use or new output for {self.stall_seconds / 60:.0f} min"
        return None


def cpu_seconds(text: str) -> float:
    """`ps` time: M:SS.cc on macOS, [DD-]HH:MM:SS on Linux."""
    days, _, clock = text.rpartition("-")
    total = 0.0
    for part in clock.split(":"):
        total = total * 60 + float(part)
    return total + int(days or 0) * 86400


def process_table() -> dict[int, tuple[int, int, float, str]]:
    """pid -> (parent, process group, CPU seconds, start time). The start time tells a process from a later one with the same pid."""
    out = subprocess.run(["ps", "-axo", "pid=,ppid=,pgid=,time=,lstart="], capture_output=True, text=True, timeout=30).stdout
    table = {}
    for line in out.splitlines():
        fields = line.split(None, 4)
        if len(fields) == 5:
            table[int(fields[0])] = (int(fields[1]), int(fields[2]), cpu_seconds(fields[3]), fields[4].strip())
    return table


class ProcessTree:
    """Every process a run started, also those in process groups of their own and those whose parent has gone since it was seen. Only processes seen to
    descend from the run are ever signalled, so look often: one that leaves the run's group and loses its parent between two looks is not found."""

    def __init__(self, root: int) -> None:
        if root <= 1:
            raise ValueError(f"not the process of a run: {root}")
        self.root = root
        self.root_start = ""  # so that a later process with the root's pid is not taken for it
        self.seen: dict[tuple[int, str], float] = {}  # (pid, start time) -> CPU seconds at the last look
        self.cpu_total = 0.0

    def update(self) -> float:
        """Look again; returns the CPU seconds the tree has used so far."""
        table = process_table()
        if self.root in table and not self.root_start and not self.seen:
            self.root_start = table[self.root][3]
        group_is_ours = self.root not in table or table[self.root][3] == self.root_start
        ours = {pid for pid, (_, group, _, start) in table.items() if (group == self.root and group_is_ours) or (pid, start) in self.seen}
        while True:
            more = {pid for pid, (parent, _, _, _) in table.items() if parent in ours} - ours
            if not more:
                break
            ours |= more
        for pid in ours:
            _, _, used, start = table[pid]
            self.cpu_total += max(0.0, used - self.seen.get((pid, start), 0.0))
            self.seen[(pid, start)] = used
        return self.cpu_total

    def _alive(self) -> list[int]:
        table = process_table()
        return [pid for pid, start in self.seen if pid in table and table[pid][3] == start]

    def stop(self, reap: Callable[[], object] = lambda: None, grace: float = GRACE_SECONDS) -> None:
        """End everything the run started: SIGTERM, then SIGKILL for what is left after the grace time. `reap` collects a finished child of ours."""
        self.update()
        for sent, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 5.0)):
            for pid in self._alive():
                try:
                    os.kill(pid, sent)
                except (ProcessLookupError, PermissionError):
                    pass
            deadline = time.monotonic() + wait
            while True:
                reap()
                if not self._alive():
                    return
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.2)
            self.update()  # what was started meanwhile


def log_files(scratch: Path) -> list[Path]:
    """The run's own output and the log of each group (scripts/ci-local writes them to a folder in the temp directory it is given)."""
    return [path for path in (scratch / "ci-local.log", *sorted((scratch / "t").glob("ci-local-*/*.log"))) if path.is_file()]


def log_bytes(scratch: Path) -> int:
    return sum(path.stat().st_size for path in log_files(scratch))


def unfinished_groups(scratch: Path) -> list[str]:
    """The groups whose last step has begun and not ended."""
    names = []
    for path in log_files(scratch)[1:] if (scratch / "ci-local.log").is_file() else log_files(scratch):
        last_step = re.split(r"^=== \[", path.read_text(encoding="utf-8", errors="replace"), flags=re.MULTILINE)
        if len(last_step) > 1 and not re.search(r"^--- (.*: exit -?\d+ in \d+s|shared with .*)$", last_step[-1], flags=re.MULTILINE):
            names.append(path.stem)
    return names


def keep_logs(scratch: Path, name: str, directory: Path) -> Path | None:
    """Copy the logs out of a run's folder before it is deleted, and keep those of the newest runs only."""
    files = log_files(scratch)
    if not files:
        return None
    kept = directory / f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{name}"
    kept.mkdir(parents=True, exist_ok=True)
    for path in files:
        shutil.copyfile(path, kept / path.name)
    for old in sorted(p for p in directory.iterdir() if re.match(r"\d{8}T\d{6}Z-", p.name))[:-KEPT_LOGS]:
        shutil.rmtree(old, ignore_errors=True)
    return kept


class MachineLock:
    """At most one worker, so at most one full suite, on this machine. The system frees it when the process ends, however it ends."""

    def __init__(self, path: Path = STATE_DIRECTORY / "ci-worker.lock") -> None:
        self.path = path
        self.file = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        file = open(self.path, "a+", encoding="utf-8")
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            file.close()
            return False
        file.truncate(0)
        file.write(f"{os.getpid()}\n")
        file.flush()
        self.file = file
        return True

    def holder(self) -> str:
        return self.path.read_text(encoding="utf-8").strip() if self.path.exists() else ""

    def release(self) -> None:
        if self.file:
            self.file.close()
            self.file = None


def remove_run_folder(scratch: Path, root: Path) -> None:
    subprocess.run(["git", "-C", str(root), "worktree", "remove", "--force", str(scratch / "tree")], capture_output=True)
    shutil.rmtree(scratch, ignore_errors=True)


def clear_leftovers(base: Path, root: Path) -> list[Path]:
    """End the suites and delete the folders of workers that died without cleaning up (killed, or the machine went down). Call it only while holding the
    machine lock: then every marked folder is a dead worker's. A folder without the mark is not ours to delete."""
    found = [mark.parent for mark in base.glob(f"{SCRATCH_PREFIX}*/{OWNER_MARK}")]
    if found:
        commands = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=30).stdout.splitlines()
        for scratch in found:
            for line in commands:
                pid, _, command = line.strip().partition(" ")
                if f"--report {scratch}/" in command:
                    ProcessTree(int(pid)).stop()
            remove_run_folder(scratch, root)
    return found
