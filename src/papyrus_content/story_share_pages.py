"""The static pages of share links for anyone (docs/story-share-links.md): written, refreshed and removed by the content-actions function, under the projection lease.

A page lives at ``<root>drafts/<token>/index.html`` with its own copies of its pictures under ``img/``, every object ``Cache-Control: no-store``. ``DraftStore`` is the only writer and
refuses any key outside that folder. A link ends by being revoked, expiring, or its Story being published or spiked; the page is removed within one sweep (``sweep``) and at once when
the function itself did the ending. A link that follows the current version is drawn again when a new version is saved (``refresh_story``); when that fails, the failure is kept on the
link (``renderError``) where the newsroom shows it, the old page stays up, and the next sweep tries again.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Any

from .projection.drafts import DraftStore, DraftStoreRefused, public_path
from .projection.source import PublishedContentSource
from .story_share_render import ShareShell, public_origin_of, render_story_page, share_note, shape_share_page
from .story_share_view import original_storage_path, site_relative
from .publishing import utc_now_iso
from .story_shares import (
    ACTIVE,
    ANYONE,
    ENDED,
    MODEL,
    PAGE_LIVE,
    PAGE_REMOVED,
    PAGE_REMOVING,
    ShareRefused,
    ending_reason,
    is_static,
    pick_version,
    record_story_event,
    _versions,
)

Fetch = Callable[[str], "tuple[bytes, str] | None"]
# No SVG: S3 cannot send a Content-Security-Policy, and an SVG opened by itself on the site's own origin can run script. A draft shows an SVG picture as missing.
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"}
ERROR_LIMIT = 300


def page_url(projector, token: str) -> str | None:
    """Where the static page is, on the site's own origin."""
    origin = public_origin_of(projector)
    root = getattr(getattr(projector, "policy", None), "root", "")
    return f"{origin}{public_path(root, token)}" if origin else None


