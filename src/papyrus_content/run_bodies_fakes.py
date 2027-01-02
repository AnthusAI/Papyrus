"""An in-memory place for runs' stored bodies, for the specs and tests of code that reads or writes them (run_bodies.py). No network, no S3.

A fake backend takes ``MemoryRunBodies``: its ``run_body_attachments`` and ``run_body_files`` hold what the real backend keeps as ``ModelAttachment`` rows and S3 objects, the attachment
index answers from them, and ``run_bodies`` writes and reads through it. Any other client's bodies go where they always went."""
from __future__ import annotations

import copy
from typing import Any

from . import run_bodies

_real_upload, _real_download = run_bodies.upload_attachment_body, run_bodies.download_attachment_buffer


def _upload(client, attachment, body):
    if not hasattr(client, "run_body_files"):
        return _real_upload(client, attachment, body)
    client.run_body_attachments = [row for row in client.run_body_attachments if row["id"] != attachment["id"]] + [attachment]
    client.run_body_files[attachment["id"]] = body
    return attachment


def _download(client, attachment, **_):
    return client.run_body_files[attachment["id"]] if hasattr(client, "run_body_files") else _real_download(client, attachment)


run_bodies.upload_attachment_body, run_bodies.download_attachment_buffer = _upload, _download


class MemoryRunBodies:
    """Mix in before the backend's own class, and call ``keep_run_bodies()`` once from its ``__init__``."""

    def keep_run_bodies(self) -> None:
        self.run_body_attachments: list[dict[str, Any]] = []
        self.run_body_files: dict[str, bytes] = {}

    def keep_run_body(self, run_id: str, fields: dict[str, Any], *, now: str = "2026-11-20T00:00:00Z") -> None:
        """A run's stored body as an earlier run left it: written straight into memory, not through the backend's own write path."""
        run_bodies.write_run_body(self, run_id, fields, now=now)

    def list_by_index(self, index: str, key: str, **options: Any) -> list[dict[str, Any]]:
        if index == run_bodies.ATTACHMENTS_BY_OWNER_INDEX:
            return [copy.deepcopy(row) for row in self.run_body_attachments if row["ownerId"] == key]
        return super().list_by_index(index, key, **options)
