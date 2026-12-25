"""A site with one Concept page for the Concept index scenarios (features_backend/site/concept-page-index.feature): published Stories and a wiki page in the in-memory
CMS, the relation rows and concept nodes the projection reads by index, the public Reference snapshot, the private Story ratings, and readers of the page it draws."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

from features_backend.steps.private_ratings import attach as attach_ratings
from papyrus_content.projection.engine import ProjectionContext, project_all
from papyrus_content.projection.source import PublishedContentSource
from papyrus_content.projection.standard.projector import StandardMarkusProjector
from papyrus_content.projection.story_stars import MemoryStarStore
from papyrus_content.publishing import project_item_to_published
from procedures.newsroom.tests.fake_client import FakeAuthoringClient
from procedures.newsroom.tests.projection_fixtures import RecordingWriter

ORIGIN = "https://machines.example.test"
AS_OF = date(2026, 12, 10)
NOW = "2026-12-01T00:00:00Z"
CONCEPT = "human-oversight"
PAGE_KEY = f"wiki/{CONCEPT}/index.html"
SNAPSHOT_KEY = "_data/home-page/references.json"
#: (slug, type, days old, stars). Twelve Stories: five stars, four stars, three stars, no rating and two stars. s01 is today.
STORIES = [
    ("s01", "article", 0, 5), ("s02", "post", 1, 4), ("s03", "article", 2, 3), ("s04", "post", 3, None), ("s05", "article", 4, 2), ("s06", "post", 5, 3),
    ("s07", "article", 6, 3), ("s08", "post", 7, 5), ("s09", "article", 8, 3), ("s10", "post", 9, 4), ("s11", "article", 10, 3), ("s12", "post", 11, 3),
]
STRINGS = {
    "en": {"language.name": "English", "switcherLabel": "Language", "skipToMain": "Skip to main content", "concept.stories": "Stories", "concept.references": "Findings"},
    "es-419": {"language.name": "Español", "site.name": "Máquinas Sobre Máquinas", "switcherLabel": "Idioma", "skipToMain": "Saltar al contenido principal", "home.label": "Inicio",
               "listing.pageSuffix": " — página {page}", "site.description": "Máquinas que escriben sobre máquinas.", "section.articles.label": "Artículos", "section.posts.label": "Notas",
               "section.wiki.label": "Conceptos", "translation.label": "Traducido por IA del {original}", "translation.original": "original en inglés",
               "listing.untranslated": "Todavía no hay traducciones aquí. Lee el {original}.", "listing.untranslatedOriginal": "índice en inglés",
               "seo.defaultImage": "/assets/share/default-es.png", "seo.defaultImageAlt": "Máquinas, en mayúsculas blancas sobre azul marino.",
               "notFound.title": "Página no encontrada", "notFound.heading": "Página no encontrada", "notFound.text": "Esa página no está aquí.", "notFound.back": "Volver al inicio",
               "concept.stories": "Historias", "concept.references": "Hallazgos"},
}
LANGUAGES = {"primary": "en", "enabled": ["en", "es-419"], "prefixes": {"es-419": "es"}, "public": ["en", "es-419"]}
PAGE_BODY = (
    f'# Human oversight\n\nPeople staying in charge of what machines decide.\n\n::include{{kind="block" name="knowledge-concept-index" key={CONCEPT}}}\n\n'
    f'::include{{kind="block" name="knowledge-entity" key={CONCEPT} part="neighbourhood"}}\n\n'
    f'::include{{kind="block" name="knowledge-entity" key={CONCEPT} part="trend"}}\n'
)


def item_id(slug: str) -> str:
    return f"item-{slug}"


def lineage_of(slug: str) -> str:
    return f"L-{slug}"


def public_id(slug: str) -> str:
    return hashlib.sha256(lineage_of(slug).encode("utf-8")).hexdigest()[:8]


def reference_key(name: str) -> str:
    from papyrus_content.home_page.export import public_key

    return public_key(f"R-{name}")


def record(name: str, days: int, *, stars: int | None = 3, status: str = "accepted") -> dict:
    accepted = (AS_OF - timedelta(days=days)).isoformat() + "T12:00:00.000Z"
    return {
        "key": reference_key(name), "status": status, "title": f"Finding {name}", "url": f"https://example.org/{name}", "host": "example.org", "sourceDate": None,
        "arrivedAt": accepted, "acceptedAt": accepted if status == "accepted" else None, "decidedAt": accepted, "section": None, "actor": "human",
        "stars": stars if status == "accepted" else None, "confidence": None if status == "accepted" else 0.9, "image": f"https://images.example.org/{name}.jpg",
        "summary": f"One sentence about {name}.", "medium": None,
    }


class ConceptSite:
    """``address`` is ``"id"`` or ``"slug"``; ``floor`` the site's quality floor; ``spanish`` serves a Spanish edition; ``home_page`` gives the site its References."""

    def __init__(self, *, address: str = "slug", floor: int | None = None, spanish: bool = False, home_page: bool = True, rated: bool = True, hook: str | None = None) -> None:
        self.work = Path(tempfile.mkdtemp(prefix="concept-index-"))
        self.address, self.floor, self.spanish, self.home_page, self.rated, self.hook = address, floor, spanish, home_page, rated, hook
        self.client = FakeAuthoringClient()
        self.store = RecordingWriter(self.work / "site")
        self.slugs: dict[str, str] = {}
        self.versions: dict[str, int] = {}
        self.stars = {slug: stars for slug, _type, _age, stars in STORIES} if rated else {}
        self.references: list[dict] = []
        self.reference_ratings: dict[str, int | None] = {}
        self.context: ProjectionContext | None = None
        self.client.tables.setdefault("SemanticNode", {})[f"node-{CONCEPT}"] = self._node(CONCEPT)

    def cleanup(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)

    # ------------------------------------------------------------------ content

    @staticmethod
    def _node(slug: str, status: str = "accepted") -> dict:
        return {"id": f"node-{slug}", "lineageId": f"semantic-node-editor_concept--{slug}", "nodeKey": f"editor_concept--{slug}", "status": status, "versionState": "current"}

    def publish(self, slug: str, kind: str = "article", age: int = 0, *, language: str = "en", group: str | None = None, title: str | None = None, entity_key: str | None = None,
                body: str | None = None, section: str | None = None, lineage: str | None = None, published_id: str | None = None) -> str:
        identifier = published_id or item_id(slug)
        lineage = lineage or lineage_of(slug)
        group = group or lineage
        title = title or f"About {slug}"
        self.versions[lineage] = self.versions.get(lineage, 0) + 1
        day = (AS_OF - timedelta(days=age)).isoformat()
        front = f"title: {json.dumps(title, ensure_ascii=False)}\ndate: '{day}'\ndescription: {json.dumps(f'About {slug}.')}\n" + (f"entityKey: {entity_key}\n" if entity_key else "")
        row = {"id": identifier, "lineageId": lineage, "type": kind, "slug": slug, "section": section or {"article": "articles", "post": "posts", "wiki_page": "wiki"}[kind],
               "title": title, "status": "published", "language": language, "languageGroupId": group, "contentHash": f"{slug}-{language}-{self.versions[lineage]}",
               "metadata": {"frontMatterYaml": front}, "bodyMarkus": body if body is not None else f"{title}.\n"}
        self.client.tables.setdefault("Item", {})[identifier] = row
        published, _media = project_item_to_published(row, [], published_at=f"{day}T09:00:00Z", version_published_at=NOW, version_published_by="t", version_number=self.versions[lineage])
        self.client.tables.setdefault("PublishedItem", {})[published["id"]] = published
        self.slugs[identifier] = slug
        return identifier

    def unpublish(self, slug: str) -> None:
        from papyrus_content.publishing import published_item_id_for

        self.client.tables["PublishedItem"].pop(published_item_id_for(lineage_of(slug)), None)
        self.client.tables["Item"][item_id(slug)]["status"] = "draft"

    def retitle_slug(self, slug: str, new_slug: str) -> None:
        """The Story is published again with a new slug: the same lineage and id, a new version."""
        story = next(row for row in STORIES if row[0] == slug)
        self.publish(new_slug, story[1], story[2], lineage=lineage_of(slug), published_id=item_id(slug), title=f"About {slug}")

    def publish_stories(self, slugs: list[str] | None = None, *, extra: int = 0) -> None:
        for slug, kind, age, _stars in STORIES:
            if slugs is None or slug in slugs:
                self.publish(slug, kind, age)
        for number in range(extra):
            self.publish(f"x{number:02d}", "post", 12 + number)
        self.publish(CONCEPT, "wiki_page", 30, title="Human oversight", entity_key=CONCEPT, body=PAGE_BODY, section="wiki")

    def publish_spanish(self, slugs: list[str]) -> None:
        for slug in slugs:
            story = next(row for row in STORIES if row[0] == slug)
            self.publish(f"{slug}-es", story[1], story[2], language="es-419", group=lineage_of(slug), title=f"Sobre {slug}", lineage=f"{lineage_of(slug)}--es-419", published_id=f"{item_id(slug)}--es-419")
        self.publish(CONCEPT, "wiki_page", 30, language="es-419", group=lineage_of(CONCEPT), title="Supervisión humana", entity_key=CONCEPT, body=PAGE_BODY.replace("# Human oversight", "# Supervisión humana"),
                     section="wiki", lineage=f"{lineage_of(CONCEPT)}--es-419", published_id=f"{item_id(CONCEPT)}--es-419")

    # ------------------------------------------------------------------ relations

    def tag_story(self, slug: str, concept: str = CONCEPT, predicate: str = "tagged_with") -> None:
        self.client.tables.setdefault("SemanticRelation", {})[f"story-{slug}-{concept}-{predicate}"] = {
            "id": f"story-{slug}-{concept}-{predicate}", "relationState": "current", "predicate": predicate, "subjectKind": "item", "subjectLineageId": lineage_of(slug),
            "subjectStateKey": f"item#{lineage_of(slug)}#current", "objectKind": "semanticNode", "objectId": f"node-{concept}", "objectLineageId": f"semantic-node-editor_concept--{concept}",
            "objectStateKey": f"semanticNode#semantic-node-editor_concept--{concept}#current"}

    def untag_story(self, slug: str, concept: str = CONCEPT, predicate: str = "tagged_with") -> None:
        self.client.tables["SemanticRelation"].pop(f"story-{slug}-{concept}-{predicate}")

    def tag_reference(self, name: str, concept: str = CONCEPT, predicate: str = "tagged_with", *, object_kind: str = "semanticNode") -> None:
        self.client.tables.setdefault("SemanticRelation", {})[f"ref-{name}-{concept}-{predicate}"] = {
            "id": f"ref-{name}-{concept}-{predicate}", "relationState": "current", "predicate": predicate, "subjectKind": "reference", "subjectLineageId": f"R-{name}",
            "subjectStateKey": f"reference#R-{name}#current", "objectKind": object_kind, "objectId": f"node-{concept}",
            "objectLineageId": f"semantic-node-editor_concept--{concept}" if object_kind == "semanticNode" else f"R-{concept}",
            "objectStateKey": f"semanticNode#semantic-node-editor_concept--{concept}#current" if object_kind == "semanticNode" else f"reference#R-{concept}#current"}

    def set_snapshot(self, records: list[dict]) -> None:
        """Write the public file; a record's ``stars`` goes to the private ratings instead (the file carries none)."""
        self.reference_ratings.update({record["key"]: record["stars"] for record in records if "stars" in record})
        records = [{name: value for name, value in record.items() if name != "stars"} for record in records]
        self.references = records
        target = self.work / "site" / SNAPSHOT_KEY
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"generatedAt": f"{AS_OF.isoformat()}T12:00:00.000Z", "corpus": "c", "fields": [], "references": records}), encoding="utf-8")

    def rate(self, slug: str, stars: int | None) -> None:
        self.stars[slug] = stars
        if stars is None:
            self.stars.pop(slug)
        self.context.source.star_store.record({lineage_of(slug): stars or 0})

    # ------------------------------------------------------------------ projection

    def settings(self) -> dict:
        urls: dict = {"style": "directory", "sections": {"articles": {"base": "articles", "label": "Articles"}, "posts": {"base": "posts", "label": "Posts"},
                                                          "wiki": {"base": "wiki", "label": "Wiki", "listEmpty": True}}}
        if self.address == "id":
            urls["storyAddress"] = "id"
        found = {
            "site": {"name": "Machines on Machines", "description": "Machines writing about machines.", "productionUrl": ORIGIN, "language": "en"},
            "urls": urls,
            "listings": {"types": ["article", "post"], "pageSize": 20},
            "sitemap": {"style": "index"},
            "environment": {"guard": False},
            "agents": {"markdown": True, "llmsTxt": True, "llmsFull": True},
            "pages": [{"id": "listing", "path": "listing", "title": "Listing", "description": "Every Story.", "source": "pages/listing.md"}],
        }
        if self.home_page:
            found["homePage"] = {"references": {"corpus": "knowledge-corpus-example", "defaultCount": 6}}
        if self.floor is not None:
            found["quality"] = {"floorStars": self.floor}
        if self.spanish:
            found["seo"] = {"defaultImage": "/assets/share/default.png", "defaultImageAlt": "Machines on Machines, in white capitals on navy."}
        if self.hook:
            found["hooks"] = "hooks.py"
        return found

    def build(self) -> None:
        static = self.work / "web"
        (static / "strings").mkdir(parents=True, exist_ok=True)
        (static / "css").mkdir(exist_ok=True)
        (static / "css" / "site-theme.css").write_text("/* theme */\n", encoding="utf-8")
        (static / "pages").mkdir(exist_ok=True)
        (static / "pages" / "listing.md").write_text('::band{size="bare"}\n::include{kind="listing" types="article,post" count="40"}\n', encoding="utf-8")
        (static / "projection.json").write_text(json.dumps(self.settings()), encoding="utf-8")
        if self.hook:
            (static / "hooks.py").write_text(self.hook, encoding="utf-8")
        for tag, strings in STRINGS.items():
            if tag == "en" or self.spanish:
                (static / "strings" / f"{tag}.json").write_text(json.dumps(strings, ensure_ascii=False), encoding="utf-8")
        if self.spanish:
            self.client.tables.setdefault("EditorialCheckSettings", {})["settings"] = {"id": "settings", "settings": json.dumps({"languages": LANGUAGES})}
        projector = StandardMarkusProjector.from_static_directory(static, environ={})
        projector.clock = lambda: AS_OF
        attach_ratings(projector, lambda key: self.store.get(key), self.reference_ratings)
        source = PublishedContentSource(self.client)
        source.star_store = MemoryStarStore()
        source.star_store.record({lineage_of(slug): stars or 0 for slug, stars in self.stars.items()})
        self.context = ProjectionContext(source=source, projector=projector, writer=self.store)

    def project(self):
        if self.context is None:
            self.build()
        self.store.operations.clear()
        report = project_all(self.context)
        assert report.ok, report.errors
        return report

    def reproject(self):
        """Project again from the stored ratings (a changed rating is :meth:`rate`, then this)."""
        return self.project()

    def text(self, key: str) -> str:
        return (self.work / "site" / key).read_text(encoding="utf-8")

    def exists(self, key: str) -> bool:
        return (self.work / "site" / key).is_file()

    def files(self) -> dict[str, bytes]:
        root = self.work / "site"
        return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}

    def page(self, key: str = PAGE_KEY) -> str:
        return self.text(key)

    def digests(self) -> dict[str, str]:
        return {key: hashlib.sha256(body).hexdigest() for key, body in self.files().items()}


