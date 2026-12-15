"""A Story addressed by a stable id (features_backend/site/story-id-addresses.feature).

A synthetic site in a temporary directory: the in-memory fake CMS, the standard projector built from a written projection.json and interface strings,
and a recording store. Nothing reaches AWS and no model runs."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import threading
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.item_language import localization_lineage_id  # noqa: E402
from papyrus_content.story_address import SiteAddresses  # noqa: E402
from papyrus_content.projection.deploy_render import deploy_render  # noqa: E402
from papyrus_content.projection.engine import DeletionGuard, DeletionRefused, ProjectionContext, project, project_all  # noqa: E402
from papyrus_content.projection.item_state import read_item_state  # noqa: E402
from papyrus_content.projection.source import PublishedContentSource  # noqa: E402
from papyrus_content.projection.standard.projector import StandardMarkusProjector  # noqa: E402
from papyrus_content import public_id_claims  # noqa: E402
from papyrus_content.publishing import ItemFields, PublishError, project_item_to_published, publish_item, save_item  # noqa: E402
from papyrus_content.story_public_id import PublicIdError, public_id_for  # noqa: E402
from fake_client import FakeAuthoringClient  # noqa: E402
from projection_fixtures import RecordingWriter  # noqa: E402

ORIGIN = "https://machines.example.test"
STRINGS = {
    "en": {"language.name": "English", "switcherLabel": "Language", "skipToMain": "Skip to main content"},
    "es-419": {"language.name": "Español", "site.name": "Máquinas Sobre Máquinas", "seo.defaultImage": "/assets/share/default-es.png", "seo.defaultImageAlt": "Máquinas, en mayúsculas blancas sobre azul marino.", "switcherLabel": "Idioma", "skipToMain": "Saltar al contenido principal", "home.label": "Inicio", "listing.pageSuffix": " — página {page}",
               "site.description": "Máquinas que escriben sobre máquinas.", "section.articles.label": "Artículos", "section.type:article.label": "Artículos",
               "translation.label": "Traducido por IA del {original}", "translation.original": "original en inglés",
               "listing.untranslated": "Todavía no hay traducciones aquí. Lee el {original}.", "listing.untranslatedOriginal": "índice en inglés",
               "notFound.title": "Página no encontrada", "notFound.heading": "Página no encontrada", "notFound.text": "Esa página no está aquí.", "notFound.back": "Volver al inicio"},
}
LANGUAGES = {"primary": "en", "enabled": ["en", "es-419"], "prefixes": {"es-419": "es"}, "public": ["en", "es-419"]}
NOW = "2026-11-13T00:00:00Z"


def public_id(lineage: str) -> str:
    """The id the specification promises: the first eight hex characters of the SHA-256 of the language group's text."""
    return hashlib.sha256(lineage.encode("utf-8")).hexdigest()[:8]


class IdSite:
    def __init__(self, work: Path, address: str | None) -> None:
        self.work = work
        self.address = address
        self.client = FakeAuthoringClient()
        self.store = RecordingWriter(work / "site")
        self.extra_pages: list[dict] = []
        self.context: ProjectionContext | None = None
        self.guard: DeletionGuard | None = None
        self.versions: dict[str, int] = {}
        self.draft_previews: bool | None = None   # urls.draftPreviews when a scenario sets it (draft-previews.feature)

    def build(self, address: str | None = "unchanged") -> None:
        """Write the site's settings and make a projector from them; the stores and the CMS stay as they are."""
        if address != "unchanged":
            self.address = address
        static = self.work / "web"
        (static / "strings").mkdir(parents=True, exist_ok=True)
        urls: dict = {"style": "directory", "types": {"article": {"base": "articles", "label": "Articles"}}}
        if self.address is not None:
            urls["storyAddress"] = self.address
        if self.draft_previews is not None:
            urls["draftPreviews"] = self.draft_previews
        self.urls = urls   # what the deploy hands the functions as SITE_URLS_JSON
        projection = {
            "site": {"name": "Machines on Machines", "description": "Machines writing about machines.", "productionUrl": ORIGIN, "language": "en"},
            "urls": urls,
            "sitemap": {"style": "index"},
            "environment": {"guard": False},
            "seo": {"defaultImage": "/assets/share/default.png", "defaultImageAlt": "Machines on Machines, in white capitals on navy."},
        }
        if self.extra_pages:
            projection["pages"] = self.extra_pages
        (static / "projection.json").write_text(json.dumps(projection), encoding="utf-8")
        for tag, strings in STRINGS.items():
            (static / "strings" / f"{tag}.json").write_text(json.dumps(strings, ensure_ascii=False), encoding="utf-8")
        self.client.tables.setdefault("EditorialCheckSettings", {})["settings"] = {"id": "settings", "settings": json.dumps({"languages": LANGUAGES})}
        projector = StandardMarkusProjector.from_static_directory(static, environ={})
        self.context = ProjectionContext(
            source=PublishedContentSource(self.client), projector=projector, writer=self.store, deletion_guard=self.guard
        )

    def publish(self, item_id: str, *, lineage: str, slug: str, title: str, language: str = "en", group: str | None = None, aliases=(), pinned: str | None = None, body: str | None = None) -> None:
        self.versions[lineage] = self.versions.get(lineage, 0) + 1
        metadata = {"frontMatterYaml": f"title: {json.dumps(title)}\ndate: '2026-11-01'\ndescription: {json.dumps(title)}\n"}
        if pinned:
            metadata["publicId"] = pinned
        item = {"id": item_id, "lineageId": lineage, "type": "article", "slug": slug, "section": None, "title": title, "status": "published", "aliases": list(aliases),
                "language": language, "languageGroupId": group or lineage, "contentHash": f"{slug}-{language}-{self.versions[lineage]}",
                "metadata": metadata, "bodyMarkus": f"{title}.\n" if body is None else body}
        self.client.tables.setdefault("Item", {})[item_id] = item
        # As publish_item does: the claim's frozen pre-switch pages ride on the published row (public_id_claims.LEGACY_PATHS_KEY).
        claim = self.client.tables.get("PublicIdClaim", {}).get(public_id_for(group or lineage, pinned))
        published, _media = project_item_to_published(item, [], published_at=NOW, version_published_at=NOW, version_published_by="t", version_number=self.versions[lineage],
                                                      legacy_paths=public_id_claims.legacy_paths_of(claim))
        self.client.tables.setdefault("PublishedItem", {})[published["id"]] = published

    def project(self, item_id: str):
        report = project(self.context, item_id)
        assert report.ok, report.errors
        return report

    def text(self, key: str) -> str:
        return (self.work / "site" / key).read_text(encoding="utf-8")

    def exists(self, key: str) -> bool:
        return (self.work / "site" / key).is_file()

    def keys(self) -> list[str]:
        root = self.work / "site"
        return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def _site(context) -> IdSite:
    return context.id_site


