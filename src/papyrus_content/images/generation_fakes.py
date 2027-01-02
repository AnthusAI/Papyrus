"""Stand-ins for what apply writes to, for the apply tests and specs: the media bucket and Story versions held in memory. No network, no AWS."""
from __future__ import annotations

from typing import Any, Callable

from .apply import AlreadyStored


class FakePlacer:
    """The media bucket: what a key holds, and the copies made into it."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str, str]] = {}
        self.put_calls: list[tuple[str, bytes, str, str]] = []

    def stored_sha256(self, key: str) -> str | None:
        return self.objects[key][2] if key in self.objects else None

    def put_new(self, key: str, data: bytes, media_type: str, sha256: str) -> None:
        if key in self.objects:
            raise AlreadyStored(key)
        self.objects[key] = (data, media_type, sha256)
        self.put_calls.append((key, data, media_type, sha256))


class FakeStoryVersions:
    """The Story's next versions kept as a list. It asks for the new rows the way the transaction does."""

    def __init__(self) -> None:
        self.saved: list[dict] = []

    def save(self, *, lineage: str, expected_current_version_id: str, front_matter_yaml: str, body_markus: str, actor: str, reason: str, added_rows: Callable[[str], list[dict]], rewrite: bool = False) -> dict:
        version_id = f"{lineage}-v{len(self.saved) + 2}"
        self.saved.append({"lineage": lineage, "expected": expected_current_version_id, "frontMatterYaml": front_matter_yaml, "body": body_markus, "actor": actor, "reason": reason,
                           "rows": added_rows(version_id)})
        return {"versionId": version_id, "versionNumber": len(self.saved) + 1}


class ClientStoryVersions:
    """The Story's next version written one row at a time through an authoring client (the specs of the stores; the site itself writes one conditional transaction)."""

    def __init__(self, client: Any) -> None:
        self.client = client

    def save(self, *, lineage: str, expected_current_version_id: str, front_matter_yaml: str, body_markus: str, actor: str, reason: str, added_rows: Callable[[str], list[dict]], rewrite: bool = False) -> dict:
        from papyrus_content.story_reporting import save_story_version

        record = save_story_version(self.client, lineage, front_matter_yaml=front_matter_yaml, body_markus=body_markus, actor=actor, change_reason=reason, media_rows=added_rows, rewrite=rewrite)
        return {"versionId": record["id"], "versionNumber": record["versionNumber"]}
