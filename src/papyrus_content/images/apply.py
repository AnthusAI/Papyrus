"""Putting a candidate picture on a Story, and taking it off again: ``image_apply`` and ``image_unapply`` (PPY-c0f89e; design: PPY-83bba1).

Both run in the image function for every caller (the newsroom, the command line and the hosted tools), with the site's own rights, so the person needs only their sign-in. Nothing
here holds a credential: the two collaborators ``ApplyService`` is given are the only things that touch storage and the Story table.

* ``MediaPlacer`` copies a file to ``media/<srcPath>`` and says what a key already holds. The name comes from ``story_images.src_path_for`` and the key from ``renditions.media_key_for_source``;
  a name that holds other content is numbered ``-2``, ``-3`` and a file is never overwritten; the same content keeps its path, so a retry finds its file.
* ``StoryVersions`` saves the Story's next version with the new pictures' ``MediaAsset`` rows in one conditional step (``mcp_story_transaction``). The copy comes first. When the save is
  refused (the Story moved on between the read and the save) the copied file stays: it is named by its content, a retry reuses it, and no row points at it.

Nothing here publishes. The copy raises the storage event the renditions function already answers.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

import yaml

from papyrus_content.markus_import import media_id_for
from papyrus_content.picture_limits import MAX_PICTURE_BYTES
from papyrus_content.record_helpers import to_aws_json
from papyrus_content.renditions import media_key_for_source
from papyrus_content.story_illustration import alt_problem, directive_for, normalize_path
from papyrus_content.story_images import src_path_for
from papyrus_content.story_provenance import AI_FIELDS, current_provenance, media_change

from .candidates import CLOSED, CandidateStore
from .handlers import Caller, Handler, ImageOperationError, Outcome
from .picture_checks import EXTENSION_BY_TYPE, sniff_type
from .profile_handlers import _publication, _story_for
from .profile_store import read_current_profile
from .visual_style import image_review_of

USES = ("cover", "inline")
#: What a cover apply sets or clears in the front matter. Every one is put aside on the picture's row, so ``images unapply`` can put them back.
COVER_KEYS = ("image", "imageDark", "imageAlt", "coverImage", "cover", "coverDark", "thumbnail", "thumbnailDark", "seededImage", "ogImage", "ogImageDark")
_IMAGE_LINE = re.compile(r"^[ \t]*::image\{(?P<attributes>[^}]*)\}[ \t]*$", re.MULTILINE)
_SOURCE = re.compile(r"""\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)')""")
LIGHT, DARK = "light", "dark"


class MediaPlacer(Protocol):
    def stored_sha256(self, key: str) -> str | None: ...
    def put_new(self, key: str, data: bytes, media_type: str, sha256: str) -> None: ...


class StoryVersions(Protocol):
    def save(self, *, lineage: str, expected_current_version_id: str, front_matter_yaml: str, body_markus: str, actor: str, reason: str,
             added_rows: Callable[[str], list[dict]], stage: str | None = None, measurements: dict | None = None) -> dict: ...