class DraftPages:
    """Writes, refreshes and removes static draft pages. ``fetch_site(key)`` reads an object of the site's bucket (a rendition), ``fetch_media(storage_path)`` an original of the media store;
    each returns ``(body, content_type)`` or None."""

    def __init__(self, client: Any, projector, store: DraftStore, *, fetch_site: Fetch, fetch_media: Fetch, site_index: Callable[[], Any] | None = None) -> None:
        self.client, self.projector, self.store = client, projector, store
        self._fetch_site, self._fetch_media = fetch_site, fetch_media
        self._site_index = site_index or (lambda: PublishedContentSource(client).site_index())

    # -------------------------------------------------------------- writing

    def draw(self, row: dict, version: dict, site: Any) -> tuple[str, dict[str, tuple[bytes, str]]]:
        token, origin = row["token"], public_origin_of(self.projector)
        pictures: dict[str, tuple[bytes, str]] = {}
        root = self.store.root
        base = public_path(root, token)

        def rewrite(url: str) -> str | None:
            site_path = site_relative(url, origin)
            if site_path is not None:
                got = self._fetch_site(site_path.split("?", 1)[0].lstrip("/"))
            else:
                stored = original_storage_path(self.client, version, url)
                got = self._fetch_media(stored) if stored else None
            if got is None:
                return None
            body, content_type = got
            suffix = PurePosixPath(url.split("?", 1)[0]).suffix.lower()
            if not content_type.lower().startswith("image/") or suffix not in IMAGE_SUFFIXES:
                return None
            name = f"img/{hashlib.sha256(body).hexdigest()[:24]}{suffix}"
            pictures[name] = (body, content_type)
            return base + name

        note = share_note(int(version.get("versionNumber") or 0) or None, row.get("versionNumber") is None, False)
        shell = ShareShell(public_origin=origin, absolutify_links=False, rewrite_image=rewrite, note=note)
        return shape_share_page(render_story_page(self.projector, version, site), shell).html, pictures

    def publish(self, row: dict, *, now: str | None = None) -> dict[str, Any]:
        """Draws the page of this link and writes it with its pictures; returns the fields the link record now has. Raises on any failure, having left the earlier page as it was."""
        now = now or utc_now_iso()
        versions = _versions(self.client, row["storyLineageId"])
        version = pick_version(versions, row.get("versionNumber"))
        if version is None:
            raise ShareRefused("That version was not found.")
        html, pictures = self.draw(row, version, self._site_index())
        token = row["token"]
        written = [self.store.put(token, name, body, content_type) for name, (body, content_type) in sorted(pictures.items())]
        written.append(self.store.put(token, "index.html", html.encode("utf-8"), "text/html; charset=utf-8"))
        for stale in set(self.store.keys(token)) - set(written):  # pictures an earlier version used and this one does not
            self.store._s3.delete_object(Bucket=self.store._bucket, Key=stale)
        self.store.invalidate(token, written)
        return {
            "pageState": PAGE_LIVE,
            "renderedVersionId": version["id"],
            "renderedContentHash": version.get("contentHash") or "",
            "renderedVersionNumber": int(version.get("versionNumber") or 0),
            "renderedAt": now,
            "renderError": None,
        }

    def as_publisher(self) -> Callable[[dict], dict]:
        """What ``create_share`` calls for a link for anyone: draws and writes the page, keeps the result on the record, and when anything fails removes what was written before the error goes on."""

        def publisher(row: dict) -> dict:
            try:
                fields = self.publish(row)
                self.client.update_record(MODEL, {"id": row["id"], **fields})
                return fields
            except Exception:
                try:
                    self.store.delete_all(row["token"])
                except Exception:  # noqa: BLE001 - the original failure is the one to report
                    pass
                raise

        return publisher

    def remove(self, row: dict) -> str:
        """Deletes the page and its pictures and asks the edge to forget them. Returns the new ``pageState``: removed, or removing when the edge asked for a retry."""
        try:
            self.store.delete_all(row["token"])
        except DraftStoreRefused:
            raise
        except Exception as error:  # noqa: BLE001 - the objects may be gone while the edge call failed; the sweep asks again
            self.client.update_record(MODEL, {"id": row["id"], "pageState": PAGE_REMOVING, "renderError": f"The page is deleted; the edge could not be told ({type(error).__name__}). It is retried."})
            return PAGE_REMOVING
        self.client.update_record(MODEL, {"id": row["id"], "pageState": PAGE_REMOVED, "renderError": None})
        return PAGE_REMOVED

    # -------------------------------------------------------------- keeping them true

    def _record_failure(self, row: dict, error: Exception, now: str) -> str:
        message = f"{type(error).__name__}: {str(error)[:ERROR_LIMIT]}"
        self.client.update_record(MODEL, {"id": row["id"], "renderError": message, "renderErrorAt": now})
        print(json.dumps({"storySharePageFailed": type(error).__name__, "shareId": row.get("shareId")}))  # never the token
        return message

    def refresh(self, row: dict, now: str | None = None) -> bool:
        """Draws a link that follows the current version again. A failure is kept on the link and returned False; it never raises."""
        now = now or utc_now_iso()
        try:
            self.client.update_record(MODEL, {"id": row["id"], **self.publish(row, now=now)})
            return True
        except Exception as error:  # noqa: BLE001 - a save must never wait on this; the failure is made visible instead
            self._record_failure(row, error, now)
            return False

    def refresh_story(self, lineage_id: str, now: str | None = None) -> dict[str, Any]:
        """After a new version is saved: draws again every live link of this Story that follows the current version. Pinned links do not change."""
        refreshed, failed = 0, 0
        for row in self.client.list_by_index("storySharesByStoryAndCreatedAt", lineage_id):
            if is_static(row) and (row.get("status") or ACTIVE) == ACTIVE and row.get("versionNumber") is None and row.get("pageState") == PAGE_LIVE:
                if self.refresh(row, now):
                    refreshed += 1
                else:
                    failed += 1
        return {"refreshed": refreshed, "failed": failed}

    def sweep(self, now: str | None = None) -> dict[str, Any]:
        """The one pass that keeps every static page true to its link: removes the pages of links that ended, expired, or whose Story was published or spiked, finishes removals whose edge
        call failed, and draws again a followed-current link whose Story has a newer version (a save by any path, or an earlier failure)."""
        now = now or utc_now_iso()
        report: dict[str, Any] = {"removed": 0, "refreshed": 0, "failed": 0}
        for row in self.client.list_records(MODEL):
            if not is_static(row):
                continue
            state, status = row.get("pageState"), row.get("status") or ACTIVE
            try:
                if state == PAGE_REMOVING:
                    self.store.invalidate(row["token"], [])
                    self.client.update_record(MODEL, {"id": row["id"], "pageState": PAGE_REMOVED, "renderError": None})
                    report["removed"] += 1
                elif state == PAGE_LIVE and status == ACTIVE:
                    reason = ending_reason(self.client, row, now)
                    if reason is not None:
                        self.client.update_record(MODEL, {"id": row["id"], "status": ENDED, "endedAt": now, "endedReason": reason})
                        record_story_event(self.client, row["storyLineageId"], {"at": now, "kind": "ended", "shareId": row.get("shareId"), "reason": reason})
                        self.remove(row)
                        report["removed"] += 1
                    elif row.get("versionNumber") is None and self._behind(row):
                        report["refreshed" if self.refresh(row, now) else "failed"] += 1
                elif state == PAGE_LIVE:  # revoked or ended by a hook: the page goes
                    self.remove(row)
                    report["removed"] += 1
            except Exception as error:  # noqa: BLE001 - one link's trouble never stops the others
                self._record_failure(row, error, now)
                report["failed"] += 1
        return report

    def _behind(self, row: dict) -> bool:
        version = pick_version(_versions(self.client, row["storyLineageId"]), None)
        return version is not None and (version["id"] != row.get("renderedVersionId") or (version.get("contentHash") or "") != (row.get("renderedContentHash") or ""))

    def remove_story(self, lineage_id: str) -> int:
        """Removes the pages of this Story's links that have ended (right after a publish, spike or revoke through the function). Returns how many."""
        removed = 0
        for row in self.client.list_by_index("storySharesByStoryAndCreatedAt", lineage_id):
            if is_static(row) and row.get("pageState") in (PAGE_LIVE, PAGE_REMOVING) and (row.get("status") or ACTIVE) != ACTIVE:
                try:
                    self.remove(row)
                    removed += 1
                except Exception as error:  # noqa: BLE001
                    self._record_failure(row, error, utc_now_iso())
        return removed


__all__ = ["DraftPages", "page_url", "ANYONE"]