def _start(context, address: str | None) -> None:
    work = tempfile.TemporaryDirectory()
    context.add_cleanup(work.cleanup)
    context.id_site = IdSite(Path(work.name), address)
    context.refusal = None


def _attempt(context, action) -> None:
    context.refusal = None
    context.operations_before = len(_site(context).store.operations)
    try:
        action()
    except (PublicIdError, ValueError, DeletionRefused, PublishError) as refusal:
        context.refusal = refusal


def _built(context) -> IdSite:
    site = _site(context)
    if site.context is None:
        site.build()
    return site


@given("a site that writes in English and Latin American Spanish, whose Stories are addressed by id")
def step_id_site(context):
    _start(context, "id")


@given("a site that writes in English and Latin American Spanish, whose Stories are addressed by slug")
def step_slug_site(context):
    _start(context, "slug")


@given("a site that writes in English and Latin American Spanish and does not say how its Stories are addressed")
def step_unsaid_site(context):
    _start(context, None)


@given('the English article "{slug}" is published')
@when('the English article "{slug}" is published')
def step_english(context, slug):
    site = _built(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}")
    site.project(f"{slug}-v1")


@when('the folder of content with the article "{path}" titled "{title}" is projected')
def step_folder(context, path, title):
    from papyrus_content.projection.directory_source import DirectoryContentSource

    site = _built(context)
    target = site.work / "content" / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"---\ntype: article\ntitle: {title}\ndate: 2026-11-01\n---\n\n{title}.\n", encoding="utf-8")
    report = project_all(ProjectionContext(source=DirectoryContentSource(site.work / "content"), projector=site.context.projector, writer=site.store))
    assert report.ok, report.errors


@given('the English article "{slug}" is published with the alias "{alias}"')
def step_english_alias(context, slug, alias):
    site = _built(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}", aliases=[alias])
    site.project(f"{slug}-v1")


@given('the English article "{slug}" is published with its public id pinned to "{pinned}"')
def step_english_pinned(context, slug, pinned):
    site = _built(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}", pinned=pinned)
    site.project(f"{slug}-v1")


@when('an attempt is made to publish the English article "{slug}" as a plain Story')
def step_attempt_english(context, slug):
    site = _built(context)

    def publish():
        site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}")
        site.project(f"{slug}-v1")

    _attempt(context, publish)


@when('an attempt is made to publish the English article "{slug}" with its public id pinned to "{pinned}"')
def step_attempt_pinned(context, slug, pinned):
    site = _built(context)

    def publish():
        site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}", pinned=pinned)
        site.project(f"{slug}-v1")

    _attempt(context, publish)


@given('the English articles "{first}" to "{last}" are published')
def step_many(context, first, last):
    site = _built(context)
    low, high = int(first.rsplit("-", 1)[1]), int(last.rsplit("-", 1)[1])
    for number in range(low, high + 1):
        slug = f"story-{number:02d}"
        site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}")
        site.project(f"{slug}-v1")


@given('its Spanish edition "{slug}" is published')
def step_spanish(context, slug):
    site = _built(context)
    lineage = localization_lineage_id("the-sound", "es-419")
    site.publish(f"{lineage}-v1", lineage=lineage, slug=slug, title=f"Sobre {slug}", language="es-419", group="the-sound")
    site.project(f"{lineage}-v1")


@when('its Spanish edition "{slug}" is published again')
def step_spanish_again(context, slug):
    step_spanish(context, slug)


@given('the English article "{slug}" is renamed to "{new_slug}"')
@when('the English article "{slug}" is published again with the slug "{new_slug}"')
def step_rename(context, slug, new_slug):
    site = _built(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=new_slug, title=f"About {new_slug}")
    context.last_report = site.project(f"{slug}-v1")


@when('the site now addresses its Stories by "{address}"')
def step_switch(context, address):
    site = _site(context)
    site.guard = DeletionGuard()
    site.build(address)
    context.state_before_switch = {}
    _attempt(context, lambda: setattr(context, "deploy", deploy_render(site.context)))


@when('the site is deployed with the address setting "{address}"')
def step_bad_setting(context, address):
    site = _site(context)
    _attempt(context, lambda: site.build(address))


@given('the site has an authored page at "{path}"')
def step_authored_page(context, path):
    site = _site(context)
    static = site.work / "web" / "pages"
    static.mkdir(parents=True, exist_ok=True)
    (static / "extra.md").write_text("Nothing to see here.\n", encoding="utf-8")
    site.extra_pages.append({"id": "extra", "path": path, "title": "Extra", "description": "An authored page.", "source": "pages/extra.md"})
    site.work.joinpath("web").mkdir(exist_ok=True)


@when("the site is projected with its authored page")
def step_project_site(context):
    site = _site(context)
    site.build()
    _attempt(context, lambda: project_all(site.context))


# ------------------------------------------------------------------ publishing


def _fields(slug: str, pinned: str | None) -> ItemFields:
    return ItemFields(type="article", slug=slug, section=None, front_matter_yaml=f"title: {slug}\ndate: '2026-11-01'\n", body_markus=f"{slug}.\n", aliases=[],
                      id=f"draft-{slug}", metadata={"publicId": pinned} if pinned else None)


