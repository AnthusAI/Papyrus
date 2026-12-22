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
from .safe_fetch import FetchRefused, SafeFetcher, check_address_text
from .visual_style import type_sources, type_use

FILE_FOLDER = "newsroom/image-candidates/uploads"
SLOT_LIFETIME_SECONDS = 24 * 60 * 60
"""How long the catalog row of an unused upload slot is kept (PPY-38723e). The address itself works for ten minutes; a day leaves room for an agent that puts the bytes and adds the
candidate in separate turns. DynamoDB removes an expired row some time after this (usually within a few days), and nothing reads it as a picture before its upload completes."""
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

def address_request_problem(arguments: dict) -> tuple[str, str] | None:
    """Why a request to bring a picture in from a web address cannot be made, as (the input, plain words), judged without the network: it needs a credit, it is not ours, its address is
    its source, it is one way in, and the address is one that may be fetched at all."""
    if not (arguments.get("credit") or "").strip():
        return "credit", "A picture from the web needs a credit: say who made it with --credit, and its licence with --licence when you have it."
    for name, why in (("ours", "A picture from a web address is somebody else's until an editor brings it in as a file, so it cannot be marked ours."),
                      ("sourceUrl", "The address you fetch from is recorded as the source, so there is no separate source address."),
                      ("upload", "Give url or upload, not both."), ("darkUpload", "Give darkUrl with url, not darkUpload.")):
        if arguments.get(name):
            return name, why
    for name in ("url", "darkUrl"):
        if arguments.get(name):
            try:
                check_address_text(arguments[name])
            except FetchRefused as refusal:
                return name, f"{name}: {refusal}"
    return None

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
    """A picture that passed its checks, under the path it is or will be stored at. A fetched one is ``pending`` (its bytes are held in ``data``) until the whole request has passed its checks,
    so a request that fails stores nothing."""
    path: str
    slot: Slot
    inspected: Inspected
    data: bytes | None = None
    pending: bool = False

def address_filename(address: str, stored_name: str) -> str:
    """The picture's own name from its web address when that is a plain file name, else the name it is stored under."""
    from urllib.parse import unquote, urlsplit

    name = unquote(urlsplit(address).path.rsplit("/", 1)[-1])
    return name if _FILENAME.match(name) and name not in (".", "..") else stored_name

