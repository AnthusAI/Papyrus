"""Bringing a picture in with sign-in only: ``image_upload_create``, ``image_candidate_add`` and ``image_figure_add`` (PPY-99b0d1; design: PPY-83bba1, PPY-98eaee).

A caller asks for an upload slot for one file, puts the bytes to the address it gets, and then asks for the candidate. The slot is the existing attachment upload
(``amplify/functions/model-attachment-upload``, role ``image_candidate_file``): a private key built from the file's owner and its SHA-256, signed for the media type and the
length, good for ten minutes. Nothing here holds a storage permission: the caller's own token makes every call, and the upload function, which does, checks the stored length and
SHA-256 when the upload is completed and deletes a file that fails the checks made here.

The stored bytes decide, never the caller (``picture_checks.py``): the type is read from the first bytes, the picture must decode, stay inside the pixel limits and, for a dark twin,
have the light picture's shape. A file that fails is deleted and no candidate is recorded. The same picture brought in twice is one file and one candidate.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, NoReturn

from papyrus_content.editorial_context import _check_tenant
from papyrus_content.model_attachments import model_payload_storage_path, semantic_version_key
from papyrus_content.picture_limits import MAX_PICTURE_BYTES
from papyrus_content.story_provenance import AI_FIELDS, current_provenance
from papyrus_content.story_reporting import current_reference

from .candidate_store import PICTURE_ROLE
from .candidates import CLOSED
from .handlers import Caller, Handler, ImageOperationError, Outcome
from .picture_checks import EXTENSION_BY_TYPE, TYPES_TEXT, Inspected, PictureProblem, inspect_picture, shape_problem, sniff_type
from .profile_handlers import _publication, _story_for
from .profile_store import read_current_profile
from .visual_style import type_sources, type_use

FILE_FOLDER = "newsroom/image-candidates/uploads"
_FILENAME = re.compile(r"^[A-Za-z0-9._-]{1,200}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")

def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Slot:
    """What a slot was asked for. It is everything the storage key and the checks need, and it travels inside the upload id, so completing needs no stored state."""
    sha256: str
    media_type: str
    byte_size: int
    filename: str

    @property
    def stored_name(self) -> str:
        return f"{self.sha256}.{EXTENSION_BY_TYPE[self.media_type]}"

def upload_id_of(slot: Slot) -> str:
    body = json.dumps({"sha256": slot.sha256, "mediaType": slot.media_type, "byteSize": slot.byte_size, "filename": slot.filename}, sort_keys=True, separators=(",", ":"))
    return "picture-upload-" + base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")

def read_upload_id(value: str, field: str) -> Slot:
    refusal = ImageOperationError("invalid_input", f"{field} is not an upload id from images uploads create.", details={"path": field})
    if not value.startswith("picture-upload-"):
        raise refusal
    try:
        body = json.loads(base64.urlsafe_b64decode(value[len("picture-upload-"):] + "=" * (-len(value) % 4)))
        slot = Slot(str(body["sha256"]), str(body["mediaType"]), int(body["byteSize"]), str(body["filename"]))
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise refusal from None
    if not _SHA256.match(slot.sha256) or slot.media_type not in EXTENSION_BY_TYPE:
        raise refusal
    return slot

def credit_problem(ours: bool | None, credit: str | None) -> str | None:
    """Why a picture cannot come in yet: one that is not ours says who made it. The command line asks before it uploads anything."""
    if ours or (credit or "").strip():
        return None
    return ("A picture that is not ours needs its credit: say who made it with --credit (and --licence and --source-url when you have them), "
            "or say it is ours with --ours.")

def read_picture_file(path: str) -> tuple[Slot, bytes]:
    """A picture on this machine: the slot to ask for and the bytes to put. The type comes from its first bytes, never its name. Raises PictureProblem."""
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        raise PictureProblem(f"Could not read {path}: {error.strerror or error}.") from error
    if not data or len(data) > MAX_PICTURE_BYTES:
        raise PictureProblem(f"{path} is {len(data) / (1024 * 1024):.1f} MB; the size limit is {MAX_PICTURE_BYTES // (1024 * 1024)} MB.")
    media_type = sniff_type(data)
    if media_type is None:
        raise PictureProblem(f"{path} is not a {TYPES_TEXT} picture, which are the only types a Story picture may be (its type is read from its first bytes, not its name).")
    return Slot(hashlib.sha256(data).hexdigest(), media_type, len(data), Path(path).name), data


@dataclass(frozen=True)
class Stored:
    """A picture that passed its checks and is stored under its path."""
    path: str
    slot: Slot
    inspected: Inspected

class PictureUploads:
    def __init__(self, client: Any, store: Any, *, guideline_files: Any = None, now: Callable[[], str] = _now):
        self.client, self.store, self.guideline_files, self.now = client, store, guideline_files, now
    def _target(self, target: dict) -> dict:
        """The Story's or Reference's current row, for this publication only. Another publication's, or none, is not_found, so nothing says which."""
        missing = ImageOperationError("not_found", f"No {target['kind']} {target['lineageId']} in this publication.")
        try:
            if target["kind"] == "story":
                return _story_for(self.client, target)
            row = current_reference(self.client, target["lineageId"])
            if row is None:
                raise missing
            _check_tenant(self.client, row)
            return row
        except ValueError:
            raise missing from None

    @staticmethod
    def _path(target: dict, slot: Slot) -> str:
        return f"{FILE_FOLDER}/{target['kind']}/{target['lineageId']}/{slot.stored_name}"

    def _attachment(self, path: str, slot: Slot) -> dict:
        owner = self.store.reserve_file(path)
        return {"ownerKind": "item", "ownerId": owner, "ownerLineageId": owner, "ownerVersionNumber": None, "ownerVersionKey": semantic_version_key("item", owner),
                "role": PICTURE_ROLE, "sortKey": "file", "filename": slot.stored_name, "mediaType": slot.media_type, "byteSize": slot.byte_size, "sha256": slot.sha256,
                "status": "active", "storagePath": model_payload_storage_path("item", owner, PICTURE_ROLE, slot.stored_name)}
    def upload_create(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        self._target(arguments["target"])
        if not _FILENAME.match(arguments["filename"]) or arguments["filename"] in (".", ".."):
            raise ImageOperationError("invalid_input", "filename must be a plain file name with no folder.", details={"path": "filename"})
        media_type = arguments["mediaType"].lower()
        if media_type not in EXTENSION_BY_TYPE:
            raise ImageOperationError("invalid_input", f"{arguments['mediaType']} is not a picture type: a Story picture is {TYPES_TEXT}.", details={"path": "mediaType"})
        if arguments["byteSize"] > MAX_PICTURE_BYTES:
            raise ImageOperationError("invalid_input", f"The picture is {arguments['byteSize'] / (1024 * 1024):.1f} MB; the size limit is {MAX_PICTURE_BYTES // (1024 * 1024)} MB.",
                                      details={"path": "byteSize"})
        if not _SHA256.match(arguments["sha256"].lower()):
            raise ImageOperationError("invalid_input", "sha256 must be 64 hexadecimal characters.", details={"path": "sha256"})
        slot = Slot(arguments["sha256"].lower(), media_type, arguments["byteSize"], arguments["filename"])
        started = self.client.create_model_attachment_upload(self._attachment(self._path(arguments["target"], slot), slot))
        return Outcome({"uploadId": upload_id_of(slot), "uploadUrl": started["uploadUrl"], "requiredHeaders": dict(started.get("requiredHeaders") or {}),
                        "expiresAt": started["expiresAt"]}, publication)
    def _delete(self, path: str, slot: Slot) -> None:
        attachment = self._attachment(path, slot)
        self.client.abort_model_attachment_upload(self._upload_id_for(attachment), attachment)
        self.store.forget_file(path)

    def _upload_id_for(self, attachment: dict) -> str:
        return self.client.create_model_attachment_upload(attachment)["uploadId"]

    def _complete(self, target: dict, upload: str, field: str) -> tuple[Stored, bytes]:
        slot = read_upload_id(upload, field)
        path = self._path(target, slot)
        attachment = self._attachment(path, slot)
        upload_id = self._upload_id_for(attachment)
        try:
            self.client.complete_model_attachment_upload(upload_id, attachment)
        except Exception as error:
            self.client.abort_model_attachment_upload(upload_id, attachment)
            raise ImageOperationError("invalid_input", f"{field}: the file was not stored as the upload slot said ({str(error).splitlines()[0][:200]}). Put the bytes to the "
                                                      "upload address first, exactly the length and SHA-256 you asked for.", details={"path": field}) from None
        data = self.store.read_file(path)
        try:
            if data is None:
                raise PictureProblem("The stored file could not be read back.")
            return Stored(path, slot, inspect_picture(data, slot.media_type)), data
        except PictureProblem as problem:
            self._delete(path, slot)
            raise ImageOperationError("invalid_input", f"{field}: {problem}", details={"path": field, "check": "picture"}) from None
    def _image_type(self, key: str) -> tuple[dict, str | None]:
        document, _, _ = read_current_profile(self.client, self.guideline_files)
        types = (document or {}).get("imageTypes") or {}
        if key not in types:
            raise ImageOperationError("image_type_unknown", f"There is no image type {key} in this publication's style" if document else "This publication has no visual style yet, so no image type to file a picture under.",
                                      details={"choices": sorted(types)})
        return types, type_use(types, key)

    def _agent(self) -> dict | None:
        declared = current_provenance() or {}
        return {key: declared[key] for key in ("actorKind", *AI_FIELDS) if declared.get(key)} if declared.get("actorKind") == "agent" else None

    def _provenance(self, arguments: dict, caller: Caller, light: Stored, dark: Stored | None, *, ours: bool) -> dict:
        return {"origin": arguments["origin"], "addedBy": caller.subject, "addedByKind": caller.kind, "through": caller.through, "agent": self._agent(), "addedAt": self.now(),
                "ours": ours, "credit": arguments.get("credit"), "licence": arguments.get("licence"), "sourceUrl": arguments.get("sourceUrl"),
                "originalFilename": light.slot.filename, "sha256": light.slot.sha256, **({"darkOriginalFilename": dark.slot.filename, "darkSha256": dark.slot.sha256} if dark else {})}

    def _bring_in(self, arguments: dict, caller: Caller, *, light_upload: str, dark_upload: str | None, ours: bool, refuse: str, extra: dict) -> Outcome:
        publication = _publication(self.client)
        target = arguments["target"]
        self._target(target)
        types, use = self._image_type(arguments["imageType"])
        if arguments["origin"] == "figure" and "figure-system" not in type_sources(types, arguments["imageType"]):
            raise ImageOperationError("source_not_allowed", f"The image type {arguments['imageType']} does not take figures drawn with the figure system.",
                                      details={"allowed": type_sources(types, arguments["imageType"])})
        checks = [{"name": "format", "passed": True}, {"name": "decodes", "passed": True}, {"name": "size", "passed": True}]
        try:
            light, _ = self._complete(target, light_upload, "upload" if arguments["origin"] == "upload" else "uploadIds.light")
        except ImageOperationError as problem:
            self._refuse(problem, refuse, [])
        dark = None
        if dark_upload:
            try:
                dark, _ = self._complete(target, dark_upload, "darkUpload" if arguments["origin"] == "upload" else "uploadIds.dark")
            except ImageOperationError as problem:
                self._refuse(problem, refuse, checks)
            problem = shape_problem(light.inspected, dark.inspected)
            if problem:
                if dark.path != light.path:
                    self._delete(dark.path, dark.slot)
                if self.store.get_candidate(self._candidate_id(target, light, None)) is None:
                    self._delete(light.path, light.slot)
                self._refuse(ImageOperationError("invalid_input", f"darkUpload: {problem}", details={"path": "darkUpload", "check": "shape"}), refuse, checks)
            checks.append({"name": "dark-shape", "passed": True})
        candidate_id = self._candidate_id(target, light, dark)
        round_id = candidate_id.replace("candidate-", "round-", 1)
        earlier = self.store.get_candidate(candidate_id)
        if earlier is not None and earlier["status"] not in CLOSED:
            return Outcome(self._result(earlier, checks), publication)
        stamp = self.now()
        self.store.save_round({"roundId": round_id, "target": target, "use": use, "imageType": arguments["imageType"], "imageTypeChosenBy": "request", "brief": "",
                               "createdBy": caller.subject, "createdByKind": caller.kind, "createdAt": stamp, "lane": "upload", "private": False})
        candidate = {"id": candidate_id, "roundId": round_id, "position": 0, "status": "ready", "imageType": arguments["imageType"], "origin": arguments["origin"],
                     "reviewStatus": "unreviewed", "createdAt": stamp, "costUsd": 0.0, "filePath": light.path, "mediaType": light.slot.media_type, "width": light.inspected.width,
                     "height": light.inspected.height, "byteSize": light.slot.byte_size, "sha256": light.slot.sha256, "checks": checks,
                     "provenance": self._provenance(arguments, caller, light, dark, ours=ours), **extra,
                     **({"darkFilePath": dark.path, "darkMediaType": dark.slot.media_type, "darkWidth": dark.inspected.width, "darkHeight": dark.inspected.height,
                         "darkByteSize": dark.slot.byte_size, "darkSha256": dark.slot.sha256} if dark else {})}
        self.store.save_candidate(candidate)
        return Outcome(self._result(candidate, checks), publication)

    @staticmethod
    def _candidate_id(target: dict, light: Stored, dark: Stored | None) -> str:
        """The same pictures for the same Story or Reference are one candidate."""
        key = hashlib.sha256(f"{target['kind']}\n{target['lineageId']}\n{light.slot.sha256}\n{dark.slot.sha256 if dark else ''}".encode()).hexdigest()[:12]
        return f"candidate-upload-{key}"

    @staticmethod
    def _refuse(problem: ImageOperationError, refuse: str, checks: list[dict]) -> NoReturn:
        if refuse == "checks_failed":
            raise ImageOperationError("checks_failed", problem.message, details={**problem.details, "checks": [*checks, {"name": problem.details.get("check", "upload"), "passed": False}]})
        raise problem

    @staticmethod
    def _result(candidate: dict, checks: list[dict]) -> dict:
        return {"candidateId": candidate["id"], "roundId": candidate["roundId"], "origin": candidate["origin"], "imageType": candidate["imageType"], "width": candidate["width"],
                "height": candidate["height"], "darkTwin": bool(candidate.get("darkFilePath")), "checks": checks}

    def candidate_add(self, arguments: dict, caller: Caller) -> Outcome:
        ours = bool(arguments.get("ours"))
        problem = credit_problem(ours, arguments.get("credit"))
        if problem:
            raise ImageOperationError("invalid_input", problem, details={"path": "credit"})
        return self._bring_in({**arguments, "origin": "upload"}, caller, light_upload=arguments["upload"], dark_upload=arguments.get("darkUpload"), ours=ours, refuse="invalid_input", extra={})

    def figure_add(self, arguments: dict, caller: Caller) -> Outcome:
        if arguments.get("figureId"):
            raise ImageOperationError("invalid_input", "Figures are not stored as records yet; give uploadIds with the drawn pictures.", details={"path": "figureId"})
        uploads = arguments["uploadIds"]
        return self._bring_in({**arguments, "origin": "figure"}, caller, light_upload=uploads["light"], dark_upload=uploads.get("dark"), ours=True, refuse="checks_failed",
                              extra={"figure": arguments["figure"]})

def upload_handlers(client: Any, store: Any, **options: Any) -> dict[str, Handler]:
    service = PictureUploads(client, store, **options)
    return {"image_upload_create": service.upload_create, "image_candidate_add": service.candidate_add, "image_figure_add": service.figure_add}
