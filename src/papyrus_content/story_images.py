"""Planning the local pictures a story body uses: what ``papyrus stories save-revision-from-files --images`` checks and sends.

Plans exactly what the newsroom editor's "Insert image" stores (``lib/newsroom-media.ts``: ``srcPathFor``,
``mediaIdFor``, the ``MediaAsset`` fields and the ``media/<srcPath>`` S3 key) and what the Markus import stores,
then rewrites the body's ``src`` (and ``srcDark``) to the planned paths. Planning is pure: it reads local files,
validates every one of them, and touches neither S3 nor the backend, so ``--dry-run`` and every rejection happen
before any write.

``save-revision-from-files`` sends each new picture through an upload slot and the site's image function stores it
(``story_folder_save.py``, ``images/story_save.py``); it never writes the bucket from this machine. The upload helpers
below (``open_media_store``, ``user_lane_s3_client``, ``upload_planned_images``) remain for the commands that still do:
figure variants of a translation, Reference thumbnails, renditions and the image-path repair. On the signed-in lane they
trade the Cognito ID token for temporary credentials from the site's identity pool, as the browser editor's storage
client does; on the IAM lane they use the caller's AWS credentials.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from .markus_import import IMAGE_CONTENT_TYPES, media_id_for
from .picture_limits import MAX_PICTURE_BYTES
from .markus_renderer.content_markup import _ATTR_RE, _IMAGE_DIRECTIVE_RE
from .record_helpers import to_aws_json
from .projection.stored import FRONT_MATTER_IMAGE_KEYS
from .renditions import media_key_for_source

#: The editor's limit: the one picture limit (``picture_limits.py``).
MAX_IMAGE_BYTES = MAX_PICTURE_BYTES
#: Light and dark files may differ in aspect ratio by at most this fraction (the renderer's own tolerance).
DARK_ASPECT_TOLERANCE = 0.005
ALLOWED_TYPES_TEXT = "PNG, JPEG, GIF, WebP, AVIF or SVG"

_MARKDOWN_IMAGE_RE = re.compile(r"!\[(?P<alt>[^\]\n]*)\]\((?P<src>[^)\s]+)(?P<title>\s+\"[^\"]*\")?\)")
_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})", re.M)
_SVG_SIZE_RE = re.compile(r"<svg\b[^>]*>", re.I | re.S)


def sanitize_segment(value: str) -> str:
    value = re.sub(r"[^a-z0-9._-]+", "-", value.lower())
    value = re.sub(r"-{2,}", "-", value)
    return re.sub(r"^[-.]+|-+$", "", value)


def src_path_for(folder: str, filename: str, taken: set[str] | None = None) -> str:
    """Port of ``srcPathFor``: ``assets/<folder>/<stem>.<ext>`` (the folder is the Story's id, ``story_public_id.story_asset_folder``, never its slug), numbered ``-2``, ``-3`` when taken."""
    taken = taken if taken is not None else set()
    dot = filename.rfind(".")
    extension = sanitize_segment(filename[dot + 1:].lower()) if dot != -1 else ""
    raw_stem = filename[:dot] if dot != -1 else filename
    stem = sanitize_segment(raw_stem) or "image"
    directory = sanitize_segment(folder) or "article"
    suffix = f".{extension}" if extension else ""
    candidate = f"assets/{directory}/{stem}{suffix}"
    counter = 2
    while candidate in taken:
        candidate = f"assets/{directory}/{stem}-{counter}{suffix}"
        counter += 1
    return candidate


FIGURE_SIDECAR_SUFFIX = ".figure.json"  # written next to a figure's pictures by `papyrus figures render`
REQUIRE_DARK_FIGURES_VARIABLE = "PAPYRUS_REQUIRE_DARK_FIGURES"


def is_figure_picture(path: Path) -> bool:
    """True for a picture `papyrus figures render` made: it wrote ``<slug>.figure.json`` beside ``<slug>.png``."""
    return path.with_name(path.stem + FIGURE_SIDECAR_SUFFIX).is_file()


def figure_facts(path: Path) -> dict[str, Any] | None:
    """What the figure sidecar (``<slug>.figure.json``) records about its picture that is worth keeping with the stored picture: whether the picture holds
    words (``embeddedText``) and how many pieces of text (``textLabels``), which the localize procedure reads to say a figure could be localized.
    None for a picture with no sidecar, or one rendered before the sidecar recorded this."""
    sidecar = path.with_name(path.stem.removesuffix(".dark") + FIGURE_SIDECAR_SUFFIX)
    try:
        recorded = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(recorded, dict) or "embeddedText" not in recorded:
        return None
    return {"embeddedText": bool(recorded["embeddedText"]), "textLabels": int(recorded.get("textLabels") or 0)}


def light_only_figure_lines(plan: "StoryImagePlan") -> list[str]:
    return [
        f"stories\tsave-version\tfigure-light-only\t{reference}\t"
        "WARNING: this figure has no dark picture, so a reader in dark mode gets the light one. Run `papyrus figures render` (it always writes both) "
        "and keep SLUG.dark.png next to SLUG.png, or pass srcDark."
        for reference in plan.light_only_figures
    ]


_TRUE, _FALSE = {"1", "true", "yes", "on"}, {"0", "false", "no", "off"}


def dark_figures_required(flag: bool, environment: str | None, site_setting: Callable[[], bool]) -> tuple[bool, str]:
    """Whether a figure with no dark picture is refused, and why. The flag and the environment variable are overrides: the flag refuses, the variable refuses
    (``1``) or allows (``0``), and only when neither says anything is the site's ``requireDarkFigures`` setting read (``site_setting`` is called then, once)."""
    value = (environment or "").strip().lower()
    if flag:
        return True, "--require-dark-figures"
    if value in _TRUE:
        return True, REQUIRE_DARK_FIGURES_VARIABLE
    if value in _FALSE:
        return False, REQUIRE_DARK_FIGURES_VARIABLE
    return (True, "this site's requireDarkFigures setting") if site_setting() else (False, "")


def light_only_figure_error(plan: "StoryImagePlan", why: str = "--require-dark-figures or PAPYRUS_REQUIRE_DARK_FIGURES") -> str:
    names = ", ".join(plan.light_only_figures)
    return (
        f"Refusing to save: {names} {'is a figure' if len(plan.light_only_figures) == 1 else 'are figures'} with no dark picture, and dark pictures are required "
        f"({why}). Run `papyrus figures render` and put SLUG.dark.png next to SLUG.png in the --images folder."
    )


def existing_assets(rows: Iterable[dict[str, Any]]) -> dict[str, str]:
    """``srcPath -> sha256`` of the ``MediaAsset`` rows a story's versions already hold (rows without both are ignored)."""
    found: dict[str, str] = {}
    for row in rows:
        metadata = row.get("metadata")
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except ValueError:
                continue
        if isinstance(metadata, dict) and isinstance(metadata.get("srcPath"), str) and isinstance(metadata.get("sha256"), str):
            found[metadata["srcPath"]] = metadata["sha256"]
    return found


def _stem_key(src_path: str) -> str:
    """``assets/<dir>/<stem>[-N].<ext>`` -> ``<stem>.<ext>`` with any ``-N`` numbering removed, to match a file by name."""
    name = src_path.rsplit("/", 1)[-1]
    return re.sub(r"-\d+(\.[^.]*)?$", r"\1", name)


@dataclass
class PlannedStoryImage:
    ref: str  # the reference as written in the body
    local_path: Path
    role: str  # "light" or "dark"
    src_path: str  # what the body points at afterwards (``assets/<slug>/<file>``)
    storage_path: str  # the S3 key
    content_type: str
    size: int
    sha256: str
    width: int | None
    height: int | None
    paired_with: str | None = None  # for a dark file: the light file's ref
    position: int = 0
    ratio: float | None = None  # width / height, for the light/dark check (also known for SVG)
    figure: dict[str, Any] | None = None  # what `papyrus figures render` recorded about the picture: {"embeddedText": bool, "textLabels": int}

    @property
    def filename(self) -> str:
        return self.local_path.name

    def media_row(self, item_id: str, uploader: dict | None = None) -> dict[str, Any]:
        """The ``MediaAsset`` the editor's ``uploadArticleImage`` creates for this file."""
        row: dict[str, Any] = {
            "id": media_id_for(item_id, self.src_path),
            "itemId": item_id,
            "type": "image",
            "role": "body",
            "sortKey": f"{self.position:03d}#{self.src_path}",
            "storagePath": self.storage_path,
            "alt": self.filename,
            "metadata": to_aws_json(
                {"srcPath": self.src_path, "sha256": self.sha256, "bytes": self.size, "contentType": self.content_type,
                 **({"figure": self.figure} if self.figure else {}), **({"uploadProvenance": uploader} if uploader else {})}
            ),
        }
        if self.width is not None and self.height is not None:
            row["width"], row["height"] = self.width, self.height
        return row


@dataclass
class StoryImagePlan:
    body: str  # the body with src/srcDark rewritten
    images: list[PlannedStoryImage] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)  # local-looking references not found under the directory
    notes: list[str] = field(default_factory=list)
    light_only_figures: list[str] = field(default_factory=list)  # references to figures (rendered by `papyrus figures render`) that have no dark picture
    front_matter: str | None = None  # the front matter with its card pictures moved to the stored paths (None: not given or nothing to move)
    front_matter_edits: list[tuple[str, str, str]] = field(default_factory=list)  # (key, was, now) of each card picture moved

    uploaders: dict[str, dict] = field(default_factory=dict)

    def retain_uploaders(self, rows: Iterable[dict[str, Any]]) -> None:
        wanted = {image.src_path: image.sha256 for image in self.images}
        for row in rows:
            metadata = row.get("metadata")
            if isinstance(metadata, str):
                try:
                    metadata = json.loads(metadata)
                except ValueError:
                    continue
            if not isinstance(metadata, dict):
                continue
            source = metadata.get("srcPath")
            if source in wanted and wanted[source] == metadata.get("sha256") and isinstance(metadata.get("uploadProvenance"), dict):
                self.uploaders.setdefault(source, metadata["uploadProvenance"])

    def media_rows(self, item_id: str) -> list[dict[str, Any]]:
        return [image.media_row(item_id, self.uploaders.get(image.src_path)) for image in self.images]