class PictureUploads:
    def __init__(self, client: Any, store: Any, *, guideline_files: Any = None, now: Callable[[], str] = _now, fetcher: Any = None):
        self.client, self.store, self.guideline_files, self.now, self.fetcher = client, store, guideline_files, now, fetcher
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

    def _expiry(self) -> int:
        """When an upload slot issued now expires, in epoch seconds (the Item table's time-to-live attribute)."""
        issued = datetime.strptime(self.now(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return int(issued.timestamp()) + SLOT_LIFETIME_SECONDS

    def _attachment(self, path: str, slot: Slot) -> dict:
        """The attachment a slot stores its file as. Its catalog row must exist: only ``upload_create`` makes one."""
        owner = self.store.file_owner(path)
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
        if arguments.get("imageType"):
            self._check_image_type(arguments["imageType"], figure=bool(arguments.get("forFigure")))
        elif arguments.get("forFigure"):
            raise ImageOperationError("invalid_input", "forFigure goes with imageType: the image type is what must take figures.", details={"path": "forFigure"})
        slot = Slot(arguments["sha256"].lower(), media_type, arguments["byteSize"], arguments["filename"])
        path = self._path(arguments["target"], slot)
        self.store.reserve_file(path, expires_at=self._expiry())
        started = self.client.create_model_attachment_upload(self._attachment(path, slot))
        return Outcome({"uploadId": upload_id_of(slot), "uploadUrl": started["uploadUrl"], "requiredHeaders": dict(started.get("requiredHeaders") or {}),
                        "expiresAt": started["expiresAt"]}, publication)
    def _delete(self, path: str, slot: Slot) -> None:
        """Remove a file that failed its checks. Its catalog row is left to expire at once, as an unused slot's would."""
        attachment = self._attachment(path, slot)
        self.client.abort_model_attachment_upload(self._upload_id_for(attachment), attachment)
        self.store.forget_file(path, expires_at=self._expiry() - SLOT_LIFETIME_SECONDS)

    def _upload_id_for(self, attachment: dict) -> str:
        return self.client.create_model_attachment_upload(attachment)["uploadId"]

    def _complete(self, target: dict, upload: str, field: str) -> tuple[Stored, bytes]:
        slot = read_upload_id(upload, field)
        path = self._path(target, slot)
        if not self.store.file_reserved(path):
            raise ImageOperationError("invalid_input", f"{field}: this upload slot has expired or was never issued for this Story. Ask for a new one with images uploads create "
                                                      "and put the bytes again.", details={"path": field})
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
            stored = Stored(path, slot, inspect_picture(data, slot.media_type))
        except PictureProblem as problem:
            self._delete(path, slot)
            raise ImageOperationError("invalid_input", f"{field}: {problem}", details={"path": field, "check": "picture"}) from None
        self.store.keep_file(path)
        return stored, data

    def _check_image_type(self, key: str, *, figure: bool) -> tuple[dict, str | None]:
        """The image type, refused when the profile has none by that name or, for a drawn figure, when it takes no figures. Asked before any slot is taken."""
        types, use = self._image_type(key)
        if figure and "figure-system" not in type_sources(types, key):
            raise ImageOperationError("source_not_allowed", f"The image type {key} does not take figures drawn with the figure system.",
                                      details={"allowed": type_sources(types, key)})
        return types, use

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
                **({"darkSourceUrl": arguments["darkSourceUrl"]} if arguments.get("darkSourceUrl") else {}), "originalFilename": light.slot.filename, "sha256": light.slot.sha256, **({"darkOriginalFilename": dark.slot.filename, "darkSha256": dark.slot.sha256} if dark else {})}

    def _fetched(self, target: dict, address: str, field: str) -> Stored:
        """A picture from a web address: fetched by the one safe fetch, then judged by the same checks as a stored upload. Nothing is stored here."""
        try:
            got = (self.fetcher or SafeFetcher()).fetch(address)
            inspected = inspect_picture(got.data, got.media_type)
        except FetchRefused as problem:
            raise ImageOperationError("invalid_input", f"{field}: {problem}", details={"path": field, "check": "fetch"}) from None
        except PictureProblem as problem:
            raise ImageOperationError("invalid_input", f"{field}: {problem}", details={"path": field, "check": "picture"}) from None
        sha256 = hashlib.sha256(got.data).hexdigest()
        stored_name = Slot(sha256, got.media_type, len(got.data), "").stored_name
        slot = Slot(sha256, got.media_type, len(got.data), address_filename(address, stored_name))
        return Stored(self._path({"kind": target["kind"], "lineageId": target["lineageId"]}, slot), slot, inspected, data=got.data, pending=True)

    def _commit(self, stored: Stored) -> None:
        """Store a fetched picture, once: the same bytes for the same Story are already there when it was brought in before."""
        if stored.pending and self.store.picture_attachment(stored.path) is None:
            self.store.put_file(stored.path, stored.data)

    def _discard(self, stored: Stored) -> None:
        if not stored.pending:
            self._delete(stored.path, stored.slot)

    def _bring_in(self, arguments: dict, caller: Caller, *, light_source: Callable[[], Stored], dark_source: Callable[[], Stored] | None, ours: bool, refuse: str, extra: dict,
                  kind: str = "upload") -> Outcome:
        publication = _publication(self.client)
        target = arguments["target"]
        self._target(target)
        types, use = self._check_image_type(arguments["imageType"], figure=arguments["origin"] == "figure")
        checks = [{"name": "format", "passed": True}, {"name": "decodes", "passed": True}, {"name": "size", "passed": True}]
        try:
            light = light_source()
        except ImageOperationError as problem:
            self._refuse(problem, refuse, [])
        dark = None
        if dark_source:
            try:
                dark = dark_source()
            except ImageOperationError as problem:
                self._refuse(problem, refuse, checks)
            problem = shape_problem(light.inspected, dark.inspected)
            if problem:
                if dark.path != light.path:
                    self._discard(dark)
                if self.store.get_candidate(self._candidate_id(target, light, None, kind)) is None:
                    self._discard(light)
                self._refuse(ImageOperationError("invalid_input", f"darkUpload: {problem}", details={"path": "darkUpload", "check": "shape"}), refuse, checks)
            checks.append({"name": "dark-shape", "passed": True})
        candidate_id = self._candidate_id(target, light, dark, kind)
        round_id = candidate_id.replace("candidate-", "round-", 1)
        earlier = self.store.get_candidate(candidate_id)
        if earlier is not None and earlier["status"] not in CLOSED:
            return Outcome(self._result(self._with_owner_said_now(earlier, arguments, caller, ours=ours), checks), publication)
        self._commit(light)
        if dark:
            self._commit(dark)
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

    def _with_owner_said_now(self, candidate: dict, arguments: dict, caller: Caller, *, ours: bool) -> dict:
        """The same picture brought in again is the same candidate, and what is said now about whose it is replaces what was said before (PPY-6cc171): --ours on a file brought in earlier with a
        credit is not dropped, and neither is a credit on one that was called ours. The candidate's next version keeps who added it and records who said this, and when."""
        if candidate["origin"] != "upload":
            return candidate   # a figure is ours, and a picture from an address is not: neither can be said otherwise
        before = candidate.get("provenance") or {}
        said = {"ours": ours, **{name: arguments.get(name) for name in ("credit", "licence", "sourceUrl")}}
        if all((before.get(name) or None) == (value or None) for name, value in said.items()):
            return candidate
        changed = {**candidate, "provenance": {**before, **said, "ownerSaidBy": caller.subject, "ownerSaidByKind": caller.kind, "ownerSaidThrough": caller.through, "ownerSaidAt": self.now()}}
        self.store.save_candidate(changed)
        return changed

    @staticmethod
    def _candidate_id(target: dict, light: Stored, dark: Stored | None, kind: str = "upload") -> str:
        """The same pictures for the same Story or Reference are one candidate."""
        key = hashlib.sha256(f"{target['kind']}\n{target['lineageId']}\n{light.slot.sha256}\n{dark.slot.sha256 if dark else ''}".encode()).hexdigest()[:12]
        return f"candidate-{kind}-{key}"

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
        if arguments.get("url"):
            return self._candidate_from_address(arguments, caller)
        if not arguments.get("upload") or arguments.get("darkUrl"):
            raise ImageOperationError("invalid_input", "Give upload (from images uploads create) or url, one of them; darkUrl goes with url.", details={"path": "upload"})
        ours = bool(arguments.get("ours"))
        problem = credit_problem(ours, arguments.get("credit"))
        if problem:
            raise ImageOperationError("invalid_input", problem, details={"path": "credit"})
        target, dark = arguments["target"], arguments.get("darkUpload")
        return self._bring_in({**arguments, "origin": "upload"}, caller, light_source=lambda: self._complete(target, arguments["upload"], "upload")[0],
                              dark_source=(lambda: self._complete(target, dark, "darkUpload")[0]) if dark else None, ours=ours, refuse="invalid_input", extra={})

    def _candidate_from_address(self, arguments: dict, caller: Caller) -> Outcome:
        """A picture at a web address (PPY-24a00d): fetched here, by the one safe fetch, and held in the private candidate prefix. It always needs a credit, and its address is recorded as its source."""
        problem = address_request_problem(arguments)
        if problem:
            raise ImageOperationError("invalid_input", problem[1], details={"path": problem[0]})
        target, address, dark = arguments["target"], arguments["url"], arguments.get("darkUrl")
        arguments = {**arguments, "origin": "url", "sourceUrl": address, **({"darkSourceUrl": dark} if dark else {})}
        return self._bring_in(arguments, caller, light_source=lambda: self._fetched(target, address, "url"),
                              dark_source=(lambda: self._fetched(target, dark, "darkUrl")) if dark else None, ours=False, refuse="invalid_input", extra={}, kind="url")

    def figure_add(self, arguments: dict, caller: Caller) -> Outcome:
        if arguments.get("figureId"):
            raise ImageOperationError("invalid_input", "Figures are not stored as records yet; give uploadIds with the drawn pictures.", details={"path": "figureId"})
        uploads, target = arguments["uploadIds"], arguments["target"]
        dark = uploads.get("dark")
        return self._bring_in({**arguments, "origin": "figure"}, caller, light_source=lambda: self._complete(target, uploads["light"], "uploadIds.light")[0],
                              dark_source=(lambda: self._complete(target, dark, "uploadIds.dark")[0]) if dark else None, ours=True, refuse="checks_failed",
                              extra={"figure": arguments["figure"]})

def upload_handlers(client: Any, store: Any, **options: Any) -> dict[str, Handler]:
    service = PictureUploads(client, store, **options)
    return {"image_upload_create": service.upload_create, "image_candidate_add": service.candidate_add, "image_figure_add": service.figure_add}
