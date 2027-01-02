"""``papyrus references enrich-images``: give each Reference the preview its source page declares, for the References feed.

The feed shows an image, a one-line dek and the site name on every card. They come from the source page's own link-preview
metadata (``og:image`` / ``twitter:image``, ``og:description``, ``og:site_name``), read with link exploration. They are stored as one
``ReferenceAttachment`` per Reference with role ``preview`` and sort key ``002-preview``; no schema change. ``sourceUri`` is the
image address (nothing is downloaded or copied: the browser loads it straight from the source with no referrer), and ``metadata``
holds ``{description, siteName, title, imageUrl, fetchedAt}``. The newsroom already loads every attachment with the References,
so cards need no extra request.

New References get this automatically when they are created (``attach_preview``, called by the monitoring router after delivery, by
the user/agent URL intake and by email-submission registration); this command is the backfill and refresh tool.

Idempotent: a Reference that already has a preview attachment is skipped unless ``--refresh``. A page that declares no image and no
description is recorded as checked (an attachment with only ``checkedAt``) so it is not fetched again on every run.

The command runs signed in through ``parity/B07.py``, which sends each Reference to the staff door operation ``reference.preview`` (``door_ops/b07.py``). The function
here writes with the AWS lane's own rights and runs only when a command line names that lane.
"""

from __future__ import annotations

import json
import mimetypes
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from .ids import hash_short
from .link_exploration import Exploration, PageMetadata, explore
from .options import normalize_string, parse_options, resolve_mutation_apply
from .reference_titles import needs_title, record_page_title
from .x_post_title import is_x_post, x_post_title

PREVIEW_ROLE = "preview"
PREVIEW_SORT_KEY = "002-preview"
LISTING_PAGE_CEILING = 1000
SMALLEST_BOUNDED_LISTING_PAGE = 25
ROWS_READ_PER_PREVIEW_WANTED = 10