def _is_local_reference(reference: str) -> bool:
    lowered = reference.strip().lower()
    if not lowered or lowered.startswith(("http://", "https://", "data:", "//", "/", "#", "mailto:")):
        return False
    return ":" not in lowered.split("/", 1)[0]


def _resolve_under(root: Path, reference: str) -> Path | None:
    resolved_root = root.resolve()
    candidate = (resolved_root / reference).resolve()
    if resolved_root not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def _svg_dimensions(data: bytes) -> tuple[float, float] | None:
    tag = _SVG_SIZE_RE.search(data[:4096].decode("utf-8", errors="ignore"))
    if not tag:
        return None
    text = tag.group(0)

    def number(name: str) -> float | None:
        found = re.search(r"\b%s\s*=\s*[\"']\s*([0-9.]+)\s*(?:px)?\s*[\"']" % name, text)
        return float(found.group(1)) if found else None

    width, height = number("width"), number("height")
    if width and height:
        return width, height
    box = re.search(r"viewBox\s*=\s*[\"']\s*[-0-9.]+[\s,]+[-0-9.]+[\s,]+([0-9.]+)[\s,]+([0-9.]+)\s*[\"']", text)
    return (float(box.group(1)), float(box.group(2))) if box else None


def read_dimensions(path: Path, data: bytes) -> tuple[int, int] | tuple[float, float] | None:
    if path.suffix.lower() == ".svg":
        return _svg_dimensions(data)
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(path) as image:
            return image.width, image.height
    except Exception:
        return None