@when('an editor publishes the article "{slug}" pinning its public id to "{pinned}"')
def step_editor_publishes(context, slug, pinned):
    site = _site(context)

    def publish():
        save_item(site.client, _fields(slug, pinned), actor="editor", now=NOW)
        publish_item(site.client, f"draft-{slug}", actor="editor", now=NOW)

    _attempt(context, publish)


@given('the English article "{slug}" is published through the publish entry point')
def step_english_through_publish(context, slug):
    site = _site(context)
    save_item(site.client, ItemFields(type="article", slug=slug, section=None, front_matter_yaml=f"title: {slug}\ndate: '2026-11-01'\n", body_markus=f"{slug}.\n",
                                      aliases=[], id=slug), actor="editor", now=NOW)
    publish_item(site.client, slug, actor="editor", now=NOW)


@when('an editor publishes the article "{slug}" again pinning its public id to "{pinned}"')
def step_editor_republishes(context, slug, pinned):
    site = _site(context)

    def publish():
        save_item(site.client, _fields(slug, pinned), actor="editor", now=NOW)
        publish_item(site.client, f"draft-{slug}", actor="editor", now=NOW)

    _attempt(context, publish)


@then("the id publish succeeded")
def step_publish_succeeded(context):
    assert context.refusal is None, repr(context.refusal)


@then('the id "{free}" is free and the id "{taken}" belongs to the article "{slug}"')
def step_ids_moved(context, free, taken, slug):
    claims = _site(context).client.tables.get("PublicIdClaim", {})
    assert free not in claims, claims
    assert claims[taken]["languageGroupId"] == f"draft-{slug}", claims


@when('two editors create the articles "{first}" and "{second}" pinning the public id "{pinned}" at the same moment')
def step_race(context, first, second, pinned):
    site = _site(context)
    client = site.client
    start = threading.Barrier(2, timeout=10)
    lock = threading.Lock()
    original = client.create_record_if_absent

    def at_the_same_moment(model_name, payload):
        if model_name == "PublicIdClaim":
            start.wait()   # both writers are at the conditional create before either performs it
        with lock:
            return original(model_name, payload)

    context.race = {}

    def create(slug):
        try:
            save_item(client, _fields(slug, pinned), actor="editor", now=NOW)
            context.race[slug] = None
        except PublishError as refusal:
            context.race[slug] = refusal.code

    with mock.patch.object(client, "create_record_if_absent", at_the_same_moment):
        workers = [threading.Thread(target=create, args=(slug,)) for slug in (first, second)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=20)


@then("exactly one of the two is created and the other is refused as public-id-taken")
def step_race_outcome(context):
    outcomes = sorted(str(code) for code in context.race.values())
    assert outcomes == ["None", "public-id-taken"], context.race
    assert len(_site(context).client.tables.get("PublicIdClaim", {})) == 1
    refused = next(slug for slug, code in context.race.items() if code)
    assert f"draft-{refused}" not in _site(context).client.tables.get("Item", {}), "a refused creation wrote no Story"


# ------------------------------------------------------------------ claimed at creation

@when('an editor creates the draft article "{slug}"')
def step_create_draft(context, slug):
    site = _site(context)
    context.created = save_item(site.client, _fields(slug, None), actor="editor", now=NOW)


@when('another Story already holds the id the draft article "{slug}" would compute')
def step_id_taken_before_creation(context, slug):
    public_id_claims.claim_public_id(_site(context).client, public_id(f"draft-{slug}"), "someone-else", lineage_id="someone-else")


@then('the id the draft article "{slug}" computes belongs to it before it is published')
def step_claimed_before_publish(context, slug):
    client = _site(context).client
    claim = client.tables.get("PublicIdClaim", {}).get(public_id(f"draft-{slug}"))
    assert claim and claim["languageGroupId"] == f"draft-{slug}", client.tables.get("PublicIdClaim")
    assert f"draft-{slug}" not in client.tables.get("PublishedItem", {}) and not client.tables.get("PublishedItem"), "nothing was published"


@then('the draft article "{slug}" pins a different id of its own, which belongs to it')
def step_fresh_id(context, slug):
    client = _site(context).client
    row = client.tables["Item"][f"draft-{slug}"]
    pinned = json.loads(row["metadata"]).get("publicId")
    assert pinned and re.fullmatch(r"[0-9a-f]{8}", pinned) and pinned != public_id(f"draft-{slug}"), row["metadata"]
    assert client.tables["PublicIdClaim"][pinned]["languageGroupId"] == f"draft-{slug}"
    assert client.tables["PublicIdClaim"][public_id(f"draft-{slug}")]["languageGroupId"] == "someone-else", "the other Story keeps its id"


@given('the draft article "{slug}" was created before claims existed')
def step_unclaimed_draft(context, slug):
    site = _built(context)
    site.client.tables.setdefault("Item", {})[f"{slug}-v1"] = {
        "id": f"{slug}-v1", "lineageId": slug, "type": "article", "stage": "reporting", "headStageKey": "reporting", "versionState": "current",
        "status": "draft", "slug": slug, "metadata": "{}"}


@then('the id the draft article "{slug}" computes belongs to it')
def step_backfilled_draft(context, slug):
    claim = _site(context).client.tables.get("PublicIdClaim", {}).get(public_id(slug))
    assert claim and claim["languageGroupId"] == slug, _site(context).client.tables.get("PublicIdClaim")


@given('the English articles "{first}" and "{second}" are published holding the same pinned id "{pinned}" with no claims')
def step_clashing_rows(context, first, second, pinned):
    site = _built(context)
    for slug in (first, second):
        site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}", pinned=pinned)


@given('the English article "{slug}" is published with no claim')
def step_row_without_claim(context, slug):
    _built(context).publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}")


@when("the public id claims backfill runs")
def step_backfill(context):
    client = _site(context).client
    out = StringIO()
    context.backfill_status = 0
    with mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(client, None)), \
            mock.patch("papyrus_content.operator_errors.require_operator_lane"), redirect_stdout(out):
        try:
            public_id_claims.backfill_public_id_claims([])
        except SystemExit as stop:
            context.backfill_status = int(stop.code or 0)
    context.backfill_out = out.getvalue()


