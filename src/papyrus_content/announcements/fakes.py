"""In-memory stand-ins for the specs and tests: Story fixtures over the records backend, a Caducus ``x`` channel that behaves as its contract documents, and the settings document.
No network, no AWS, and never a real post.
"""
from __future__ import annotations

import copy
from typing import Any, Mapping, Sequence

from .channel import FAILED, QUEUED, REFUSED, SENT, WITHDRAWN, DeliveryView
from .records_fakes import RecordsBackend


#: When a fixture Story went live and was rated unless a spec says otherwise: after every rule the specs write (their clocks are all earlier).
STORY_AT = "2026-11-20T09:30:00Z"


class StoryFixtures:
    """Story versions and their published copies, for a backend whose ``items`` and ``published`` are the ``Item`` and ``PublishedItem`` tables."""

    items: dict[str, dict]
    published: dict[str, dict]

    def add_story(self, lineage: str, *, stars: int | None = None, published: bool = True, story_type: str = "article", section: str | None = None,
                  title: str = "Can a system keep a secret from itself?", deck: str = "A look at non-interference.", body: str = "A system can keep a secret.",
                  summary: str = "", published_at: str | None = STORY_AT, rated_at: str | None = STORY_AT) -> None:
        """A Story as the records hold it. ``published_at`` is when its version went live (``versionPublishedAt``) and ``rated_at`` when its rating was given (``starRatedAt``); by default
        both are ``STORY_AT``, after the rules the specs set (those take effect at the specs' own clocks, all earlier), so a Story the spec adds comes after its rules unless the spec says
        otherwise."""
        metadata = f"{{\"frontMatterYaml\": \"summary: {summary}\\n\"}}" if summary else "{}"
        row = {"id": f"{lineage}-v1", "lineageId": lineage, "versionNumber": 1, "versionState": "current", "type": story_type, "section": section, "slug": lineage,
               "title": title, "deck": deck, "bodyMarkus": body, "status": "published" if published else "draft", "stage": "published" if published else "draft",
               "starRating": stars, "starRatedAt": rated_at if stars else None, "versionPublishedAt": published_at if published else None, "metadata": metadata}
        self.items[row["id"]] = row
        if published:
            self.published[f"published-{lineage}"] = {**row, "id": f"published-{lineage}", "sourceItemId": row["id"]}

    def sitemap(self, pages: Mapping[str, str] | None = None) -> Any:
        """The site's sitemap as ``public_paths.sitemap_paths`` fetches it: every published Story's page, at ``pages[lineage]`` when given (``/articles/<slug>/`` on a site whose projection
        puts a type under its own segment), else at ``/<slug>``. Read when it is fetched, so a Story published later is listed then."""
        from urllib.parse import urlsplit

        def fetch(url: str) -> str:
            parts = urlsplit(url)
            origin = f"{parts.scheme}://{parts.netloc}"
            rows = [row for row in self.published.values() if row.get("lineageId")]
            paths = [(pages or {}).get(row["lineageId"]) or f"/{row.get('slug') or row['lineageId']}" for row in rows]
            return "<urlset>" + "".join(f"<url><loc>{origin}{path}</loc></url>" for path in paths) + "</urlset>"
        return fetch

    def rate(self, lineage: str, stars: int | None, by: str | None = None, at: str | None = STORY_AT) -> None:
        self.items[f"{lineage}-v1"]["starRating"] = stars
        self.items[f"{lineage}-v1"]["starRatedAt"] = at if stars else None
        if by is not None:
            self.items[f"{lineage}-v1"]["starRatedBy"] = by

    def retire(self, lineage: str) -> None:
        self.items[f"{lineage}-v1"].update(stage="retired", metadata='{"retiredInto": {"toLineageId": "other"}}')
        self.published.pop(f"published-{lineage}", None)