def _scan_references(body: str) -> list[tuple[int, int, str, str]]:
    """``(start, end, kind, text)`` of every ``::image{}`` line and ``![](...)`` outside fenced code, in order."""
    fenced: list[tuple[int, int]] = []
    open_at: int | None = None
    open_marker = ""
    for match in _FENCE_RE.finditer(body):
        marker = match.group(1)
        if open_at is None:
            open_at, open_marker = match.start(), marker[0]
        elif marker[0] == open_marker:
            fenced.append((open_at, match.end()))
            open_at = None
    if open_at is not None:
        fenced.append((open_at, len(body)))

    def in_code(position: int) -> bool:
        return any(start <= position < end for start, end in fenced)

    found: list[tuple[int, int, str, str]] = []
    for match in _IMAGE_DIRECTIVE_RE.finditer(body):
        if not in_code(match.start()):
            found.append((match.start(), match.end(), "directive", match.group(0)))
    for match in _MARKDOWN_IMAGE_RE.finditer(body):
        if not in_code(match.start()):
            found.append((match.start(), match.end(), "markdown", match.group(0)))
    return sorted(found)


def _attribute_span(directive: str, key: str) -> tuple[int, int, str] | None:
    """``(start, end, value)`` of the whole ``key="value"`` text inside a directive line."""
    for match in _ATTR_RE.finditer(directive):
        if match.group("key") == key:
            value = match.group("dq")
            if value is None:
                value = match.group("sq")
            if value is None:
                value = match.group("bare") or ""
            return match.start(), match.end(), value
    return None