@then('it claimed {claimed:d} ids, reported {clashes:d} clash naming "{pinned}", and exited with status {status:d}')
def step_backfill_outcome(context, claimed, clashes, pinned, status):
    summary = context.backfill_out.splitlines()[0]
    assert f"{claimed} claimed" in summary and f"{clashes} clashes" in summary, context.backfill_out
    assert any(line.split("\t")[1:3] == ["clash", pinned] for line in context.backfill_out.splitlines()), context.backfill_out
    assert context.backfill_status == status, (context.backfill_status, context.backfill_out)


# ------------------------------------------------------------------ what is stored


@then('the id site stores the page "{key}"')
def step_stores(context, key):
    assert _site(context).exists(key), f"{key} is not stored; the store has {_site(context).keys()}"


@then('the id site no longer stores the page "{key}"')
def step_no_longer_stores(context, key):
    assert not _site(context).exists(key), f"{key} is still stored"


@then('the id site stores the pages "{first}" and "{second}"')
def step_stores_two(context, first, second):
    for key in (first, second):
        assert _site(context).exists(key), f"{key} is not stored; the store has {_site(context).keys()}"


@then('no stored page of the article "{slug}" has its slug in its key')
def step_no_slug_key(context, slug):
    found = [key for key in _site(context).keys() if f"/{slug}/" in key or key.endswith(f"/{slug}.html")]
    assert not found, found


@then('the id site page "{key}" is canonical to "{path}"')
def step_canonical(context, key, path):
    html = _site(context).text(key)
    canonical = re.search(r'<link rel="canonical" href="([^"]+)">', html).group(1)
    assert canonical == ORIGIN + path, canonical


@then('the id site page "{key}" lists hreflang "{tag}" at "{path}"')
def step_hreflang(context, key, tag, path):
    html = _site(context).text(key)
    found = dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', html))
    assert found.get(tag) == ORIGIN + path, found


@then('an id site sitemap lists "{path}"')
def step_sitemap_lists(context, path):
    site = _site(context)
    locations = [loc for key in site.keys() if key.endswith(".xml") and "sitemap" in key for loc in re.findall(r"<loc>([^<]+)</loc>", site.text(key))]
    assert ORIGIN + path in locations, locations


@then('the id site llms.txt links to "{path}"')
def step_llms_links(context, path):
    assert f"]({ORIGIN}{path})" in _site(context).text("llms.txt"), _site(context).text("llms.txt")


@then('the id site RSS feed links to "{path}"')
def step_rss_links(context, path):
    assert f"<link>{ORIGIN}{path}</link>" in _site(context).text("feed.xml"), _site(context).text("feed.xml")


@then('no id site sitemap lists "{path}"')
def step_sitemap_omits(context, path):
    site = _site(context)
    locations = [loc for key in site.keys() if key.endswith(".xml") and "sitemap" in key for loc in re.findall(r"<loc>([^<]+)</loc>", site.text(key))]
    assert ORIGIN + path not in locations, path


@then('the id site page "{key}" links to "{path}"')
def step_links_to(context, key, path):
    assert f'href="{path}"' in _site(context).text(key), path


@then('the id site page "{key}" does not link to "{path}"')
def step_does_not_link(context, key, path):
    assert f'href="{path}"' not in _site(context).text(key), path


def _candidate_keys(path: str) -> list[str]:
    """The object keys the store could answer a request path with: the page itself, its directory index or its file."""
    bare = path.strip("/")
    if path.endswith("/"):
        return [f"{bare}/index.html", f"{bare}/index.md"]
    return [bare, f"{bare}.html", f"{bare}/index.html", f"{bare}/index.md"]


@then('the old address "{path}" is not found')
def step_old_not_found(context, path):
    site = _site(context)
    assert site.keys(), "the store is empty, so the check proves nothing"
    found = [key for key in _candidate_keys(path) if site.exists(key)]
    assert not found, f"{path} would be answered by {found}"


@then('the new address "{path}" is served by the page "{key}"')
def step_new_served(context, path, key):
    site = _site(context)
    assert site.exists(key), site.keys()
    assert path.strip("/").split("/")[:2] == key.split("/")[:2], (path, key)


@then("no key other than pages and state was written")
def step_only_pages_and_state(context):
    from papyrus_content.projection.writers import STATE_PREFIX

    site = _site(context)
    written = {key for _kind, key in site.store.operations}
    listed = {entry.key for entry in site.store.list("")}
    assert written and listed, "the store saw no write, so the check proves nothing"
    # a page is a file the site serves (html, markdown, xml, feed, json, css, text); everything else must be under the state prefix
    served = (".html", ".md", ".xml", ".json", ".css", ".txt", ".js", ".png", ".svg", ".ico", ".webmanifest")
    other = sorted(key for key in written | listed if not key.startswith(STATE_PREFIX) and not key.endswith(served))
    assert not other, other
    assert not [key for key in written | listed if "redirect" in key.lower()], sorted(written | listed)


# ------------------------------------------------------------------ refusals and the report


@then("the id projection is refused naming both Stories and the public id")
def step_refused_naming(context):
    assert isinstance(context.refusal, PublicIdError), repr(context.refusal)
    message = str(context.refusal)
    for needle in ("the-sound", "the-other", "8100ac59", "metadata.publicId"):
        assert needle in message, message


@then("the id projection is refused saying the id is also a slug")
def step_refused_slug(context):
    assert isinstance(context.refusal, PublicIdError) and "also the slug" in str(context.refusal), repr(context.refusal)


@then('the id projection is refused naming the page "{key}"')
def step_refused_page(context, key):
    assert isinstance(context.refusal, ValueError) and key in str(context.refusal), repr(context.refusal)


@then("the refused id projection wrote no page")
def step_nothing_written(context):
    site = _site(context)
    assert not [op for op in site.store.operations[context.operations_before:] if op[0] in ("put", "delete")], site.store.operations[context.operations_before:]