# ------------------------------------------------------------------ readers of the markup

LINK = re.compile(r'<h2 class="markus-card-title"><a href="([^"]+)">')
SLOT = re.compile(r'<div class="papyrus-slot" data-tier="([a-z]+)">(<article.*?</article>)', re.S)
REFERENCE_KEY = re.compile(r'data-key="([^"]+)"')


def _balanced(page: str, start: int) -> str:
    """The ``<section>`` that opens at ``start``, through its own closing tag (sections nest)."""
    depth = 0
    for tag in re.finditer(r"<(/?)section\b", page[start:]):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return page[start:start + tag.end() + page[start + tag.end():].index(">") + 1]
    raise AssertionError("an unbalanced section")


def index_of(page: str) -> str:
    """The Concept index of a page: its wrapper, through its closing tag."""
    return _balanced(page, page.index('<section class="papyrus-concept-index"'))


def section_of(page: str, name: str) -> str | None:
    index = index_of(page)
    start = index.find(f'<section class="papyrus-concept-{name}"')
    return _balanced(index, start) if start >= 0 else None


def story_slugs(markup: str) -> list[str]:
    return [href.rstrip("/").rsplit("/", 1)[-1] for href in LINK.findall(markup)]


def story_hrefs(markup: str) -> list[str]:
    return LINK.findall(markup)


def story_tiers(markup: str) -> list[tuple[str, str]]:
    return [(tier, LINK.search(card).group(1).rstrip("/").rsplit("/", 1)[-1]) for tier, card in SLOT.findall(markup)]


def reference_tiers(markup: str) -> list[tuple[str, str]]:
    return [(tier, REFERENCE_KEY.search(card).group(1)) for tier, card in SLOT.findall(markup)]


def front_columns(markup: str) -> dict[str, list]:
    """``{"main": [(tier, slug)], "rail": [...]}`` of a section drawn as a newspaper front (a block with nothing featured has no main column: everything is the grid)."""
    if '<div class="papyrus-front-main">' not in markup:
        return {"main": [], "rail": story_tiers(markup)}
    main, rest = markup.split('<div class="papyrus-front-main">', 1)[1].split('<div class="papyrus-front-rail">', 1)
    return {"main": story_tiers(main), "rail": story_tiers(rest)}