def body_image_sources(body: str) -> tuple[str, ...]:
    """Return light and dark references in body image directives and Markdown images."""
    sources = []
    for _, _, kind, text in _scan_references(body):
        if kind == "markdown":
            sources.append(_MARKDOWN_IMAGE_RE.fullmatch(text)["src"])
        else:
            for attr in ("src", "srcDark"):
                reference = _attribute_span(text, attr)
                if reference and reference[2]:
                    sources.append(reference[2])
    return tuple(sources)


def _dark_sibling(root: Path, reference: str) -> str | None:
    """``figure.png`` -> ``figure.dark.png`` first, then ``figure.dark.<other known extension>``."""
    path = Path(reference)
    suffixes = [path.suffix.lower()] + [ext for ext in sorted(IMAGE_CONTENT_TYPES) if ext != path.suffix.lower()]
    for suffix in suffixes:
        candidate = path.with_name(f"{path.stem}.dark{suffix}").as_posix()
        if _resolve_under(root, candidate) is not None:
            return candidate
    return None


def _megabytes(size: int) -> str:
    return f"{size / (1024 * 1024):.1f} MB"


def plan_story_images(
    body: str,
    images_dir: Path,
    *,
    asset_folder: str,
    existing: dict[str, str] | None = None,
    front_matter: str | None = None,
) -> StoryImagePlan:
    """Plan the uploads for ``body`` and rewrite its image references. Raises ValueError naming every bad file.

    ``existing`` is ``srcPath -> sha256`` of the story's current ``MediaAsset`` rows (``existing_assets``). Like the editor
    (which numbers a name against the item's existing ``srcPath``s) a file never takes a path that holds different content:
    it gets ``-2``, ``-3``. Unlike the editor a re-run is idempotent: a file whose content is already stored under its name
    keeps that exact ``srcPath`` (even if the Story's folder naming has since changed), so the S3 key and the stored body reference stay put.

    ``front_matter`` is the YAML the version will carry. Its card pictures (``image``, ``cover``, ``ogImage``, ``thumbnail`` and their
    Night counterparts) follow the body: a file name found under ``images_dir`` is uploaded and becomes its stored path, and a stored
    path whose picture was numbered away (``chart.png`` -> ``chart-2.png``) becomes the new path. Without that the card and the social
    image keep naming an older file, which the site may not hold at all. Web addresses and renditions are left alone.
    """
    existing = existing or {}
    root = Path(images_dir)
    if not root.is_dir():
        raise ValueError(f"--images {root}: not a directory.")
    problems: list[str] = []
    plan = StoryImagePlan(body=body)
    taken: set[str] = set()
    by_path: dict[Path, PlannedStoryImage] = {}

    def add(reference: str, local: Path, role: str, paired_with: str | None = None) -> PlannedStoryImage | None:
        planned = by_path.get(local)
        if planned is not None:
            return planned
        label = f"{reference} ({local.name})" if reference != local.name else reference
        content_type = IMAGE_CONTENT_TYPES.get(local.suffix.lower())
        if content_type is None:
            problems.append(f"{label}: unsupported file type; choose a {ALLOWED_TYPES_TEXT} image.")
            return None
        data = local.read_bytes()
        if not data:
            problems.append(f"{label}: that file is empty.")
            return None
        if len(data) > MAX_IMAGE_BYTES:
            problems.append(f"{label}: images can be at most 10 MB (this one is {_megabytes(len(data))}).")
            return None
        dimensions = read_dimensions(local, data)
        digest = hashlib.sha256(data).hexdigest()
        wanted_key = _stem_key(src_path_for("x", local.name))
        reusable = sorted(
            path for path, stored in existing.items()
            if stored == digest and _stem_key(path) == wanted_key and path not in taken
        )
        if reusable:
            src_path = reusable[0]
        else:
            src_path = src_path_for(asset_folder, local.name, taken | set(existing))
        taken.add(src_path)
        width, height = (None, None)
        if dimensions is not None and local.suffix.lower() != ".svg":
            width, height = int(dimensions[0]), int(dimensions[1])
        image = PlannedStoryImage(
            ref=reference,
            local_path=local,
            role=role,
            src_path=src_path,
            storage_path=media_key_for_source(src_path),
            content_type=content_type,
            size=len(data),
            sha256=digest,
            width=width,
            height=height,
            paired_with=paired_with,
            position=len(plan.images) + 1,
            ratio=None if not dimensions or not dimensions[1] else dimensions[0] / dimensions[1],
            figure=figure_facts(local),
        )
        plan.images.append(image)
        by_path[local] = image
        return image

    def add_pair(reference: str, explicit_dark: str | None, allow_pairing: bool) -> tuple[PlannedStoryImage | None, PlannedStoryImage | None]:
        local = _resolve_under(root, reference)
        if local is None:
            return None, None
        light = add(reference, local, "light")
        dark_reference = explicit_dark
        if dark_reference is None and allow_pairing:
            dark_reference = _dark_sibling(root, reference)
        dark = None
        if dark_reference is not None and dark_reference.lower() != "none":
            dark_local = _resolve_under(root, dark_reference)
            if dark_local is None:
                problems.append(f"{dark_reference}: the dark version of {reference} was not found under {root}.")
            else:
                dark = add(dark_reference, dark_local, "dark", paired_with=reference)
        if light is not None and dark is not None:
            _check_aspect(light, dark, problems)
        if light is not None and dark is None and is_figure_picture(light.local_path) and reference not in plan.light_only_figures:
            plan.light_only_figures.append(reference)
        return light, dark

    pieces: list[str] = []
    cursor = 0
    for start, end, kind, text in _scan_references(body):
        pieces.append(body[cursor:start])
        cursor = end
        if kind == "directive":
            rewritten = _rewrite_directive(text, root, add_pair, plan)
        else:
            rewritten = _rewrite_markdown(text, root, add_pair, plan)
        pieces.append(rewritten)
    pieces.append(body[cursor:])
    if front_matter:
        plan.front_matter = _follow_front_matter(front_matter, root, add, plan)
    if problems:
        raise ValueError("\n".join(problems))
    plan.body = "".join(pieces)
    return plan


