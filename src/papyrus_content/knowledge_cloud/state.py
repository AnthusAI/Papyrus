"""Run state in S3, per publication: ``publications/<publication>/{corpus,runs/<week>}/``.

``corpus/`` is the long-lived Biblicus corpus with the previous run's identity state (``knowledge-run.json``); ``runs/<week>/`` is the
scratch folder of a run. What an operator maintains (vocabulary, stop words, review guidance) is not state: it is committed settings
(``settings.py``). A stage downloads what it needs into the work directory and uploads what it changed, so a
container keeps nothing between stages.
"""

from __future__ import annotations

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable

TRANSFER_WORKER_COUNT = 32
TRANSFER_ATTEMPTS_PER_FILE = 3
TRANSFER_RETRY_BACKOFF_SECONDS = 1.0
FAILURE_NAMES_SHOWN = 10


class StateTransferError(RuntimeError):
    """Some files of a state download or upload did not transfer; no stage may go on as if they had."""


def _md5(path: Path) -> str:
    digest = hashlib.md5()  # noqa: S324 - compared with the S3 ETag of a single-part upload, not a security check
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class StateStore:
    def __init__(
        self,
        client: Any,
        bucket: str,
        prefix: str,
        *,
        worker_count: int = TRANSFER_WORKER_COUNT,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client = client
        self.bucket = bucket
        self.prefix = prefix
        self.worker_count = worker_count
        self.sleep = sleep

    def _transfer_with_retries(self, transfer: Callable[[], bool]) -> bool:
        for attempt in range(1, TRANSFER_ATTEMPTS_PER_FILE + 1):
            try:
                return transfer()
            except Exception:
                if attempt == TRANSFER_ATTEMPTS_PER_FILE:
                    raise
                self.sleep(TRANSFER_RETRY_BACKOFF_SECONDS * attempt)
        raise AssertionError("unreachable")

    def _transfer_all(self, verb: str, names: Iterable[str], transfer_one: Callable[[str], bool]) -> int:
        names = list(names)
        failures: dict[str, Exception] = {}

        def guarded(name: str) -> bool:
            try:
                return self._transfer_with_retries(lambda: transfer_one(name))
            except Exception as error:
                failures[name] = error
                return False

        with ThreadPoolExecutor(max_workers=max(1, self.worker_count)) as pool:
            moved = sum(1 for did_move in pool.map(guarded, names) if did_move)
        if failures:
            shown = sorted(failures)[:FAILURE_NAMES_SHOWN]
            detail = "; ".join(f"{name}: {failures[name]!r}" for name in shown)
            raise StateTransferError(
                f"{len(failures)} of {len(names)} files failed to {verb} under s3://{self.bucket}/{self.prefix} "
                f"(first {len(shown)}: {detail})"
            )
        return moved

    def _objects(self, relative: str) -> dict[str, dict]:
        found: dict[str, dict] = {}
        paginator = self.client.get_paginator("list_objects_v2")
        root = self.prefix + relative
        for page in paginator.paginate(Bucket=self.bucket, Prefix=root):
            for entry in page.get("Contents", []):
                found[entry["Key"][len(root):]] = entry
        return found

    def names(self, relative: str) -> list[str]:
        """The names (relative to ``relative``) of the files under it."""
        return sorted(name for name in self._objects(relative) if name and not name.endswith("/"))

    def download(self, relative: str, directory: Path) -> int:
        """Copy every object under ``relative`` into ``directory``; returns how many files were fetched. Files transfer in
        parallel; any file that cannot be fetched after its retries makes the whole call fail."""
        directory.mkdir(parents=True, exist_ok=True)
        entries = {
            name: entry for name, entry in self._objects(relative).items() if name and not name.endswith("/")
        }

        def fetch_one(name: str) -> bool:
            entry = entries[name]
            target = directory / name
            if target.exists() and target.stat().st_size == entry["Size"] and entry["ETag"].strip('"') == _md5(target):
                return False
            target.parent.mkdir(parents=True, exist_ok=True)
            self.client.download_file(self.bucket, self.prefix + relative + name, str(target))
            if target.stat().st_size != entry["Size"]:
                raise StateTransferError(f"{name} arrived with {target.stat().st_size} bytes, expected {entry['Size']}")
            return True

        return self._transfer_all("download", entries, fetch_one)

    def upload(self, relative: str, directory: Path, *, prune: bool = False) -> int:
        """Copy every changed file of ``directory`` up, in parallel; any file that cannot be sent after its retries makes
        the call fail. With ``prune`` the prefix mirrors the directory: objects whose file is gone get a delete marker
        (bucket versioning keeps the old version)."""
        if not directory.is_dir():
            return 0
        existing = self._objects(relative)
        paths = {
            path.relative_to(directory).as_posix(): path for path in sorted(directory.rglob("*")) if path.is_file()
        }

        def send_one(name: str) -> bool:
            path = paths[name]
            entry = existing.get(name)
            if entry and entry["Size"] == path.stat().st_size and entry["ETag"].strip('"') == _md5(path):
                return False
            self.client.upload_file(str(path), self.bucket, self.prefix + relative + name)
            return True

        sent = self._transfer_all("upload", paths, send_one)
        if prune:
            stale = [name for name in set(existing) - set(paths) if name and not name.endswith("/")]
            self._transfer_all(
                "delete",
                stale,
                lambda name: self.client.delete_object(Bucket=self.bucket, Key=self.prefix + relative + name) is not None,
            )
        return sent

    def read_text(self, relative: str) -> str | None:
        try:
            body = self.client.get_object(Bucket=self.bucket, Key=self.prefix + relative)["Body"].read()
        except self.client.exceptions.NoSuchKey:
            return None
        return body.decode("utf-8")

    def write_text(self, relative: str, text: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=self.prefix + relative, Body=text.encode("utf-8"))