@then('the settings are refused saying urls.storyAddress is "slug" or "id"')
def step_bad_value(context):
    message = str(context.refusal)
    assert "urls.storyAddress" in message and "slug" in message and "id" in message, message


@then("the id publish is refused as {code}")
def step_publish_refused(context, code):
    assert isinstance(context.refusal, PublishError) and context.refusal.code == code, repr(context.refusal)


@then("the deploy render report has no redirect or legacy-source key")
def step_report_keys(context):
    report = context.deploy.to_dict()
    assert report, "the deploy render report is empty, so the check proves nothing"
    found = [key for key in report if "redirect" in key.lower() or "legacy" in key.lower()]
    assert not found, found


@then("the edit wrote only pages and state and deleted no page")
def step_edit_wrote_nothing(context):
    report = context.last_report
    assert report.deleted == [], report.deleted
    assert report.written, "the edit wrote nothing, so the check proves nothing"
    assert not [key for key in report.to_dict() if "redirect" in key.lower()], report.to_dict()


@then('the stored state of "{item_id}" remembers no former page')
def step_no_former(context, item_id):
    state = read_item_state(_site(context).store, item_id)
    assert state.former_page_keys == (), state.former_page_keys


@then("every stored page of the site is the same as for a site that names no address")
def step_same_as_unsaid(context):
    site = _site(context)
    work = tempfile.TemporaryDirectory()
    context.add_cleanup(work.cleanup)
    project_all(site.context)
    other = IdSite(Path(work.name), None)
    other.build()
    for item_id in ("the-sound-v1", "the-other-v1"):
        row = site.client.tables["Item"][item_id]
        other.publish(item_id, lineage=row["lineageId"], slug=row["slug"], title=row["title"])
    project_all(other.context)
    mine = {key: site.text(key) for key in site.keys()}
    theirs = {key: other.text(key) for key in other.keys()}
    assert mine == theirs and mine, sorted(set(mine) ^ set(theirs))


# ------------------------------------------------------------------ every link to a Story names its current slug (features_backend/site/story-id-links.feature)


def _published_row(context, slug: str) -> dict:
    from papyrus_content.publishing import published_item_id_for

    return _site(context).client.tables["PublishedItem"][published_item_id_for(slug)]


def _body_with_link(path: str) -> str:
    return f"Read [the sound]({path}) first.\n"


@given('the English article "{slug}" is published with a body link to "{path}"')
@when('the English article "{slug}" is published again with a body link to "{path}"')
def step_english_with_link(context, slug, path):
    site = _built(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=f"About {slug}", body=_body_with_link(path))
    context.last_report = site.project(f"{slug}-v1")


@given('its Spanish edition of "{group}" is published with a body link to "{path}"')
@when('its Spanish edition of "{group}" is published again with a body link to "{path}"')
def step_spanish_with_link(context, group, path):
    site = _built(context)
    lineage = localization_lineage_id(group, "es-419")
    site.publish(f"{lineage}-v1", lineage=lineage, slug="la-guia", title="Sobre la guia", language="es-419", group=group, body=_body_with_link(path))
    site.project(f"{lineage}-v1")


@then('the stored text of the article "{slug}" still has the link "{path}"')
def step_text_unchanged(context, slug, path):
    assert f"]({path})" in _site(context).client.tables["Item"][f"{slug}-v1"]["bodyMarkus"]
    assert f"]({path})" in _published_row(context, slug)["bodyMarkus"]


@then('the Concept page link of the article "{slug}" is "{path}"')
def step_concept_link(context, slug, path):
    from papyrus_content.knowledge_snapshot.commands import url_resolver
    from papyrus_content.projection.source import summary_from_row

    found = url_resolver(_site(context).context.projector)(summary_from_row(_published_row(context, slug)))
    assert found == path, found


@then('the reader feed names the article "{slug}" at "{path}"')
def step_reader_feed(context, slug, path):
    from papyrus_content.reader_steering.task import published_entries

    site = _site(context)
    found = [entry["url"] for entry in published_entries(site.client, site.context.projector) if entry["subject"] == slug]
    assert found == [path], found


@then('the home page thread anchor of the article "{slug}" is "{path}"')
def step_thread_anchor(context, slug, path):
    from papyrus_content.home_page.task import story_anchor_resolver

    site = _site(context)
    found = story_anchor_resolver(site.client, site.context.projector)(slug)
    assert found is not None and found["url"] == path, found


@then('the address reported for the article "{slug}" is "{url}"')
def step_reported_address(context, slug, url):
    from papyrus_content.projection.runtime import public_item_url

    site = _site(context)
    found = public_item_url({"PAPYRUS_SITE_PUBLIC_URL": ORIGIN}, list(context.last_report.item_paths), site.context.projector)
    assert found == url, found


# the newsletter roundup and the X announcement take the address from the site's URL settings, as the functions do; the sitemap only serves the link guard


def _sitemap_reader(context):
    from urllib.parse import urlsplit

    site = _site(context)

    def read(url: str) -> str:
        key = urlsplit(url).path.lstrip("/")
        return site.text("sitemap-0.xml" if key == "sitemap.xml" and not site.exists(key) else key)   # an item's projection writes the sitemap of its pages, the index is written with the whole site

    return read


def _fresh_sitemap_cache() -> None:
    from papyrus_content.announcements import public_paths

    public_paths._cache.clear()


@when("the roundup is drafted from the site's URL settings")
def step_roundup(context):
    from types import SimpleNamespace

    from papyrus_content.newsletter.roundup import draft_body
    from papyrus_content.newsletter.selection import Candidate, Selection

    settings = SimpleNamespace(site_origin=ORIGIN, floor_stars=None, addresses=SiteAddresses.from_urls(_site(context).urls))
    rows = [_published_row(context, slug) for slug in ("the-sound",)]
    selection = Selection(included={None: [Candidate(row, 0, 0.0, 0.0) for row in rows]}, left_out=[])
    context.roundup = draft_body(settings, selection)


