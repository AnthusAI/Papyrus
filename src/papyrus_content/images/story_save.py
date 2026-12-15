"""Saving a Story's next version with the pictures its text names, brought in through upload slots: ``image_story_save`` (PPY-beea64; design: PPY-83bba1).

It is what ``papyrus stories save-revision-from-files --images`` runs once it has put each new picture to an upload slot, and it runs in the image function, beside ``image_apply``, with
the site's own rights: the person needs only their sign-in. In order:

1. The Story is read and a stale version is refused before anything else.
2. Each upload is completed and checked from the stored bytes (``PictureUploads._complete``: type, decoding, size; ``shape_problem`` for a dark twin). One failure refuses the whole
   save: what this request completed is deleted and nothing is recorded.
3. Each picture is copied to ``media/<srcPath>`` the way apply copies one (``apply.place_picture``): the server names the file from the Story's id (its folder never changes with the slug) and the file's own name, the same
   content keeps its path, other content is numbered, and nothing is overwritten.
4. Each upload id in the body and front matter becomes the stored address, and the version is saved with the new pictures' MediaAsset rows in one conditional transaction
   (``StoryVersions``), which also carries forward the rows of the stored pictures the text already names.

A picture whose content the Story already holds is named in the text by its stored address and is not uploaded at all. Nothing here publishes and nothing decides copyright: a credit
is recorded only when the picture's image line gives one.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Callable

from papyrus_content.markus_import import media_id_for
from papyrus_content.record_helpers import to_aws_json
from papyrus_content.story_provenance import AI_FIELDS, current_provenance, media_change

from papyrus_content.story_public_id import story_asset_folder
from .apply import DARK, LIGHT, MediaPlacer, StoryVersions, place_picture, save_next_version
from .handlers import Caller, Handler, ImageOperationError, Outcome
from .picture_checks import shape_problem
from .profile_handlers import _publication, _story_for

_IMAGE_LINE = re.compile(r"::image\{[^}\n]*\}")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _credits(body: str) -> dict[str, str]:
    """``srcPath -> credit`` for each image line that gives a credit."""
    from papyrus_content.story_images import _attribute_span

    found: dict[str, str] = {}
    for line in _IMAGE_LINE.findall(body):
        src, credit = _attribute_span(line, "src"), _attribute_span(line, "credit")
        if src and credit and credit[2].strip():
            found[src[2]] = credit[2].strip()
    return found


class StorySaveService:
    def __init__(self, client: Any, uploads: Any, placer: MediaPlacer, versions: StoryVersions, *, now: Callable[[], str] = _now):
        self.client, self.uploads, self.placer, self.versions, self.now = client, uploads, placer, versions, now

    def _story(self, target: dict, expected: str) -> dict:
        if target["kind"] != "story":
            raise ImageOperationError("invalid_input", "A version with pictures is saved for a Story.", details={"path": "target"})
        story = _story_for(self.client, target)
        if story["id"] != expected:
            raise ImageOperationError("stale_version", "The Story has changed since you read it. Read it again.", details={"currentVersionId": story["id"]})
        return story

    @staticmethod
    def _agent() -> dict | None:
        declared = current_provenance() or {}
        return {key: declared[key] for key in ("actorKind", *AI_FIELDS) if declared.get(key)} if declared.get("actorKind") == "agent" else None

    def _completed(self, target: dict, pictures: list[dict]) -> list[tuple[dict, tuple, tuple | None]]:
        """Each picture with its stored light file and dark file (``(Stored, bytes)``), all checked. On any failure, what this request completed is deleted and the refusal raised."""
        done: dict[str, tuple] = {}
        try:
            checked = []
            for index, picture in enumerate(pictures):
                light = done.get(picture["upload"]) or done.setdefault(picture["upload"], self.uploads._complete(target, picture["upload"], f"pictures[{index}].upload"))
                dark = None
                if picture.get("darkUpload"):
                    dark = done.get(picture["darkUpload"]) or done.setdefault(picture["darkUpload"],
                                                                               self.uploads._complete(target, picture["darkUpload"], f"pictures[{index}].darkUpload"))
                    problem = shape_problem(light[0].inspected, dark[0].inspected)
                    if problem:
                        raise ImageOperationError("invalid_input", f"pictures[{index}].darkUpload ({dark[0].slot.filename}): {problem}",
                                                  details={"path": f"pictures[{index}].darkUpload", "check": "shape"})
                checked.append((picture, light, dark))
            return checked
        except ImageOperationError:
            for stored, _ in done.values():
                self.uploads._delete(stored.path, stored.slot)
            raise

    def save(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        target, pictures = arguments["target"], arguments["pictures"]
        story = self._story(target, arguments["expectedCurrentVersionId"])
        body = arguments["body"]
        front = arguments.get("frontMatter")
        if front is None:
            front = _json(story.get("metadata")).get("frontMatterYaml") or ""
        for index, picture in enumerate(pictures):
            for field in ("upload", "darkUpload"):
                if picture.get(field) and picture[field] not in body and picture[field] not in front:
                    raise ImageOperationError("invalid_input", f"pictures[{index}].{field} is not named in the body or the front matter, so the version would not show it. "
                                                               "Name each new picture by its upload id where its address goes.", details={"path": f"pictures[{index}].{field}"})
        checked = self._completed(target, pictures)

        folder = story_asset_folder(story)
        placed: dict[str, dict] = {}   # upload id -> what was stored for it
        answer: list[dict] = []
        for picture, light, dark in checked:
            for upload, (stored, data), role in ((picture["upload"], light, LIGHT), *(((picture["darkUpload"], dark, DARK),) if dark else ())):
                if upload not in placed:
                    src, key, copied = place_picture(self.placer, folder, stored.slot.filename, data, stored.slot.media_type, stored.slot.sha256)
                    placed[upload] = {"srcPath": src, "storagePath": key, "role": role, "stored": stored, "figure": picture.get("figure") if role == LIGHT else None,
                                      "outcome": "stored" if copied else "kept"}
                entry = placed[upload]
                answer.append({"filename": stored.slot.filename, "role": role, "srcPath": entry["srcPath"], "outcome": entry["outcome"]})
        if placed:   # one pass, longest id first, so a stored path just written in is never read again as an id
            ids = re.compile("|".join(re.escape(upload) for upload in sorted(placed, key=len, reverse=True)))
            body = ids.sub(lambda found: placed[found.group(0)]["srcPath"], body)
            front = ids.sub(lambda found: placed[found.group(0)]["srcPath"], front)

        added_at = self.now()
        credits = _credits(body)
        existing = self.client.list_by_index("mediaAssetsByItemAndSortKey", story["id"])
        provenance = {"origin": "upload", "addedBy": caller.subject, "addedByKind": caller.kind, "through": caller.through, "agent": self._agent(), "addedAt": added_at}
        rows_by_item: dict[str, list[dict]] = {}

        def added_rows(item_id: str) -> list[dict]:
            built = [_media_row(item_id, entry, len(existing) + offset + 1, provenance, credits.get(entry["srcPath"])) for offset, entry in enumerate(placed.values())]
            rows_by_item[item_id] = built
            return [media_change(row) for row in built]

        from papyrus_content.item_language import ItemLanguageMissing, item_language
        from papyrus_content.story_measure import story_measurements

        try:
            language = item_language(story)
        except ItemLanguageMissing as missing:
            raise ImageOperationError("invalid_input", str(missing), details={"path": "target"}) from None
        measurements = story_measurements(body, front, language, story.get("bodyMarkus") or "", int(story.get("versionNumber") or 1))
        actor = "AI" if caller.kind == "agent" else f"{caller.subject} via {caller.through}".strip()
        saved = save_next_version(self.versions, story, front, body, actor, arguments["reason"], added_rows, stage=arguments.get("stage"), measurements=measurements,
                                  **({"rewrite": True} if arguments.get("rewrite") is True else {}))
        return Outcome({"versionId": saved["versionId"], "versionNumber": saved["versionNumber"], "stage": saved.get("stage") or story.get("stage"),
                        "measurements": measurements, "pictures": answer}, publication)


def _media_row(item_id: str, entry: dict, position: int, provenance: dict, credit: str | None) -> dict:
    """The MediaAsset row the newsroom editor's Insert image makes for a file, with where it came from."""
    stored = entry["stored"]
    metadata = {"srcPath": entry["srcPath"], "sha256": stored.slot.sha256, "bytes": stored.slot.byte_size, "contentType": stored.slot.media_type, "pictureRole": entry["role"],
                **({"figure": entry["figure"]} if entry.get("figure") else {}), **provenance, "originalFilename": stored.slot.filename, **({"credit": credit} if credit else {})}
    row = {"id": media_id_for(item_id, entry["srcPath"]), "itemId": item_id, "type": "image", "role": "body", "sortKey": f"{position:03d}#{entry['srcPath']}",
           "storagePath": entry["storagePath"], "alt": stored.slot.filename, "metadata": to_aws_json(metadata)}
    if stored.inspected.width and stored.inspected.height:
        row["width"], row["height"] = stored.inspected.width, stored.inspected.height
    return row


def story_save_handlers(client: Any, uploads: Any, placer: MediaPlacer, versions: StoryVersions, **options: Any) -> dict[str, Handler]:
    return {"image_story_save": StorySaveService(client, uploads, placer, versions, **options).save}