class AlreadyStored(Exception):
    """``put_new`` found the key taken by someone else between the check and the copy."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _source_of(line: str) -> str:
    found = _SOURCE.search(line)
    return normalize_path(next((part for part in found.groups() if part is not None), "")) if found else ""


def _json(value: Any) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _front_of(story: dict) -> dict:
    loaded = yaml.safe_load(_json(story.get("metadata")).get("frontMatterYaml") or "") or {}
    return dict(loaded) if isinstance(loaded, dict) else {}


def _dump(front: dict) -> str:
    return yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=1000)


def _file_problem(data: bytes | None, media_type: str, label: str) -> dict | None:
    if not data:
        return {"name": label, "passed": False, "problem": "the stored file could not be read"}
    if sniff_type(data) != media_type:
        return {"name": label, "passed": False, "problem": f"its bytes are not {media_type}"}
    if len(data) > MAX_PICTURE_BYTES:
        return {"name": label, "passed": False, "problem": "it is over the size limit"}
    return None


class ApplyService:
    def __init__(self, client: Any, store: CandidateStore, placer: MediaPlacer, versions: StoryVersions, *, files: Any = None, now: Callable[[], str] = _now):
        self.client, self.store, self.placer, self.versions, self.files, self.now = client, store, placer, versions, files, now

    # -- apply -------------------------------------------------------------------------------------------------------------------------------

    def _candidate(self, candidate_id: str) -> dict:
        candidate = self.store.get_candidate(candidate_id)
        if candidate is None:
            raise ImageOperationError("not_found", f"No picture {candidate_id} in this publication.")
        if candidate["status"] in CLOSED:
            raise ImageOperationError("candidate_closed", f"Picture {candidate['id']} is already {candidate['status']}.")
        if candidate["status"] != "ready":
            raise ImageOperationError("candidate_not_ready", f"Picture {candidate['id']} is {candidate['status']}.")
        return candidate

    def _story(self, target: dict, expected: str) -> dict:
        if target["kind"] != "story":
            raise ImageOperationError("invalid_input", "A picture is applied to a Story.", details={"path": "target"})
        story = _story_for(self.client, target)
        if story["id"] != expected:
            raise ImageOperationError("stale_version", "The Story has changed since you read it. Read it again.", details={"currentVersionId": story["id"]})
        return story

    def _agent(self) -> dict | None:
        declared = current_provenance() or {}
        return {key: declared[key] for key in ("actorKind", *AI_FIELDS) if declared.get(key)} if declared.get("actorKind") == "agent" else None

    def _review_setting(self) -> str:
        document, _, _ = read_current_profile(self.client, self.files)
        return image_review_of(document)

    def _requires_dark(self) -> bool:
        from papyrus_content.story_illustration import read_policy

        return bool(read_policy(self.client)["requireDark"])

    def _place(self, slug: str, filename: str, data: bytes, media_type: str, sha256: str) -> tuple[str, str]:
        """The Story's ``srcPath`` for this file and its storage key, copying the file there unless that name already holds the same content."""
        src_path, key, _ = place_picture(self.placer, slug, filename, data, media_type, sha256)
        return src_path, key

    @staticmethod
    def _names(candidate: dict) -> tuple[str, str]:
        extension = EXTENSION_BY_TYPE.get(candidate["mediaType"], "png")
        light = (candidate.get("provenance") or {}).get("originalFilename") or f"{candidate['id']}.{extension}"
        dark = (candidate.get("provenance") or {}).get("darkOriginalFilename") or ""
        stem = light.rsplit(".", 1)[0]
        dark_extension = EXTENSION_BY_TYPE.get(candidate.get("darkMediaType") or candidate["mediaType"], extension)
        if not dark or dark == light:
            dark = f"{stem}.dark.{dark_extension}"
        return light, dark

    def apply(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        if arguments.get("candidateRef"):
            raise ImageOperationError("source_not_allowed", "Stock pictures are applied from the newsroom's picker for now; this applies a candidate by candidateId.",
                                      details={"allowed": ["generated", "upload", "figure"]})
        use = arguments["use"]
        if use not in USES:
            raise ImageOperationError("invalid_input", f"A picture is applied as the cover or inline, not {use}.", details={"path": "use"})
        if arguments.get("afterHeading") is not None and arguments.get("afterParagraph") is not None:
            raise ImageOperationError("invalid_input", "Say where the picture goes with --after-heading or --after-paragraph, not both.", details={"path": "afterHeading"})
        if use == "cover" and (arguments.get("afterHeading") is not None or arguments.get("afterParagraph") is not None):
            raise ImageOperationError("invalid_input", "A cover has no place in the text: it is set in the front matter. --after-heading and --after-paragraph place an inline picture.", details={"path": "use"})
        candidate = self._candidate(arguments["candidateId"])
        round_record = self.store.get_round(candidate["roundId"]) or {}
        if round_record.get("private"):
            raise ImageOperationError("invalid_input", "That picture was made without a Story or Reference, so there is nothing to apply it to.", details={"path": "candidateId"})
        if round_record.get("target") and round_record["target"] != arguments["target"]:
            raise ImageOperationError("not_found", "That picture was made for a different Story or Reference.")
        if candidate["origin"] == "generated" and round_record.get("use") != use:
            raise ImageOperationError("invalid_input", f"That picture was made for the {round_record.get('use')} use, not {use}.", details={"path": "use"})
        if arguments.get("imageType") and arguments["imageType"] != candidate["imageType"]:
            raise ImageOperationError("image_type_unknown", f"That picture is a {candidate['imageType']}, not a {arguments['imageType']}.")
        story = self._story(arguments["target"], arguments["expectedCurrentVersionId"])
        if use == "inline":   # a place the Story does not have is refused before anything is copied
            _body_with_inline(story.get("bodyMarkus") or "", "", after_heading=arguments.get("afterHeading"), after_paragraph=arguments.get("afterParagraph"))
        if arguments.get("reviewed") and caller.kind != "person":
            raise ImageOperationError("human_required", "Only a person who has looked at the picture may say it was reviewed. Leave `reviewed` out: the picture stays unreviewed and a person is asked to look.")
        data = self.store.read_file(candidate["filePath"]) if candidate.get("filePath") else None
        dark_data = self.store.read_file(candidate["darkFilePath"]) if candidate.get("darkFilePath") else None
        alt = (arguments.get("alt") or "").strip()
        brief = round_record.get("brief") or ""
        problem_text = alt_problem(alt, brief) or alt_problem(alt, candidate.get("prompt") or "")
        checks = [{"name": "alt-text", "passed": not problem_text, **({"problem": problem_text} if problem_text else {})}, _file_problem(data, candidate["mediaType"], "file") or {"name": "file", "passed": True}]
        if candidate.get("darkFilePath"):
            checks.append(_file_problem(dark_data, candidate.get("darkMediaType") or candidate["mediaType"], "dark-file") or {"name": "dark-file", "passed": True})
        if not all(check["passed"] for check in checks):
            raise ImageOperationError("checks_failed", "The picture cannot be applied until these checks pass: " + ", ".join(c["name"] + (f" ({c['problem']})" if c.get("problem") else "") for c in checks if not c["passed"]) + ".",
                                      details={"checks": checks})
        source = candidate.get("provenance") or {}
        if candidate["origin"] == "figure" and dark_data is None and self._requires_dark():
            raise ImageOperationError("invalid_input", "This site requires a dark picture for every figure, and this figure has none. Draw it again with its dark picture and bring that in.", details={"path": "candidateId"})
        if candidate["origin"] in ("upload", "url") and not source.get("ours") and not (source.get("credit") or "").strip():
            raise ImageOperationError("invalid_input", "A picture that is not ours is applied with its credit, and this candidate has none. Bring it in again with --credit, or say it is ours.", details={"path": "candidateId"})

        light_name, dark_name = self._names(candidate)
        slug = story.get("slug") or story["lineageId"]
        src, key = self._place(slug, light_name, data, candidate["mediaType"], candidate["sha256"] if candidate.get("sha256") else _digest(data))
        dark_src = dark_key = None
        if dark_data is not None:
            dark_src, dark_key = self._place(slug, dark_name, dark_data, candidate.get("darkMediaType") or candidate["mediaType"], candidate.get("darkSha256") or _digest(dark_data))

        person_reviewed = caller.kind == "person" and bool(arguments.get("reviewed"))
        applied_at = self.now()
        review_status = "human-verified" if person_reviewed else "unreviewed"
        credit = None if candidate["origin"] in ("figure", "generated") else (source.get("credit") or None)
        provenance = {"origin": candidate["origin"], "candidateId": candidate["id"], "imageType": candidate["imageType"], "reviewStatus": review_status, "imageReview": self._review_setting(),
                      "addedBy": source.get("addedBy") or round_record.get("createdBy"), "addedByKind": source.get("addedByKind") or round_record.get("createdByKind"),
                      "through": source.get("through") or caller.through, "agent": source.get("agent"), "addedAt": source.get("addedAt") or round_record.get("createdAt"),
                      "appliedBy": caller.subject, "appliedByKind": caller.kind, "appliedThrough": caller.through, "appliedAgent": self._agent(), "appliedAt": applied_at,
                      **({"reviewedBy": caller.subject, "reviewedAt": applied_at} if person_reviewed else {}),
                      **{name: source[name] for name in ("ours", "credit", "licence", "sourceUrl", "originalFilename") if source.get(name) is not None}}
        if candidate["origin"] == "generated":
            provenance.update(model=candidate.get("model"), resolutionHash=candidate.get("resolutionHash"), profile=candidate.get("profile"), generatedNote=True, brief=brief)

        front = _front_of(story)
        body = story.get("bodyMarkus") or ""
        directive = directive_for(src, alt=alt, dark=dark_src, caption=arguments.get("caption"), credit=credit)
        replaced: dict | None = None
        if use == "cover":
            replaced = {"frontMatter": {name: front.get(name) for name in COVER_KEYS}, "bodyLine": None}
            earlier = {normalize_path(front.get("image")), normalize_path((front.get("coverImage") or {}).get("srcPath") if isinstance(front.get("coverImage"), dict) else "")} - {""}
            body, replaced["bodyLine"] = _body_without_earlier_cover(body, earlier)   # the cover lives in the front matter alone; the page draws it from there
            changed = _cover_front(front, src, dark_src, alt, candidate, source, credit)
            if front.get("ogImage") and normalize_path(front["ogImage"]) in earlier:
                changed["ogImage"] = front["ogImage"] = src
        else:
            body, placement = _body_with_inline(body, directive, after_heading=arguments.get("afterHeading"), after_paragraph=arguments.get("afterParagraph"))
            changed = {}
        existing_rows = self.client.list_by_index("mediaAssetsByItemAndSortKey", story["id"])
        asset_rows = [{"srcPath": src, "storagePath": key, "role": LIGHT, "data": data, "mediaType": candidate["mediaType"], "width": candidate.get("width"), "height": candidate.get("height"),
                       "sha256": candidate.get("sha256") or _digest(data)}]
        if dark_data is not None:
            asset_rows.append({"srcPath": dark_src, "storagePath": dark_key, "role": DARK, "data": dark_data, "mediaType": candidate.get("darkMediaType") or candidate["mediaType"],
                               "width": candidate.get("darkWidth"), "height": candidate.get("darkHeight"), "sha256": candidate.get("darkSha256") or _digest(dark_data)})
        positions = {row["srcPath"]: len(existing_rows) + offset for offset, row in enumerate(asset_rows)}
        rows_by_item: dict[str, list[dict]] = {}

        def added_rows(item_id: str) -> list[dict]:
            built = [_media_row(item_id, row, positions[row["srcPath"]], alt, arguments.get("caption"), provenance, replaced if row["role"] == LIGHT else None) for row in asset_rows]
            rows_by_item[item_id] = built
            return [media_change(row) for row in built]

        actor = "AI" if caller.kind == "agent" else f"{caller.subject} via {caller.through}".strip()
        saved = self._save(story, front, body, actor, f"Applied picture {candidate['id']} as the {use}.", added_rows)
        built = rows_by_item[saved["versionId"]]
        self.store.save_candidate({**candidate, "status": "applied", "appliedBy": caller.subject, "appliedAt": applied_at, "mediaAssetId": built[0]["id"], "reviewStatus": review_status})
        result: dict = {"patch": {"bodyDirective": directive if use == "inline" else None, "frontMatter": changed, **({"placement": placement} if use == "inline" else {})}, "mediaAsset": _public(built[0]), "imageType": candidate["imageType"],
                        "reviewStatus": review_status, "savedVersion": saved}
        if len(built) > 1:
            result["darkMediaAsset"] = _public(built[1])
        if replaced is not None:
            result["replaced"] = replaced
        return Outcome(result, publication)

    def _save(self, story: dict, front: dict, body: str, actor: str, reason: str, added_rows: Callable[[str], list[dict]]) -> dict:
        return save_next_version(self.versions, story, _dump(front), body, actor, reason, added_rows)

    # -- unapply -----------------------------------------------------------------------------------------------------------------------------

    def unapply(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        story = self._story(arguments["target"], arguments["expectedCurrentVersionId"])
        row = next((item for item in self.client.list_by_index("mediaAssetsByItemAndSortKey", story["id"]) if item["id"] == arguments["mediaAssetId"]), None)
        if row is None:
            raise ImageOperationError("not_found", f"No picture {arguments['mediaAssetId']} on the current version of this Story.", details={"path": "mediaAssetId"})
        metadata = _json(row.get("metadata"))
        if metadata.get("pictureRole") == DARK:
            raise ImageOperationError("invalid_input", "That is a dark picture. Give the id of the light picture it belongs to.", details={"path": "mediaAssetId"})
        src = normalize_path(metadata.get("srcPath"))
        front, body = _front_of(story), story.get("bodyMarkus") or ""
        if normalize_path(front.get("image")) == src:
            replaced = metadata.get("replaced") or {"frontMatter": {}, "bodyLine": None}
            for name in COVER_KEYS:
                value = (replaced.get("frontMatter") or {}).get(name)
                if value is None:
                    front.pop(name, None)
                else:
                    front[name] = value
            body = _body_without_cover(body, src, replaced.get("bodyLine"))
            restored = "previous-cover" if (replaced.get("frontMatter") or {}).get("image") else "placeholder"
        else:
            lines = [line for line in _IMAGE_LINE.finditer(body) if _source_of(line.group(0)) == src]
            if not lines:
                raise ImageOperationError("not_found", f"The Story's current version does not use {src}, so there is nothing to take off.", details={"path": "mediaAssetId"})
            body = _remove_line(body, lines[0])
            restored = "inline-removed"
        saved = self._save(story, front, body, "AI" if caller.kind == "agent" else f"{caller.subject} via {caller.through}".strip(), f"Took picture {metadata.get('candidateId') or src} off: {arguments['reason']}", lambda item_id: [])
        candidate = self.store.get_candidate(metadata["candidateId"]) if metadata.get("candidateId") else None
        if candidate is not None and candidate["status"] == "applied":
            self.store.save_candidate({**candidate, "status": "unapplied", "unappliedBy": caller.subject, "unappliedAt": self.now()})
        return Outcome({"mediaAssetId": row["id"], "restored": restored, "savedVersion": saved}, publication)


def place_picture(placer: MediaPlacer, slug: str, filename: str, data: bytes, media_type: str, sha256: str) -> tuple[str, str, bool]:
    """The Story's ``srcPath`` for this file, its storage key, and whether it was copied there now (False: that name already held the same content). A name that holds other
    content is numbered ``-2``, ``-3``; a key that holds anything is never written again."""
    taken: set[str] = set()
    while True:
        src_path = src_path_for(slug, filename, taken)
        key = media_key_for_source(src_path)
        held = placer.stored_sha256(key)
        if held == sha256:
            return src_path, key, False
        if held is None:
            try:
                placer.put_new(key, data, media_type, sha256)
                return src_path, key, True
            except AlreadyStored:
                continue
        taken.add(src_path)


def save_next_version(versions: StoryVersions, story: dict, front_matter_yaml: str, body: str, actor: str, reason: str, added_rows: Callable[[str], list[dict]], **extra: Any) -> dict:
    """The Story's next version through ``versions``, with the transaction's refusals said as image operation errors."""
    try:
        return versions.save(lineage=story["lineageId"], expected_current_version_id=story["id"], front_matter_yaml=front_matter_yaml, body_markus=body, actor=actor, reason=reason,
                             added_rows=added_rows, **extra)
    except ValueError as error:
        text = str(error)
        if text.startswith(("stale_version", "stale_revision")):
            raise ImageOperationError("stale_version", "The Story has changed since you read it. Read it again.", details={"currentVersionId": story["id"]}) from error
        if ": " in text and text.split(": ", 1)[0] in ("too_many_pictures", "missing_picture"):
            raise ImageOperationError("invalid_input", text.split(": ", 1)[1]) from error
        raise


def _digest(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


def _public(row: dict) -> dict:
    return {key: value for key, value in row.items() if key not in ("metadata",)} | {"srcPath": _json(row.get("metadata")).get("srcPath")}


def _media_row(item_id: str, picture: dict, position: int, alt: str, caption: str | None, provenance: dict, replaced: dict | None) -> dict:
    metadata = {"srcPath": picture["srcPath"], "sha256": picture["sha256"], "bytes": len(picture["data"]), "contentType": picture["mediaType"], "pictureRole": picture["role"],
                **({"generated": True} if provenance.get("generatedNote") else {}), **provenance, **({"replaced": replaced} if replaced is not None else {})}
    row = {"id": media_id_for(item_id, picture["srcPath"]), "itemId": item_id, "type": "image", "role": "body", "sortKey": f"{position:03d}#{picture['srcPath']}", "storagePath": picture["storagePath"],
           "alt": alt, **({"caption": caption} if caption else {}), "metadata": to_aws_json(metadata)}
    if picture.get("width") and picture.get("height"):
        row["width"], row["height"] = picture["width"], picture["height"]
    return row


def _cover_front(front: dict, src: str, dark_src: str | None, alt: str, candidate: dict, source: dict, credit: str | None) -> dict:
    """Set the cover in ``front`` (in place) and say which keys it set. The older card pictures are cleared so nothing old shows beside the new cover."""
    changed: dict[str, Any] = {"image": src, "imageAlt": alt}
    for name in ("cover", "coverDark", "thumbnail", "thumbnailDark", "seededImage"):
        front.pop(name, None)
    if dark_src:
        changed["imageDark"] = dark_src
    else:
        front.pop("imageDark", None)
    changed["coverImage"] = {"srcPath": src, "origin": candidate["origin"], "candidateId": candidate["id"],
                             **{name: value for name, value in (("credit", credit), ("licence", source.get("licence")), ("sourceUrl", source.get("sourceUrl"))) if value}}
    front.update(changed)
    return changed


def _body_without_earlier_cover(body: str, earlier: set[str]) -> tuple[str, str | None]:
    """The body without the earlier cover's image line (the cover is drawn from the front matter now, so it is never drawn twice), and the line it took out."""
    for found in _IMAGE_LINE.finditer(body):
        if _source_of(found.group(0)) in earlier:
            return _remove_line(body, found), found.group(0).strip()
    return body, None


_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t#]*$")
_FENCE = re.compile(r"^[ \t]*(```|~~~)")


def _blocks(body: str) -> list[dict]:
    """The body's blocks, each ``{kind, text, end}`` where ``end`` is the offset just past the block: a heading is a block of its own, a block ends at a blank line
    (never inside a code fence), and ``kind`` is heading, directive, code or paragraph."""
    blocks: list[dict] = []
    current: list[tuple[str, int]] = []
    fenced = False

    def flush() -> None:
        if current:
            text = "\n".join(line for line, _ in current)
            first = current[0][0].lstrip()
            kind = "code" if _FENCE.match(current[0][0]) else "directive" if first.startswith("::") else "paragraph"
            blocks.append({"kind": kind, "text": text, "end": current[-1][1]})
            current.clear()

    offset = 0
    for line in body.split("\n"):
        end = offset + len(line)
        if fenced or _FENCE.match(line):
            if _FENCE.match(line):
                fenced = not fenced
            current.append((line, end))
            if not fenced:
                flush()
        elif _HEADING.match(line):
            flush()
            blocks.append({"kind": "heading", "text": line, "end": end, "level": len(_HEADING.match(line).group(1)), "title": _HEADING.match(line).group(2)})
        elif not line.strip():
            flush()
        else:
            current.append((line, end))
        offset = end + 1
    flush()
    return blocks


def _insert_after(body: str, end: int, directive: str) -> str:
    rest = body[end:]
    return f"{body[:end]}\n\n{directive}" + (rest if rest.strip() else "\n")


def _body_with_inline(body: str, directive: str, *, after_heading: str | None, after_paragraph: int | None) -> tuple[str, dict]:
    """The body with an inline picture's line in, and where it went. ``after_heading`` puts it right below the heading with that text, ``after_paragraph`` after that
    paragraph (counting prose paragraphs only, from 1). With neither it goes at the end of the first section: the opening text before the first heading below the
    title, or, when the text opens with a heading, that heading's section; with no later heading it goes at the end."""
    blocks = _blocks(body)
    if after_heading is not None:
        wanted = " ".join(str(after_heading).lstrip("#").split()).casefold()
        found = next((block for block in blocks if block["kind"] == "heading" and " ".join(block["title"].split()).casefold() == wanted), None)
        if found is None:
            titles = [block["title"] for block in blocks if block["kind"] == "heading"]
            raise ImageOperationError("invalid_input", f"The Story has no heading \"{after_heading}\". Its headings are: " + ("; ".join(titles) or "none") + ".",
                                      details={"path": "afterHeading", "headings": titles})
        return _insert_after(body, found["end"], directive), {"after": "heading", "heading": found["title"]}
    if after_paragraph is not None:
        paragraphs = [block for block in blocks if block["kind"] == "paragraph"]
        if not 1 <= int(after_paragraph) <= len(paragraphs):
            raise ImageOperationError("invalid_input", f"The Story has {len(paragraphs)} paragraphs; --after-paragraph takes a number from 1 to {len(paragraphs)}.",
                                      details={"path": "afterParagraph", "paragraphs": len(paragraphs)})
        return _insert_after(body, paragraphs[int(after_paragraph) - 1]["end"], directive), {"after": "paragraph", "paragraph": int(after_paragraph)}
    start = 0
    while start < len(blocks) and (blocks[start]["kind"] == "directive" or (blocks[start]["kind"] == "heading" and blocks[start]["level"] == 1 and start == 0)):
        start += 1
    rest = blocks[start:]
    if not rest:
        return f"{body.rstrip()}\n\n{directive}\n" if body.strip() else f"{directive}\n", {"after": "end"}
    first_heading = 0 if rest[0]["kind"] == "heading" else next((index for index, block in enumerate(rest) if block["kind"] == "heading"), len(rest))
    next_heading = next((index for index in range(first_heading + (1 if first_heading < len(rest) and first_heading == 0 else 0), len(rest)) if rest[index]["kind"] == "heading"), None)
    last = rest[(next_heading if next_heading is not None else len(rest)) - 1]
    where = {"after": "first-section"} | ({"before": rest[next_heading]["title"]} if next_heading is not None else {})
    return _insert_after(body, last["end"], directive), where


def _body_without_cover(body: str, src: str, earlier_line: str | None) -> str:
    for found in _IMAGE_LINE.finditer(body):
        if _source_of(found.group(0)) == src:
            return body[:found.start()] + earlier_line + body[found.end():] if earlier_line else _remove_line(body, found)
    return f"{earlier_line}\n\n{body.lstrip(chr(10))}" if earlier_line else body


def _remove_line(body: str, found: re.Match) -> str:
    start, end = found.start(), found.end()
    if body[end:end + 1] == "\n":
        end += 1
    if body[end:end + 1] == "\n" and (start == 0 or body[start - 1:start] == "\n"):
        end += 1
    return body[:start] + body[end:]


def apply_handlers(client: Any, store: CandidateStore, placer: MediaPlacer, versions: StoryVersions, **options: Any) -> dict[str, Handler]:
    service = ApplyService(client, store, placer, versions, **options)
    return {"image_apply": service.apply, "image_unapply": service.unapply}