@then('the roundup links the article "{slug}" to "{url}"')
def step_roundup_links(context, slug, url):
    assert f"]({url})" in context.roundup, context.roundup


def _announce(context, slug: str, path: str) -> None:
    from papyrus_content.announcements.post import tagged_link
    from papyrus_content.announcements.records import ANNOUNCEMENT_KIND, ANNOUNCES

    site = _site(context)
    site.client.tables.setdefault("SemanticRelation", {})["announces-1"] = {
        "id": "announces-1", "subjectStateKey": f"{ANNOUNCEMENT_KIND}#ann-1#current", "predicate": ANNOUNCES, "objectLineageId": slug}
    context.locked_text = f"Listen to how it sounds: {tagged_link(ORIGIN + path)}"


def _head_rows(context) -> None:
    """Every Item row is the head version of its Story, as the announcement reads it."""
    for row in _site(context).client.tables["Item"].values():
        row.update({"versionState": "current", "versionNumber": 1, "stage": "published"})


def _page_path_of(context, slug: str) -> str:
    from papyrus_content.projection.source import summary_from_row

    projector = _site(context).context.projector
    return projector.canonical_path(projector.item_page_paths(summary_from_row(_published_row(context, slug)))[0])


@given('the article "{slug}" is announced on X with the link to its page as it is now')
def step_announced(context, slug):
    _announce(context, slug, _page_path_of(context, slug))


@given('the article "{slug}" is announced on X with a link to the page of "{other}"')
def step_announced_other(context, slug, other):
    _announce(context, slug, _page_path_of(context, other))


class _Edge:
    """The site as the edge serves it: any slug after an id is the page of that id; each request is noted."""

    def __init__(self, site: IdSite) -> None:
        self.site = site
        self.requests: list[str] = []

    def page(self, url: str, _origin: str, _limit: int):
        from urllib.parse import urlsplit

        from papyrus_content.announcements.link_guard import Resource
        from papyrus_content.edge_routes import id_route

        self.requests.append(url.split("?", 1)[0])
        routed = id_route(urlsplit(url).path)
        key = routed.lstrip("/") + "index.html"
        if not self.site.exists(key):
            return Resource(404, url, "text/html", b"")
        return Resource(200, url, "text/html; charset=utf-8", self.site.text(key).encode("utf-8"))

    def image(self, url: str, _origin: str, _limit: int):
        from papyrus_content.announcements.link_guard import Resource

        return Resource(200, url, "image/png", b"\x89PNG\r\n\x1a\n" + b"\0" * 32)


@when("the link guard checks the locked X post")
def step_guard_checks(context):
    import time

    from papyrus_content.announcements import public_paths
    from papyrus_content.announcements.eligibility import load_story
    from papyrus_content.announcements.link_guard import LinkGuardRejected, verify_delivery

    site = _site(context)
    _head_rows(context)
    read = _sitemap_reader(context)
    _fresh_sitemap_cache()
    public_paths._cache[ORIGIN] = (time.monotonic(), public_paths.sitemap_paths(ORIGIN, read))
    edge = _Edge(site)
    context.edge, context.guard_refusal, context.verified = edge, None, None
    try:
        context.verified = verify_delivery(site.client, {"announcementId": "ann-1"}, context.locked_text, site_origin=ORIGIN, addresses=SiteAddresses.from_urls(site.urls),
                                           fetch_page=edge.page, fetch_image=edge.image, fetch_sitemap=read, story_loader=load_story)
    except LinkGuardRejected as refusal:
        context.guard_refusal = refusal


@then("the link guard accepts the post")
def step_guard_accepts(context):
    assert context.guard_refusal is None, str(context.guard_refusal)
    assert context.verified is not None


@then('the link guard names the Story\'s canonical page "{url}"')
def step_guard_canonical(context, url):
    assert context.verified.canonical_url == url, context.verified.canonical_url


@then('the link guard read the page at "{url}" and no other')
def step_guard_read(context, url):
    assert context.edge.requests == [url], context.edge.requests


@then("the link guard refuses the post saying the URL is not the Story's canonical published URL")
def step_guard_refuses(context):
    assert context.guard_refusal is not None and "not the Story's canonical published URL" in str(context.guard_refusal), repr(context.guard_refusal)


# an editor's page path


def _refresh_service(context):
    from papyrus_content.page_refresh.service import RefreshService

    site = _built(context)
    return RefreshService(distribution_id=None, context=lambda: site.context, emit_metric=False)


@then('refreshing the path "{path}" purges the paths "{expected}"')
def step_refresh_paths(context, path, expected):
    result = _refresh_service(context).refresh_pages([path], dry_run=True)
    assert result["invalidation"]["paths"] == [item.strip() for item in expected.split(",")], result["invalidation"]["paths"]


@then('inspecting the path "{path}" finds the Story "{slug}"')
def step_inspect_path(context, path, slug):
    result = _refresh_service(context).inspect(path=path)
    assert result["verdictCode"] != "not-published", result["verdict"]
    assert result["target"]["storyLineageId"] == slug, result["target"]


@then('the stored page of the path "{path}" is "{key}"')
def step_key_for_path(context, path, key):
    found = _site(context).context.projector.policy.key_for_path(path)
    assert found == key, found

# ------------------------------------------------------------------ editable slugs, feed identities and the no-growth proof
# (features_backend/site/story-id-address-editable-slugs.feature)

import io  # noqa: E402
import os  # noqa: E402
from contextlib import redirect_stdout  # noqa: E402
from unittest import mock  # noqa: E402

from papyrus_content import story_commands  # noqa: E402
from papyrus_content.edge_routes import EdgeFlags, route  # noqa: E402


def _row(context, slug: str) -> dict:
    return _site(context).client.tables["Item"][f"{slug}-v1"]


def _remember_baseline(context) -> None:
    site = _site(context)
    context.operations_before = len(site.store.operations)