class StoryRecordsBackend(StoryFixtures, RecordsBackend):
    """The Announcement, Delivery and relation tables of ``RecordsBackend``, and Story versions so a Story can be read as the announcement code reads it."""

    tenant_id = "alpha"

    def __init__(self) -> None:
        super().__init__()
        self.items = self.records.setdefault("Item", {})
        self.published = self.records.setdefault("PublishedItem", {})

    def iterate_newest_first(self, index: str, key: str, **options: Any):
        """The published head rows (``itemsByHeadStageForRating``): every current published version, newest first."""
        if index in ("itemsByHeadStageForRating", "itemsByHeadStageForRoundup"):
            yield from copy.deepcopy(sorted((row for row in self.items.values() if row.get("stage") == "published" and row.get("versionState") == "current"), key=lambda row: str(row.get("updatedAt") or ""), reverse=True))
            return
        yield from super().iterate_newest_first(index, key, **options)

    def index_many(self, index: str, keys: list[str], **options: Any) -> dict[str, list[dict[str, Any]]]:
        """The batched form of ``list_by_index``, 25 keys to a request, each request one entry of ``batches``; Story versions are answered from the items."""
        if index != "itemsByLineageAndVersion":
            return super().index_many(index, keys, **options)
        unique = [key for key in dict.fromkeys(keys) if key]
        for offset in range(0, len(unique), 25):
            self.batches.append(("index", index, len(unique[offset:offset + 25])))
        return {key: copy.deepcopy([row for row in self.items.values() if row["lineageId"] == key]) for key in unique}

    def list_by_index(self, index: str, key: str, **options: Any) -> list[dict[str, Any]]:
        if index == "itemsByLineageAndVersion":
            self.reads.append((index, key))
            return copy.deepcopy([row for row in self.items.values() if row["lineageId"] == key])
        if index == "knowledgeCorporaByRoleAndName":
            return [{"id": "knowledge-corpus-mom", "name": "Machines on Machines", "role": "canonical"}]
        if index in ("itemBySlug", "modelAttachmentsByOwnerRoleAndSortKey", "itemsByParent"):
            return []
        return super().list_by_index(index, key, **options)


class _Account:
    def __init__(self, account_id: str) -> None:
        self.key = f"CHANNELACCT#x#{account_id}"


class _Price:
    def __init__(self, amount: str) -> None:
        self.amount = amount


