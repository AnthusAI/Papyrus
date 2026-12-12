"""The backend's store for rounds of generated pictures: catalog rows in DynamoDB, every record and picture in S3, every read by index.

Nothing here adds a table or an index. A round, a candidate, a repeated-request note and a spend note are each a private ``Item`` of their own type, versioned
like a guideline document (a new version for every change, the earlier one superseded, so a discarded picture's record stays). The row holds catalog fields
only; the record itself is one JSON file attached to that version as a ModelAttachment, and a picture is one more attachment (the same payload helpers the
guideline documents use). Reads:

* a round or a candidate by id: ``itemBySlug`` on ``image-round-<id>`` or ``image-candidate-<id>``, then one download;
* the candidates of a round: ``itemsByParent`` on the round's lineage (an existing index), current versions only;
* a repeated request: ``itemBySlug`` on ``image-request-<hash>``;
* the day's spend: ``itemBySlug`` on ``image-spend-<day>``, a small partition of one row per priced picture.

A picture's file lives under ``newsroom/payloads/`` (private to editors and admins), never under ``media/``, until apply copies it there.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

from papyrus_content.editorial_context import _check_tenant
from papyrus_content.guidelines.document import digest
from papyrus_content.guidelines.store import PENDING, DocumentFiles, ModelAttachmentFiles
from papyrus_content.record_helpers import to_aws_json

RECORD_ROLE = "image_record"
PICTURE_ROLE = "image_candidate_file"
ROUND_TYPE, CANDIDATE_TYPE, REQUEST_TYPE, SPEND_TYPE, FILE_TYPE = "image-round", "image-candidate", "image-request", "image-spend", "image-file"
INACTIVE = {"deleted", "aborted"}


def _media_type_of(path: str) -> str:
    return {"png": "image/png", "jpeg": "image/jpeg", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif", "avif": "image/avif"}.get(path.rsplit(".", 1)[-1].lower(), "application/octet-stream")


def _now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ItemCandidateStore:
    def __init__(self, client: Any, files: DocumentFiles | None = None, *, now: Callable[[], str] = _now, delete_object: Callable[[str], None] | None = None):
        self.client, self.files, self.now, self.delete_object = client, files or ModelAttachmentFiles(client), now, delete_object

    def _rows(self, slug: str, type_: str) -> list[dict]:
        rows = [row for row in self.client.list_by_index("itemBySlug", slug) if row.get("type") == type_ and row.get("status") == "private"]
        for row in rows:
            _check_tenant(self.client, row)
        return sorted(rows, key=lambda row: int(row.get("versionNumber") or 0), reverse=True)

    def _record_of(self, row: dict) -> dict | None:
        attachments = self.client.list_by_index("modelAttachmentsByOwnerRoleAndSortKey", row["id"], limit=100)
        wanted = [a for a in attachments if a.get("role") == RECORD_ROLE and str(a.get("status") or "active").lower() not in INACTIVE]
        body = self.files.get(wanted[0]) if wanted else None
        return json.loads(body.decode("utf-8")) if body is not None else None

    def _current(self, slug: str, type_: str) -> tuple[dict | None, dict | None]:
        current = next((row for row in self._rows(slug, type_) if row.get("versionState") == "current"), None)
        return (self._record_of(current), current) if current else (None, None)

    def _save(self, slug: str, type_: str, record: dict, catalog: dict, *, parent: str | None = None, order: str | None = None, key: str | None = None) -> dict:
        """The next version of one lineage. Rows that share a slug (the day's spend notes) are told apart by ``key`` in their lineage id."""
        from papyrus_content.model_attachments import build_json_model_payload_attachment, semantic_version_key

        lineage = f"item-{slug}" + (f"-{key}" if key else "")
        rows = [row for row in self._rows(slug, type_) if row.get("lineageId") == lineage]
        versions = [row for row in rows if row.get("versionState") != PENDING]
        pending = next((row for row in rows if row.get("versionState") == PENDING), None)
        number = int(versions[0].get("versionNumber") or 0) + 1 if versions else 1
        stamp = self.now()
        row_id = f"{lineage}-v{number}"
        row = {"id": row_id, "lineageId": lineage, "versionNumber": number, "versionState": "current", "versionCreatedAt": stamp, "versionCreatedBy": record.get("createdBy") or "image-service",
               "type": type_, "status": "private", "typeStatus": f"{type_}#private", "slug": slug, "title": f"{type_} {slug}", "headline": type_, "body": [], "bodyMarkus": "",
               "metadata": to_aws_json(catalog), "contentHash": digest(record), "updatedAt": stamp}
        tenant_slug = getattr(self.client, "tenant_slug", None)
        if tenant_slug:
            row["tenantSlug"] = tenant_slug
        if parent:
            row["parentLineageId"], row["sortTitle"] = parent, order or ""
        if versions:
            row["previousVersionId"] = versions[0]["id"]
        entry = build_json_model_payload_attachment({"ownerKind": "item", "ownerId": row_id, "ownerLineageId": row["lineageId"], "ownerVersionNumber": number,
                                                     "ownerVersionKey": semantic_version_key("item", row_id), "role": RECORD_ROLE, "sortKey": "record",
                                                     "filename": "record.json", "content": record, "now": stamp})
        # The upload function only accepts a file for an Item that exists: the row goes first, pending (no read sees it; the same save again finishes it), then the file, then the row is current.
        if pending is None:
            self.client.create_record("Item", {**row, "versionState": PENDING})
        else:
            self.client.update_record("Item", {**{key: value for key, value in row.items() if key != "id"}, "id": pending["id"], "versionState": PENDING})
        self.files.put(entry["attachment"], entry["body"])
        self.client.update_record("Item", {"id": row_id, "versionState": "current"})
        for earlier in versions:
            if earlier.get("versionState") == "current":
                self.client.update_record("Item", {"id": earlier["id"], "versionState": "superseded"})
        return row

    def save_round(self, round_record: dict) -> None:
        self._save(f"image-round-{round_record['roundId']}", ROUND_TYPE, round_record, {"roundId": round_record["roundId"], "createdAt": round_record.get("createdAt")})
        if round_record.get("requestId"):
            key = self._request_slug(round_record["requestId"], round_record.get("createdBy") or "")
            if not self._rows(key, REQUEST_TYPE):
                self._save(key, REQUEST_TYPE, {"roundId": round_record["roundId"], "createdBy": round_record.get("createdBy")}, {"roundId": round_record["roundId"]})

    def get_round(self, round_id: str) -> dict | None:
        return self._current(f"image-round-{round_id}", ROUND_TYPE)[0]

    @staticmethod
    def _request_slug(request_id: str, subject: str) -> str:
        return "image-request-" + hashlib.sha256(f"{subject}\n{request_id}".encode()).hexdigest()[:24]

    def round_for_request(self, request_id: str, subject: str) -> dict | None:
        pointer, _ = self._current(self._request_slug(request_id, subject), REQUEST_TYPE)
        return self.get_round(pointer["roundId"]) if pointer else None

    def save_candidate(self, candidate: dict) -> None:
        slug = f"image-candidate-{candidate['id']}"
        before, _ = self._current(slug, CANDIDATE_TYPE)
        catalog = {"roundId": candidate["roundId"], "position": candidate["position"], "status": candidate["status"], "costUsd": candidate.get("costUsd") or 0}
        self._save(slug, CANDIDATE_TYPE, candidate, catalog, parent=f"item-image-round-{candidate['roundId']}", order=f"{int(candidate['position']):04d}")
        if (candidate.get("costUsd") or 0) > 0 and not (before or {}).get("costUsd"):
            day = str(candidate.get("createdAt") or self.now())[:10]
            self._save(f"image-spend-{day}", SPEND_TYPE, {"candidateId": candidate["id"], "costUsd": candidate["costUsd"], "day": day},
                       {"costUsd": candidate["costUsd"], "day": day}, key=candidate["id"])

    def get_candidate(self, candidate_id: str) -> dict | None:
        return self._current(f"image-candidate-{candidate_id}", CANDIDATE_TYPE)[0]

    def candidates_of(self, round_id: str) -> list[dict]:
        rows = [row for row in self.client.list_by_index("itemsByParent", f"item-image-round-{round_id}") if row.get("type") == CANDIDATE_TYPE and row.get("versionState") == "current"]
        records = []
        for row in sorted(rows, key=lambda r: str(r.get("sortTitle") or "")):
            _check_tenant(self.client, row)
            records.append(self._record_of(row))
        return [record for record in records if record]

    def spent_on(self, day: str) -> float:
        rows = [row for row in self._rows(f"image-spend-{day}", SPEND_TYPE) if row.get("versionState") == "current"]
        return round(sum(float(json.loads(row["metadata"]).get("costUsd") or 0) if isinstance(row.get("metadata"), str) else float((row.get("metadata") or {}).get("costUsd") or 0)
                         for row in rows), 6)

    @staticmethod
    def _picture_slug(path: str) -> str:
        return "image-file-" + hashlib.sha256(path.encode()).hexdigest()[:24]

    def _picture_owner(self, path: str) -> str:
        """The id of the catalog row a picture is attached to (the first version of its lineage)."""
        return f"item-{self._picture_slug(path)}-v1"

    def file_owner(self, path: str) -> str:
        """The id of the catalog row a picture at this path is attached to. ``reserve_file`` makes the row."""
        return self._picture_owner(path)

    def _file_row(self, path: str) -> dict | None:
        slug = self._picture_slug(path)
        return next((row for row in self._rows(slug, FILE_TYPE) if row["id"] == self._picture_owner(path)), None)

    @staticmethod
    def _waiting(row: dict) -> bool:
        metadata = row.get("metadata")
        metadata = json.loads(metadata) if isinstance(metadata, str) else (metadata or {})
        return bool(metadata.get("waitingForUpload"))

    def file_reserved(self, path: str) -> bool:
        """Whether a picture at this path has its catalog row: an upload slot that has not expired, or a file that is kept."""
        return self._file_row(path) is not None

    def reserve_file(self, path: str, *, expires_at: int | None = None) -> str:
        """The catalog row a picture at this path is attached to, made when it has none: the upload function only accepts a file for an Item that exists. Returns its id.

        An upload slot passes ``expires_at`` (epoch seconds, the Item table's time-to-live attribute, PPY-38723e): a new row, or one still waiting for its upload, expires then
        unless ``keep_file`` is called when the upload completes. A row whose file is kept never gets an expiry from a later slot. Without ``expires_at`` the row is kept. The row
        is catalog only (its path in ``metadata``), with no record file, so an expired slot leaves nothing behind in the table."""
        row = self._file_row(path)
        if row is None:
            self._create_file_row(path, expires_at)
        elif expires_at is not None and self._waiting(row):
            self.client.update_record("Item", {"id": row["id"], "expiresAt": expires_at})
        elif expires_at is None:
            self.keep_file(path)
        return self._picture_owner(path)

    def _create_file_row(self, path: str, expires_at: int | None) -> None:
        slug, stamp = self._picture_slug(path), self.now()
        lineage = f"item-{slug}"
        catalog = {"path": path, **({"waitingForUpload": True} if expires_at is not None else {})}
        row = {"id": self._picture_owner(path), "lineageId": lineage, "versionNumber": 1, "versionState": "current", "versionCreatedAt": stamp, "versionCreatedBy": "image-service",
               "type": FILE_TYPE, "status": "private", "typeStatus": f"{FILE_TYPE}#private", "slug": slug, "title": f"{FILE_TYPE} {slug}", "headline": FILE_TYPE, "body": [],
               "bodyMarkus": "", "metadata": to_aws_json(catalog), "contentHash": digest({"path": path}), "updatedAt": stamp,
               **({"expiresAt": expires_at} if expires_at is not None else {})}
        tenant_slug = getattr(self.client, "tenant_slug", None)
        if tenant_slug:
            row["tenantSlug"] = tenant_slug
        self.client.create_record("Item", row)

    def keep_file(self, path: str) -> None:
        """The upload completed and passed its checks: the row no longer expires."""
        row = self._file_row(path)
        if row is not None and self._waiting(row):
            self.client.update_record("Item", {"id": row["id"], "expiresAt": None, "metadata": to_aws_json({"path": path})})

    def put_file(self, path: str, data: bytes) -> None:
        from papyrus_content.model_attachments import build_model_payload_attachment

        owner = self.reserve_file(path)
        entry = build_model_payload_attachment({"ownerKind": "item", "ownerId": owner, "role": PICTURE_ROLE, "sortKey": "file", "filename": path.rsplit("/", 1)[-1],
                                                "content": bytes(data), "mediaType": _media_type_of(path), "now": self.now()})
        self.files.put(entry["attachment"], entry["body"])

    def _picture_attachments(self, path: str) -> list[dict]:
        attachments = self.client.list_by_index("modelAttachmentsByOwnerRoleAndSortKey", self._picture_owner(path), limit=100)
        return [a for a in attachments if a.get("role") == PICTURE_ROLE and str(a.get("status") or "active").lower() not in INACTIVE]

    def picture_attachment(self, path: str) -> dict | None:
        """The attachment holding a picture's file, for a short-lived preview address; None when the file is gone."""
        found = self._picture_attachments(path)
        return found[0] if found else None

    def read_file(self, path: str) -> bytes | None:
        found = self._picture_attachments(path)
        return self.files.get(found[0]) if found else None

    def forget_file(self, path: str, *, expires_at: int | None = None) -> None:
        """Mark a picture's attachment rows deleted. The file itself was removed by the upload function (``abort_model_attachment_upload``). With ``expires_at`` its catalog
        row expires then, as an unused slot's does."""
        for attachment in self._picture_attachments(path):
            self.client.update_record("ModelAttachment", {"id": attachment["id"], "status": "deleted"})
        row = self._file_row(path) if expires_at is not None else None
        if row is not None:
            self.client.update_record("Item", {"id": row["id"], "expiresAt": expires_at, "metadata": to_aws_json({"path": path, "waitingForUpload": True})})

    def delete_file(self, path: str) -> None:
        for attachment in self._picture_attachments(path):
            if self.delete_object and attachment.get("storagePath"):
                self.delete_object(attachment["storagePath"])
            self.client.update_record("ModelAttachment", {"id": attachment["id"], "status": "deleted"})