@when('an editor saves the published article "{slug}" in the console with the slug "{new_slug}" and republishes it')
def step_console_slug_change(context, slug, new_slug):
    site = _site(context)
    row = _row(context, slug)
    _remember_baseline(context)

    def save_and_republish():
        fields = ItemFields(type="article", slug=new_slug, section=None, front_matter_yaml=row["metadata"]["frontMatterYaml"], body_markus=row["bodyMarkus"],
                            aliases=list(row.get("aliases") or []), id=row["id"])
        save_item(site.client, fields, actor="editor", now=NOW)   # what the console's save runs for a Story saved in place
        publish_item(site.client, row["id"], actor="editor", now=NOW)
        context.last_report = site.project(row["id"])

    # The content-actions function finds the site's settings in PAPYRUS_SITE_STATIC_DIR, as the command line finds them in ./web.
    with mock.patch.dict(os.environ, {"PAPYRUS_SITE_STATIC_DIR": str(site.work / "web")}):
        _attempt(context, save_and_republish)


@when('the slug tool changes the slug of the published article "{slug}" to "{new_slug}" without --force')
def step_cli_slug_change(context, slug, new_slug):
    site = _site(context)
    row = _row(context, slug)
    _remember_baseline(context)
    context.projected_after_command = []

    def trigger(task):
        context.projected_after_command.append(task)
        context.last_report = site.project(row["id"])
        return {"ok": True, "ran": "projection", "via": "local"}

    output = io.StringIO()

    def run():
        with redirect_stdout(output):
            story_commands.stories_set_slug(["--story", row["lineageId"], "--slug", new_slug])

    environment = {"PAPYRUS_SITE_STATIC_DIR": str(site.work / "web")}
    with mock.patch.dict(os.environ, environment), \
            mock.patch.object(story_commands, "create_authoring_client", lambda *args, **kwargs: (site.client, {})), \
            mock.patch("papyrus_content.projection_trigger.projection_requested", lambda: True), \
            mock.patch("papyrus_content.projection_trigger.trigger_projection", trigger), \
            mock.patch("papyrus_content.projection_trigger.trigger_projection_as_user", lambda client, task: trigger(task)):
        _attempt(context, run)
    context.command_output = output.getvalue()


@then("the save was not refused")
def step_save_not_refused(context):
    assert context.refusal is None, repr(context.refusal)


@then("the save was refused as slug-locked")
def step_save_slug_locked(context):
    assert isinstance(context.refusal, PublishError) and context.refusal.code == "slug-locked", repr(context.refusal)


@then("the command printed no refusal and the Story was republished and its page projected again")
def step_command_ran(context):
    assert context.refusal is None, repr(context.refusal)
    assert "set-slug\tsaved" in context.command_output, context.command_output
    assert context.projected_after_command, "the command did not ask for the page to be projected"


@then("the command was refused saying it needs --force")
def step_command_needs_force(context):
    assert isinstance(context.refusal, ValueError) and "--force" in str(context.refusal), repr(context.refusal)


@then('the Story "{slug}" has the slug "{new_slug}" and no alias')
def step_has_slug_no_alias(context, slug, new_slug):
    site = _site(context)
    row = _row(context, slug)
    published = next(iter(site.client.tables["PublishedItem"].values()))
    assert row["slug"] == new_slug and not row.get("aliases"), (row["slug"], row.get("aliases"))
    assert published["slug"] == new_slug and not published.get("aliases"), (published["slug"], published.get("aliases"))


@then("the edit deleted no page")
def step_edit_deleted_no_page(context):
    site = _site(context)
    assert getattr(context.last_report, "deleted", []) == [], context.last_report.deleted
    assert not [op for op in site.store.operations[context.operations_before:] if op[0] == "delete"], site.store.operations[context.operations_before:]


@then('the Story "{slug}" still has the slug "{old}"')
def step_still_has_slug(context, slug, old):
    assert _row(context, slug)["slug"] == old, _row(context, slug)["slug"]


@then('the old slug\'s address "{path}" still serves "{served}"')
def step_edge_serves_old_slug(context, path, served):
    answer = route(path, rules=(), flags=EdgeFlags(story_address_id=True, directory_twins=True))
    assert (answer.status, answer.uri) == (None, served), answer


# ---- feeds

def _guided(text: str) -> str:
    return re.sub(r"ID-of-([a-z0-9-]+)", lambda found: public_id(found.group(1)), text)


def _feed_entry(context, feed: str, title: str) -> str:
    site = _site(context)
    body = site.text("feed.xml" if feed == "RSS" else "atom.xml")
    tag = "item" if feed == "RSS" else "entry"
    entries = [part.split(f"</{tag}>")[0] for part in body.split(f"<{tag}>")[1:]]
    found = [entry for entry in entries if f"<title>{title}</title>" in entry]
    assert len(found) == 1, (title, [re.search(r"<title>(.*?)</title>", entry).group(1) for entry in entries])
    return found[0]


@then('the RSS feed names "{title}" with the identity "{identity}" as a permalink')
def step_rss_permalink(context, title, identity):
    entry = _feed_entry(context, "RSS", title)
    assert f'<guid isPermaLink="true">{_guided(identity)}</guid>' in entry, entry


@then('the RSS feed names "{title}" with the identity "{identity}" not as a permalink')
def step_rss_not_permalink(context, title, identity):
    entry = _feed_entry(context, "RSS", title)
    assert f'<guid isPermaLink="false">{_guided(identity)}</guid>' in entry, entry


@then('the Atom feed names "{title}" with the identity "{identity}"')
def step_atom_identity(context, title, identity):
    entry = _feed_entry(context, "Atom", title)
    assert f"<id>{_guided(identity)}</id>" in entry, entry


@when("the whole site is rendered again")
def step_render_again(context):
    context.deploy = deploy_render(_site(context).context)


# ---- no growth: a slug edit deletes no page and adds no page

@given("the whole site is rendered and its pages counted")
def step_render_and_count(context):
    site = _site(context)
    deploy_render(site.context)
    context.keys_before = site.keys()
    context.operations_before_ten = len(site.store.operations)