class FakeX:
    """Caducus's x channel as its contract documents it. ``submit`` queues; ``deliver`` is the x queue running: it asks the Guard (``guard.SpendGuard``, when one is set) before the
    post and tells it what was charged after, then posts, or refuses, or fails, and charges the price. ``withdraw`` deletes the post and charges the deletion. ``log`` is every
    hand-over and every deletion in the order they happened."""

    def __init__(self, post_price: str = "0.200", delete_price: str = "0.010") -> None:
        self.events: dict[str, dict] = {}
        self.deliveries: dict[str, dict] = {}
        self.submissions: list[str] = []
        self.withdrawals: list[str] = []
        self.next_post = 1000
        self.post_price = post_price
        self.delete_price = delete_price
        self.fail_with: str | None = None
        self.guard: Any = None
        self.log: list[tuple[str, str]] = []
        self.threads_supported = True
        self.thread_posts: list[dict] = []   # every post a thread event made, in the order made

    def submit(self, *, account_id: str, event_id: str, text: str, url: str,
               image: Mapping[str, Any] | None = None, image_required: bool = False) -> None:
        self.submissions.append(event_id)
        self.log.append(("submit", event_id))
        if event_id in self.events:
            return
        self.events[event_id] = {"account": account_id, "text": text, "url": url,
                                 "image": dict(image) if image is not None else None, "imageRequired": image_required}
        self.deliveries[event_id] = {"status": QUEUED, "attempts": 0}

    def supports_threads(self) -> bool:
        return self.threads_supported

    def submit_thread(self, *, account_id: str, event_id: str, posts: Sequence[Mapping[str, Any]], url: str, after: Sequence[str] = ()) -> None:
        """Caducus's thread capability as Papyrus proposes it (see ``thread.py``): one event, the ordered posts, and the posts an earlier attempt confirmed."""
        self.submissions.append(event_id)
        self.log.append(("submit", event_id))
        if event_id in self.events:
            return
        self.events[event_id] = {"account": account_id, "text": posts[0]["text"], "url": url, "image": None, "imageRequired": False, "thread": [dict(post) for post in posts], "after": list(after)}
        self.deliveries[event_id] = {"status": QUEUED, "attempts": 0}

    def deliver_thread(self, event_id: str, *, stop_after: int | None = None, ambiguous: bool = False, refusal: str | None = None) -> None:
        """The x queue running a thread event: it posts each post after the confirmed ones, each as a reply to the one before. ``stop_after`` posts that many new posts and then X
        refuses the next (the delivery fails with those posts confirmed); ``ambiguous`` posts them and then gets no clear answer for the next (which X did make), so it stops; ``refusal`` is the Guard's
        refusal before anything is posted."""
        delivery, event = self.deliveries[event_id], self.events[event_id]
        delivery["attempts"] += 1
        if refusal:
            delivery.update(status=REFUSED, reason=refusal, threadPosts=[])
            return
        confirmed, remaining = list(event["after"]), event["thread"][len(event["after"]):]
        new: list[str] = []
        for post in remaining:
            if stop_after is not None and len(new) >= stop_after:
                break
            self.next_post += 1
            new.append(str(self.next_post))
            self.thread_posts.append({"id": str(self.next_post), "text": post["text"], "media": post.get("media"), "replyTo": (confirmed + new)[-2] if len(confirmed + new) > 1 else None})
        delivery["threadPosts"] = new
        if len(confirmed) + len(new) == len(event["thread"]):
            delivery.update(status=SENT, providerMessageId=(confirmed + new)[0], cost=self.post_price)
        elif ambiguous:
            # X made the next post and its answer never came back: it is there, and nothing here confirms it.
            self.next_post += 1
            self.thread_posts.append({"id": str(self.next_post), "text": event["thread"][len(confirmed) + len(new)]["text"], "media": None, "replyTo": (confirmed + new)[-1]})
            delivery.update(status=FAILED, reason="no clear answer from X for the next post", threadAmbiguous=True)
        else:
            delivery.update(status=FAILED, reason="403 Forbidden")

    def deliver(self, event_id: str, *, refusal: str | None = None) -> None:
        delivery = self.deliveries[event_id]
        delivery["attempts"] += 1
        account = self.events[event_id]["account"]
        if not refusal and self.guard is not None and not self.fail_with:
            refusal = self.guard.refusal(_Account(account), _Price(self.post_price))
        if refusal:
            delivery.update(status=REFUSED, reason=refusal)
        elif self.fail_with:
            delivery.update(status=FAILED, reason=self.fail_with)
        else:
            self.next_post += 1
            delivery.update(status=SENT, providerMessageId=str(self.next_post), cost=self.post_price)
            if self.guard is not None:
                self.guard.charged(_Account(account), _Price(self.post_price))

    def delivery(self, event_id: str) -> DeliveryView | None:
        d = self.deliveries.get(event_id)
        if d is None:
            return None
        return DeliveryView(status=d["status"], post_id=d.get("providerMessageId"), cost=d.get("cost"), reason=d.get("reason"), attempts=d["attempts"],
                            withdrawn_by=d.get("withdrawnBy"), withdrawn_at=d.get("withdrawnAt"),
                            posts=tuple(d.get("threadPosts") or ()), ambiguous=d.get("threadAmbiguous") is True)

    def withdraw(self, event_id: str, *, by: str) -> DeliveryView:
        d = self.deliveries[event_id]
        self.withdrawals.append(event_id)
        self.log.append(("withdraw", event_id))
        total = f"{float(d.get('cost') or 0) + float(self.delete_price):.3f}"
        d.update(status=WITHDRAWN, withdrawnBy=by, withdrawnAt="2026-11-13T12:00:00Z", cost=total)
        return self.delivery(event_id)


class MemoryDocument:
    """The settings document store (``stores.DynamoSettings`` in the function): ``get`` and ``put`` of one JSON document."""

    def __init__(self) -> None:
        self.document: dict | None = None

    def get(self) -> dict | None:
        return copy.deepcopy(self.document)

    def put(self, settings: dict) -> None:
        self.document = copy.deepcopy(settings)