_FRONT_MATTER_IMAGE_LINE = re.compile(
    r"^(?P<key>" + "|".join(FRONT_MATTER_IMAGE_KEYS) + r")(?P<colon>[ \t]*:[ \t]*)(?P<quote>[\"']?)(?P<value>[^\"'\n#]+?)(?P=quote)(?P<tail>[ \t]*(?:#.*)?)$",
    re.M,
)


def _follow_front_matter(text: str, root: Path, add: Callable, plan: StoryImagePlan) -> str | None:
    """``text`` with each card picture moved to the stored path of the picture it names; None when nothing moved."""
    planned_before = list(plan.images)

    def moved(match: re.Match) -> str:
        value = match.group("value").strip()
        if "://" in value or value.startswith("//") or "/responsive/" in value:
            return match.group(0)
        key = match.group("key")
        local = _resolve_under(root, value) if _is_local_reference(value) else None
        if local is not None:
            image = add(value, local, "dark" if key.endswith("Dark") else "light")
            target = image.src_path if image is not None else None
        else:
            lead = "/" if value.startswith("/") else ""
            stored = value.lstrip("/")
            stored = stored[len("media/"):] if stored.startswith("media/assets/") else stored
            same_name = [image for image in planned_before if _stem_key(image.src_path) == _stem_key(stored) and image.src_path != stored]
            if not stored.startswith("assets/") or len({image.src_path for image in same_name}) != 1:
                return match.group(0)
            target = lead + same_name[0].src_path
        if target is None or target == value:
            return match.group(0)
        plan.front_matter_edits.append((key, value, target))
        return f"{key}{match.group('colon')}{match.group('quote')}{target}{match.group('quote')}{match.group('tail')}"

    rewritten = _FRONT_MATTER_IMAGE_LINE.sub(moved, text)
    return rewritten if plan.front_matter_edits else None