@when('the English article "{slug}" is published again with the slugs "{first}" to "{last}" one after another')
def step_ten_edits(context, slug, first, last):
    site = _site(context)
    prefix, low = first.rsplit("-", 1)
    high = int(last.rsplit("-", 1)[1])
    context.edit_reports = []
    for number in range(int(low), high + 1):
        site.publish(f"{slug}-v1", lineage=slug, slug=f"{prefix}-{number}", title=f"About {prefix}-{number}")
        context.edit_reports.append(site.project(f"{slug}-v1"))


@then("the ten edits each projected the Story again")
def step_ten_edits_projected(context):
    assert len(context.edit_reports) == 10, len(context.edit_reports)


@then("every one of the ten edits deleted no page")
def step_ten_edits_deleted_nothing(context):
    assert all(report.deleted == [] for report in context.edit_reports), [report.deleted for report in context.edit_reports]
    assert not [op for op in _site(context).store.operations[context.operations_before_ten:] if op[0] == "delete"]


@then("the site stores the same pages as before")
def step_same_pages(context):
    assert _site(context).keys() == context.keys_before, sorted(set(_site(context).keys()) ^ set(context.keys_before))


# ------------------------------------------------------------------ pre-switch pages (Ryan, 2026-12-11)

@when("the pre-switch addresses are recorded")
def step_record_pre_switch(context):
    site = _site(context)
    context.pre_switch_refusal = None
    try:
        context.pre_switch = public_id_claims.run_record_pre_switch(site.client, site.context.projector, apply=True)
    except public_id_claims.PreSwitchRefused as refusal:
        context.pre_switch_refusal = refusal


@when("the public id claims are claimed and the pre-switch addresses are recorded")
def step_claim_and_record(context):
    report = public_id_claims.run_backfill(_site(context).client, apply=True)
    assert not report["clashes"], report
    step_record_pre_switch(context)
    assert context.pre_switch_refusal is None, context.pre_switch_refusal


@then("recording them is refused saying to run the claims backfill first")
def step_record_needs_claims(context):
    assert context.pre_switch_refusal is not None and "backfill-public-id-claims" in str(context.pre_switch_refusal), context.pre_switch_refusal
    assert not any(public_id_claims.legacy_paths_of(row) for row in _site(context).client.tables.get("PublicIdClaim", {}).values())


@then("recording them is refused saying the set is frozen")
def step_record_frozen(context):
    assert context.pre_switch_refusal is not None and "never grow" in str(context.pre_switch_refusal), context.pre_switch_refusal


@then('the claim of "{public_id}" records the old page "{key}" for "{tag}"')
def step_claim_records(context, public_id, key, tag):
    claim = _site(context).client.tables["PublicIdClaim"][public_id]
    assert public_id_claims.legacy_paths_of(claim).get(tag) == key, claim


@then('the old page "{old}" is the same page as "{key}"')
def step_same_page(context, old, key):
    site = _site(context)
    assert site.exists(old) and site.exists(key), site.keys()
    assert site.text(old) == site.text(key), f"{old} differs from {key}"


@then('the old page "{key}" is still served')
def step_old_served(context, key):
    assert _site(context).exists(key), _site(context).keys()


@then('the id site RSS feed does not link to "{path}"')
def step_rss_omits(context, path):
    assert f"{ORIGIN}{path}<" not in _site(context).text("feed.xml"), path


@when('the English article "{slug}" is taken down')
def step_take_down(context, slug):
    site = _site(context)
    site.client.tables["PublishedItem"].pop(f"published-{slug}", None)
    site.client.tables["Item"][f"{slug}-v1"]["status"] = "draft"
    site.project(f"{slug}-v1")


# ------------------------------------------------------------------ forwarding pages written after the switch (PPY-326f67)

@when('a forwarding page is stored at "{key}"')
def step_store_forwarding(context, key):
    path = _site(context).work / "site" / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('<!doctype html><meta http-equiv="refresh" content="0; url=/forwarded/">\n', encoding="utf-8")
    context.forwarding_key = key


@then('the forwarding page "{key}" is still stored unchanged')
def step_forwarding_kept(context, key):
    assert _site(context).exists(key), _site(context).keys()
    assert "http-equiv=\"refresh\"" in _site(context).text(key), _site(context).text(key)


@when('the site now addresses its Stories by "{address}" and only the item-pages job renders its pages')
def step_switch_item_pages_only(context, address):
    """What the deploy did on MoM and Anth.us: the item-pages render ran after the switch, the whole-site projection did not."""
    from papyrus_content.projection.engine import project_item_pages

    site = _site(context)
    site.guard = DeletionGuard()
    site.build(address)
    report = project_item_pages(site.context)
    assert report.ok, report.errors


@then('the stored state of "{item_id}" no longer names the page "{key}"')
def step_state_forgot(context, item_id, key):
    state = read_item_state(_site(context).store, item_id)
    assert state is not None and key not in state.page_keys, state


# ------------------------------------------------------------------ the reconcile keeps a marked forwarding page (PPY-1350ef)

@when('a marked forwarding page is stored at "{key}"')
def step_store_marked_forwarding(context, key):
    from papyrus_content.projection.engine import FORWARDING_PAGE_INPUTS

    _site(context).store.put(key, b'<!doctype html><meta http-equiv="refresh" content="0; url=/forwarded/">\n', inputs=FORWARDING_PAGE_INPUTS)


@when('a page nothing renders is stored at "{key}"')
def step_store_stray(context, key):
    _site(context).store.put(key, b"<!doctype html><p>stray</p>\n")


@when("the whole site is reconciled for orphan pages")
def step_reconcile(context):
    from papyrus_content.projection.engine import reconcile

    site = _site(context)
    site.guard = None
    site.build()
    context.reconcile_report = reconcile(site.context)
    assert not context.reconcile_report.errors, context.reconcile_report.errors


@then('the page "{key}" is no longer stored')
def step_page_gone(context, key):
    assert not _site(context).exists(key), key


@then('the reconcile did not list the page "{key}" as an orphan')
def step_not_orphan(context, key):
    assert key not in context.reconcile_report.orphan_pages, context.reconcile_report.orphan_pages