class FakeFunctions:
    """What ``handlers.Functions`` is, for the specs: the settings class of the ``announcements`` function over an in-memory document, and a connection status that a
    spec changes. Same methods, so the announcement code and the commands cannot tell the difference."""

    def __init__(self, clock: Any) -> None:
        from .settings import AnnouncementSettings

        self.clock = clock
        self.settings = AnnouncementSettings(MemoryDocument(), clock)
        self.connected = {"connection": "connected", "accountId": "mom", "handle": "@mom_test"}

    def read(self) -> dict:
        return self.settings.read()

    def save(self, proposed: dict, connection_status: str) -> dict:
        return self.settings.save(proposed, connection_status)

    def checked(self, proposed: dict, connection_status: str) -> dict:
        return self.settings.checked(proposed, connection_status)

    def manual_pause(self, paused: bool, by: str, reason: str | None = None) -> dict:
        return self.settings.manual_pause(paused, by, reason)

    def pause(self, reason: str, detail: str, by: str, at: str) -> None:
        self.settings.pause(reason, detail, by, at)

    def resume(self, by: str = "system", at: str | None = None, detail: str | None = None) -> None:
        self.settings.resume(by, at, detail)

    def resume_if(self, reason: str) -> None:
        self.settings.resume_if(reason)

    def status(self) -> dict:
        return dict(self.connected)

    def spent(self, account_id: str, start: Any) -> str | None:
        """What ``handlers.Functions.spent`` answers: the function reads the spend ledger a spec sets as ``ledger``."""
        return self.ledger.spent(account_id, start)

    def save_app(self, client_id: str, client_secret: str) -> dict:
        if not client_id.strip() or not client_secret.strip():
            from .x_account import AnnouncementError

            raise AnnouncementError("app_keys_missing", "Enter both the client ID and the client secret from your X developer app.")
        self.saved_app = (client_id.strip(), client_secret.strip())
        return dict(self.connected)

    @property
    def linkedin_world(self):
        if not hasattr(self, "_linkedin_world"):
            from .linkedin_fakes import LinkedInWorld

            self._linkedin_world = LinkedInWorld()
        return self._linkedin_world

    def linkedin_status(self) -> dict:
        return self.linkedin_world.accounts.status()

    def linkedin_save_app(self, client_id: str, client_secret: str) -> dict:
        return self.linkedin_world.accounts.save_app(client_id, client_secret, "spec")

    def linkedin_set_author(self, author_type: str, author_id: str | None) -> dict:
        return self.linkedin_world.accounts.set_author(author_type, author_id, "spec")

    def linkedin_set_mode(self, mode: str) -> dict:
        return self.linkedin_world.accounts.set_mode(mode, "spec")

    def linkedin_begin(self, redirect_uri: str) -> dict:
        return self.linkedin_world.accounts.begin(redirect_uri)

    def linkedin_complete(self, code: str, state: str, redirect_uri: str) -> dict:
        return self.linkedin_world.accounts.complete(code, state, redirect_uri, "spec")

    def linkedin_disconnect(self) -> dict:
        return self.linkedin_world.accounts.disconnect("spec")


def memory_story_persist(backend: "StoryRecordsBackend"):
    """The atomic write of an issue Story's next version over the in-memory records: the version is created and the expected one superseded, or the write is refused as stale when the
    current version is not the expected one or its ``updatedAt`` is not the one read (the contract of ``mcp_story_transaction.persist_agent_story_version``)."""
    from papyrus_content import story_reporting as sr

    def persist(lineage: str, expected: str, record: dict, expected_updated_at: str) -> None:
        current = sr.working_rows(sr.story_versions(backend, lineage))
        if len(current) != 1 or current[0]["id"] != expected or (current[0].get("updatedAt") or "") != expected_updated_at:
            raise ValueError("stale_version: The current Story changed; reload it before saving.")
        backend.create_record("Item", record)
        backend.update_record("Item", sr.superseding_update(current[0]))

    return persist


def story_documents(backend: "StoryRecordsBackend"):
    """The issue Stories' versions over the in-memory records (``issue_story.StoryVersions``)."""
    from .issue_story import StoryVersions

    return StoryVersions(backend, memory_story_persist(backend))