def _check_aspect(light: PlannedStoryImage, dark: PlannedStoryImage, problems: list[str]) -> None:
    light_ratio, dark_ratio = light.ratio, dark.ratio
    if light_ratio is None or dark_ratio is None:
        unknown = light if light_ratio is None else dark
        problems.append(f"{unknown.ref}: cannot read its dimensions, so the light/dark aspect ratio cannot be checked.")
        return
    if abs(light_ratio - dark_ratio) / light_ratio > DARK_ASPECT_TOLERANCE:
        problems.append(
            f"{dark.ref}: the dark version of {light.ref} has a different aspect ratio "
            f"({_shape(dark)} vs {_shape(light)}); the two files must have the same proportions (within 0.5%)."
        )


def _shape(image: PlannedStoryImage) -> str:
    if image.width and image.height:
        return f"{image.width}x{image.height}"
    return f"ratio {image.ratio:.3f}" if image.ratio else "unknown size"


def _rewrite_directive(text: str, root: Path, add_pair: Callable, plan: StoryImagePlan) -> str:
    src = _attribute_span(text, "src")
    if src is None or not _is_local_reference(src[2]):
        return text
    dark_attribute = _attribute_span(text, "srcDark")
    explicit_dark = None
    if dark_attribute is not None and (_is_local_reference(dark_attribute[2]) or dark_attribute[2].strip().lower() == "none"):
        explicit_dark = dark_attribute[2]
    light, dark = add_pair(src[2], explicit_dark, dark_attribute is None)
    if light is None and _resolve_under(root, src[2]) is None:
        plan.unresolved.append(src[2])
        return text
    if light is None:
        return text
    edits = [(src[0], src[1], f'src="{light.src_path}"')]
    if dark is not None:
        if dark_attribute is not None:
            edits.append((dark_attribute[0], dark_attribute[1], f'srcDark="{dark.src_path}"'))
        else:
            edits.append((src[1], src[1], f' srcDark="{dark.src_path}"'))
    for begin, finish, replacement in sorted(edits, reverse=True):
        text = text[:begin] + replacement + text[finish:]
    return text


def _rewrite_markdown(text: str, root: Path, add_pair: Callable, plan: StoryImagePlan) -> str:
    match = _MARKDOWN_IMAGE_RE.fullmatch(text)
    reference = match.group("src")
    if not _is_local_reference(reference):
        return text
    light, dark = add_pair(reference, None, True)
    if light is None:
        if _resolve_under(root, reference) is None:
            plan.unresolved.append(reference)
        return text
    if dark is not None:
        plan.notes.append(
            f"{dark.ref}: uploaded next to {light.ref}, but a Markdown image has no srcDark; "
            "use an ::image{} directive for the dark picture to show."
        )
    return f"![{match.group('alt')}]({light.src_path}{match.group('title') or ''})"


# -- uploads and auth lanes ---------------------------------------------------------------------------------------

def user_identity() -> tuple[str, str]:
    """``(Cognito ID token, issuer)`` of the signed-in user for this process's GraphQL endpoint."""
    from .cli_user_auth import config_for_endpoint, selected_headers
    from .env import graphql_endpoint

    endpoint = graphql_endpoint()
    headers = selected_headers(endpoint)
    if not headers or not headers.get("Authorization"):
        raise ValueError("No signed-in user session; run `papyrus login <site>` first.")
    return headers["Authorization"], config_for_endpoint(endpoint).issuer