def _iso(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _http_address(value: Any) -> str | None:
    text = normalize_string(value)
    return text if text and text.lower().startswith(("http://", "https://")) else None


def preview_attachment_id(reference: dict[str, Any]) -> str:
    version_key = "reference#" + str(reference["id"])
    return f"reference-attachment-{hash_short([version_key, PREVIEW_ROLE, PREVIEW_SORT_KEY])}"


def preview_attachment(reference: dict[str, Any], exploration: Exploration, now: datetime) -> dict[str, Any]:
    """The ``ReferenceAttachment`` row for one Reference's preview. A page with no metadata still yields a "checked" row."""
    version_key = f"reference#{reference['id']}"
    metadata = exploration.metadata.as_dict() if exploration.metadata else {}
    image = metadata.get("imageUrl")
    guessed = mimetypes.guess_type(urllib.parse.urlsplit(image).path)[0] if image else None
    stamp = _iso(now)
    return {
        "id": preview_attachment_id(reference),
        "referenceId": reference["id"],
        "referenceLineageId": reference.get("lineageId") or reference["id"],
        "referenceVersionNumber": reference.get("versionNumber"),
        "referenceVersionKey": version_key,
        "role": PREVIEW_ROLE,
        "sortKey": PREVIEW_SORT_KEY,
        "sourceUri": image,
        "filename": metadata.get("siteName") or urllib.parse.urlsplit(str(reference.get("sourceUri") or "")).hostname,
        "mediaType": guessed if guessed and guessed.startswith("image/") else ("image/*" if image else None),
        "importedAt": stamp,
        "metadata": json.dumps({**metadata, "checkedAt": stamp, "via": "link_exploration"}, sort_keys=True),
    }


def exploration_from_preview(url: str, preview: dict[str, Any]) -> Exploration:
    """An ``Exploration`` rebuilt from page metadata an earlier capture already read (``Capture.preview``), so no second fetch is needed."""
    return Exploration(True, url, via="direct", metadata=PageMetadata(
        image_url=preview.get("imageUrl"), description=preview.get("description"),
        site_name=preview.get("siteName"), title=preview.get("title")))


def attach_preview(
    client: Any,
    reference: dict[str, Any],
    *,
    exploration: Exploration | None = None,
    explorer: Callable[..., Exploration] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    log: Callable[[str], None] = print,
    post_title: Callable[[str], str | None] = x_post_title,
) -> str:
    """Write the preview attachment for one newly created Reference. Idempotent, and NEVER raises.

    A Reference that is an X post and still titled with its address first takes the post's author and text as its title (``x_post_title.py``):
    the page read below cannot give one.

    Skips when the Reference version already has a preview. Uses ``exploration`` when the caller already read the page (curation's
    capture), else fetches once. A page with no image still gets its "checked" row. Logs one JSON line and returns
    ``written``, ``exists`` or ``failed``; creating the Reference must never depend on this.
    """
    reference_id = reference.get("id") if isinstance(reference, dict) else None
    _title_from_x_post(client, reference, post_title, log)
    try:
        if client.get_record("ReferenceAttachment", preview_attachment_id(reference)):
            return "exists"
        found = exploration
        if found is None:
            address = _http_address(reference.get("sourceUri"))
            if address is None:
                raise ValueError("no web address")
            found = (explorer or explore)(address, want_text=False, use_search=False)
        if not page_was_read(found):
            raise RuntimeError(f"page not readable: {found.failure or 'unknown'}")
        row = preview_attachment(reference, found, now())
        client.upsert("ReferenceAttachment", row)
        # The card copies (picture, description, site name) go onto the Reference at the moment the preview is known, so a public block draws its card
        # from the one row an index returns. One mutation per new Reference; none when the row already holds the same values.
        from .reference_public_fields import card_update
        try:
            card_update(client, reference, row)
        except Exception as error:  # noqa: BLE001 - the preview is saved; a card copy that failed is filled in by `papyrus references backfill-public-fields`
            log(json.dumps({"referenceCardFields": "failed", "referenceId": reference_id, "reason": f"{type(error).__name__}: {str(error)[:200]}"}, sort_keys=True))
        log(json.dumps({"referencePreview": "written", "referenceId": reference_id, "withImage": bool(row["sourceUri"]),
                        "reused": exploration is not None}, sort_keys=True))
        _title_from_preview(client, reference, found, log)
        return "written"
    except Exception as error:  # noqa: BLE001 - a preview is decoration; it must never block or fail the Reference
        try:
            log(json.dumps({"referencePreview": "failed", "referenceId": reference_id,
                            "reason": f"{type(error).__name__}: {str(error)[:200]}"}, sort_keys=True))
        except Exception:  # noqa: BLE001
            pass
        return "failed"


def attach_preview_for(client: Any, reference_id: str, *, deadline_seconds: float | None = None, explorer: Callable[..., Exploration] | None = None) -> str:
    """The asynchronous attach for one Reference an intake request created and left without a preview (``content-actions`` ``reference-preview`` task).

    Reads the Reference, then ``attach_preview`` it. ``deadline_seconds`` is how long the page may be read: the task's invocation passes what it has left,
    so a page that outlasts it ends as a failure the invocation reports and is retried, never as an invocation killed mid-read. Returns ``written``,
    ``exists``, ``failed`` or ``skipped`` (the Reference is gone, is not the current version or has no web address: nothing to retry)."""
    from .link_exploration import DEADLINE_SECONDS

    reference = client.get_record("Reference", reference_id)
    if not reference or reference.get("versionState", "current") != "current" or not _http_address(reference.get("sourceUri")):
        return "skipped"
    read = explorer or explore
    return attach_preview(client, reference, explorer=lambda url, **options: read(url, deadline_seconds=min(deadline_seconds or DEADLINE_SECONDS, DEADLINE_SECONDS), **options))


def _title_from_x_post(client: Any, reference: Any, post_title: Callable[[str], str | None], log: Callable[[str], None]) -> None:
    """An X post Reference titled with its own address takes ``<author> on X: "<text>"``. Never raises, never replaces a real title."""
    try:
        if not isinstance(reference, dict) or not needs_title(reference) or not is_x_post(reference.get("sourceUri")):
            return
        title = post_title(str(reference["sourceUri"]))
        outcome = record_page_title(client, reference, title) if title else "unavailable"
        log(json.dumps({"referenceTitle": outcome, "referenceId": reference.get("id"), "via": "x-oembed"}, sort_keys=True))
    except Exception as error:  # noqa: BLE001 - the title is a repair on top of a delivered Reference
        log(json.dumps({"referenceTitle": "failed", "referenceId": reference.get("id"), "via": "x-oembed",
                        "reason": f"{type(error).__name__}: {str(error)[:200]}"}, sort_keys=True))


def _title_from_preview(client: Any, reference: dict[str, Any], found: Exploration, log: Callable[[str], None]) -> None:
    """A Reference titled with its own address takes the title this same page read declares (reference_titles.py). Never raises, never replaces a real title."""
    try:
        if needs_title(reference) and found.metadata and found.metadata.title:
            outcome = record_page_title(client, reference, found.metadata.title)
            log(json.dumps({"referenceTitle": outcome, "referenceId": reference.get("id")}, sort_keys=True))
    except Exception as error:  # noqa: BLE001 - the title is a repair on top of a delivered Reference
        log(json.dumps({"referenceTitle": "failed", "referenceId": reference.get("id"), "reason": f"{type(error).__name__}: {str(error)[:200]}"}, sort_keys=True))


def page_was_read(found: Exploration) -> bool:
    return found.ok or bool(found.metadata and found.metadata.as_dict())


def enrich_reference_previews(
    client: Any,
    *,
    corpus: str | None = None,
    limit: int | None = None,
    refresh: bool = False,
    dry_run: bool = False,
    explorer: Callable[..., Exploration] = explore,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    preview_one: Callable[[dict[str, Any]], str] | None = None,
    listing_options: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fetch and store previews for current References. Returns counts; never raises for one bad page.

    ``preview_one`` replaces how one Reference is previewed (the staff door does it for a signed-in caller): it answers ``withImage``, ``withoutImage``, ``failed`` or
    ``alreadyHave``. ``listing_options`` narrows what each model's listing reads."""

    def preview_with_this_clients_own_rights(reference: dict[str, Any]) -> str:
        found = explorer(str(reference["sourceUri"]), want_text=False, use_search=False)
        if not page_was_read(found):
            return "failed"
        row = preview_attachment(reference, found, now())
        if not dry_run:
            client.upsert("ReferenceAttachment", row)
            from .reference_public_fields import card_update
            card_update(client, reference, row)
            _title_from_preview(client, reference, found, lambda line: None)
        return "withImage" if row["sourceUri"] else "withoutImage"

    preview_one = preview_one or preview_with_this_clients_own_rights
    listing_options = listing_options or {}
    counts = {"considered": 0, "alreadyHave": 0, "withImage": 0, "withoutImage": 0, "failed": 0, "written": 0}

    def count_outcome_of(reference: dict[str, Any]) -> None:
        outcome = preview_one(reference)
        counts[outcome] += 1
        if outcome in ("withImage", "withoutImage") and not dry_run:
            counts["written"] += 1

    if limit is not None and hasattr(client, "iter_record_pages") and hasattr(client, "list_by_index"):
        _enrich_the_first_references_without_a_preview(client, counts, limit=limit, corpus=corpus, refresh=refresh, listing=listing_options.get("Reference", {}),
                                                       preview_one=count_outcome_of)
        return counts
    references = [
        row for row in client.list_records("Reference", **listing_options.get("Reference", {}))
        if (row.get("versionState") in (None, "current")) and _http_address(row.get("sourceUri"))
        and (corpus is None or row.get("corpusId") == corpus)
    ]
    existing = {row.get("referenceVersionKey") for row in client.list_records("ReferenceAttachment", **listing_options.get("ReferenceAttachment", {}))
                if row.get("role") == PREVIEW_ROLE}
    counts["considered"] = len(references)
    attempted = 0
    for reference in references:
        if f"reference#{reference['id']}" in existing and not refresh:
            counts["alreadyHave"] += 1
            continue
        if limit is not None and attempted >= limit:
            break
        attempted += 1
        count_outcome_of(reference)
    return counts


def _enrich_the_first_references_without_a_preview(client: Any, counts: dict[str, Any], *, limit: int, corpus: str | None, refresh: bool, listing: Mapping[str, Any],
                                                   preview_one: Callable[[dict[str, Any]], None]) -> None:
    """The bounded read behind ``--limit``: References are read a small page at a time and each one's preview is asked from the index of its own attachments, so the run stops
    after ``limit`` previews and never lists every Reference and every attachment of the site first. ``considered`` counts the References looked at, not the site's."""
    page_size = min(int(listing.get("page_size") or LISTING_PAGE_CEILING), max(SMALLEST_BOUNDED_LISTING_PAGE, limit * ROWS_READ_PER_PREVIEW_WANTED))
    reading = {key: value for key, value in listing.items() if key != "page_size"}
    attempted = 0
    for page in client.iter_record_pages("Reference", page_size=page_size, **reading):
        for reference in page:
            if not ((reference.get("versionState") in (None, "current")) and _http_address(reference.get("sourceUri"))
                    and (corpus is None or reference.get("corpusId") == corpus)):
                continue
            counts["considered"] += 1
            if not refresh and _has_a_preview(client, reference):
                counts["alreadyHave"] += 1
                continue
            preview_one(reference)
            attempted += 1
            if attempted >= limit:
                return


def _has_a_preview(client: Any, reference: Mapping[str, Any]) -> bool:
    rows = client.list_by_index("referenceAttachmentsByReferenceVersionAndSortKey", f"reference#{reference['id']}", fields="id referenceVersionKey role")
    return any(row.get("role") == PREVIEW_ROLE for row in rows)


def enrichment_options(flags: list[str]) -> dict[str, Any]:
    options = parse_options(flags)
    for flag in ("corpus", "limit"):
        if options.get(flag) is True:
            raise ValueError(f"--{flag} needs a value.")
    apply = resolve_mutation_apply(options, "references enrich-images")
    return {"corpus": normalize_string(options.get("corpus")), "limit": int(options["limit"]) if options.get("limit") else None,
            "refresh": bool(options.get("refresh")), "dry_run": not apply}


def print_enrichment_counts(counts: Mapping[str, Any], *, dry_run: bool) -> None:
    print("references\tenrich-images\t" + "\t".join(f"{key}={value}" for key, value in counts.items()) + ("\tdry-run" if dry_run else ""))


def references_enrich_images(flags: list[str]) -> None:
    """papyrus references enrich-images [--corpus <id>] [--limit N] [--refresh] [--dry-run]

    Reads each current Reference's source page and stores its link-preview image, description and site name as a ``preview``
    attachment (see this module). Writes by default; ``--dry-run`` fetches and counts without writing.
    """
    from .graphql_authoring import create_authoring_client

    options = enrichment_options(flags)
    client, _ = create_authoring_client()
    print_enrichment_counts(enrich_reference_previews(client, **options), dry_run=options["dry_run"])