def identity_pool_id(explicit: str | None = None) -> str:
    from .env import identity_pool_id_from_amplify_outputs, site_host_in_use

    found = (explicit or "").strip() or identity_pool_id_from_amplify_outputs()
    if not found and site_host_in_use():
        raise ValueError(
            f"No identity pool: {site_host_in_use()} does not publish one (a site that has not been upgraded to a Papyrus release that "
            "does serves none in /.well-known/papyrus-site.json). Pass --identity-pool-id, or set PAPYRUS_IDENTITY_POOL_ID."
        )
    if not found:
        raise ValueError(
            "No identity pool configured: the signed-in user lane needs the site's Cognito identity pool to upload "
            "to S3. Pass --identity-pool-id, set PAPYRUS_IDENTITY_POOL_ID, or provide amplify_outputs.json."
        )
    return found


def _cognito_identity_client(region: str) -> Any:
    import boto3
    from botocore import UNSIGNED
    from botocore.config import Config

    return boto3.client("cognito-identity", region_name=region, config=Config(signature_version=UNSIGNED))


def _s3_client(credentials: dict[str, str], region: str | None) -> Any:
    import boto3

    return boto3.client(
        "s3",
        region_name=region,
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretKey"],
        aws_session_token=credentials["SessionToken"],
    )


def user_lane_s3_client(pool_id: str | None = None) -> Any:
    """An S3 client holding the signed-in user's temporary identity-pool credentials (never AWS profile keys)."""
    id_token, issuer = user_identity()
    match = re.fullmatch(r"https://cognito-idp\.([a-z0-9-]+)\.amazonaws\.com/([\w-]+)", issuer)
    if not match:
        raise ValueError(f"Cannot derive the Cognito region and user pool from issuer {issuer!r}.")
    region, user_pool = match.groups()
    resolved_pool = identity_pool_id(pool_id)
    pool_region = resolved_pool.split(":", 1)[0] if ":" in resolved_pool else region
    logins = {f"cognito-idp.{region}.amazonaws.com/{user_pool}": id_token}
    identity = _cognito_identity_client(pool_region)
    identity_id = identity.get_id(IdentityPoolId=resolved_pool, Logins=logins)["IdentityId"]
    credentials = identity.get_credentials_for_identity(IdentityId=identity_id, Logins=logins)["Credentials"]
    return _s3_client(credentials, region)


def open_media_store(bucket: str | None = None, pool_id: str | None = None) -> Any:
    """The S3 store for this process's lane: identity-pool credentials for a signed-in user, else the AWS credentials."""
    from .media_store import S3MediaStore
    from .user_auth_mode import user_auth_requested

    if user_auth_requested():
        return S3MediaStore(bucket, client=user_lane_s3_client(pool_id))
    return S3MediaStore(bucket)


def upload_planned_images(plan: StoryImagePlan, store: Any) -> list[tuple[PlannedStoryImage, str]]:
    """Put every planned file in the store; an object already there with the same content is left alone."""
    from .story_provenance import current_provenance

    uploads = [(image, store.put(image.storage_path, image.local_path, content_type=image.content_type, sha256=image.sha256))
               for image in plan.images]
    actor = current_provenance()
    if actor:
        plan.uploaders.update((image.src_path, actor) for image, outcome in uploads if outcome == "uploaded")
    return uploads


def plan_lines(plan: StoryImagePlan, item_id: str) -> list[str]:
    lines = []
    for image in plan.images:
        pairing = f"\tdark of {image.paired_with}" if image.paired_with else ""
        lines.append(
            "\t".join(
                ["stories", "save-version", "image", image.role, image.ref, media_id_for(item_id, image.src_path),
                 image.storage_path, f"{image.size} bytes"]
            )
            + pairing
        )
    lines += [f"stories\tsave-version\tfront-matter\t{key}\t{was}\t{now}" for key, was, now in plan.front_matter_edits]
    lines += [f"stories\tsave-version\timage-unresolved\t{ref}\tnot found under --images; left unchanged" for ref in plan.unresolved]
    lines += [f"stories\tsave-version\timage-note\t{note}" for note in plan.notes]
    lines += light_only_figure_lines(plan)
    lines += [
        f"stories\tsave-version\tfigure-embedded-text\t{image.ref}\tnote: this figure holds {image.figure['textLabels']} piece(s) of text, which a translation shows in this "
        "language unless someone makes a variant (optional: `papyrus figures variants create`). Prefer marks, or move the words into the caption."
        for image in plan.images if image.role == "light" and image.figure and image.figure.get("embeddedText")
    ]
    return lines
