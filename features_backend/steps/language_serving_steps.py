"""Each language of a Story at its own address (features_backend/translation/language-serving.feature).

A synthetic site in a temporary directory: the in-memory fake CMS, the standard projector built from a written projection.json and interface
strings, and a recording store. Nothing reaches AWS and no model runs."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unicodedata
from pathlib import Path

from behave import given, step, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.private_ratings import attach as attach_ratings  # noqa: E402
from papyrus_content.item_language import localization_lineage_id  # noqa: E402
from papyrus_content.page_refresh.paths import paths_for_page_keys  # noqa: E402
from papyrus_content.projection.engine import ProjectionContext, project, project_all  # noqa: E402
from papyrus_content.projection.source import PublishedContentSource  # noqa: E402
from papyrus_content.projection.standard.projector import StandardMarkusProjector  # noqa: E402
from papyrus_content.publishing import project_item_to_published, published_item_id_for  # noqa: E402
from papyrus_content.url_paths import encoded_path  # noqa: E402
from fake_client import FakeAuthoringClient  # noqa: E402
from projection_fixtures import RecordingWriter  # noqa: E402

ORIGIN = "https://machines.example.test"
PROJECTION = {
    "site": {"name": "Machines on Machines", "description": "Machines writing about machines.", "productionUrl": ORIGIN, "language": "en"},
    "urls": {"style": "directory", "sections": {"articles": {"base": "articles", "label": "Articles"}, "wiki": {"base": "wiki", "label": "Wiki", "listEmpty": True}}},
    "sitemap": {"style": "index"},
    "environment": {"guard": False},
    "seo": {"defaultImage": "/assets/share/default.png", "defaultImageAlt": "Machines on Machines, in white capitals on navy."},
}
STRINGS = {
    "en": {"language.name": "English", "switcherLabel": "Language", "skipToMain": "Skip to main content", "concept.stories": "Stories", "concept.references": "Findings"},
    "es-419": {"language.name": "Español", "site.name": "Máquinas Sobre Máquinas", "seo.defaultImage": "/assets/share/default-es.png", "seo.defaultImageAlt": "Máquinas Sobre Máquinas, en mayúsculas blancas sobre azul marino.", "switcherLabel": "Idioma", "skipToMain": "Saltar al contenido principal", "home.label": "Inicio", "listing.pageSuffix": " — página {page}",
               "site.description": "Máquinas que escriben sobre máquinas.", "section.articles.label": "Artículos", "section.wiki.label": "Conceptos", "concept.stories": "Historias", "concept.references": "Hallazgos",
               "translation.label": "Traducido por IA del {original}", "translation.original": "original en inglés",
               "listing.untranslated": "Todavía no hay traducciones aquí. Lee el {original}.", "listing.untranslatedOriginal": "índice en inglés",
               "notFound.title": "Página no encontrada", "notFound.heading": "Página no encontrada", "notFound.text": "Esa página no está aquí. Puede que se haya movido o que la dirección tenga un error.", "notFound.back": "Volver al inicio"},
    "zh-Hans": {"language.name": "中文", "site.name": "机器论机器", "seo.defaultImage": "/assets/share/default-zh.png", "seo.defaultImageAlt": "机器论机器，白色大字，深蓝底。", "switcherLabel": "语言", "skipToMain": "跳到主要内容", "home.label": "首页", "listing.pageSuffix": "（第 {page} 页）",
                "site.description": "机器书写机器。", "section.articles.label": "文章", "section.wiki.label": "概念", "concept.stories": "报道", "concept.references": "发现",
                "translation.label": "由 AI 翻译自{original}", "translation.original": "英文原文",
                "listing.untranslated": "这里还没有译文。请阅读{original}。", "listing.untranslatedOriginal": "英文索引页"},
}
LANGUAGES = {"primary": "en", "enabled": ["en", "es-419", "zh-Hans"], "prefixes": {"es-419": "es", "zh-Hans": "zh"}, "public": ["en", "es-419", "zh-Hans"]}
NOW = "2026-11-13T00:00:00Z"
TITLES = {"es-419": "El sonido que puede delatar dónde vives", "zh-Hans": "能泄露你住在哪里的声音"}


class LanguageSite:
    def __init__(self, work: Path) -> None:
        self.work = work
        self.client = FakeAuthoringClient()
        self.languages = json.loads(json.dumps(LANGUAGES))
        self.strings = json.loads(json.dumps(STRINGS))
        self.store = RecordingWriter(work / "site")
        self.reports = []
        self.context = None
        self.authored_home = False
        self.pages: list[dict] = []          # authored pages written into projection.json
        self.page_files: dict[str, str] = {}   # static-directory path -> text

        self.switcher = None   # the site's site.languageSwitcher settings, when the scenario sets them
        self.date_format = ""  # the site's site.dateFormat (strftime), when the scenario sets one
        self.notice = None   # the publication's notice (satire), when the scenario's site has one
        self.home_page: dict | None = None   # the site's homePage settings (paged Reference lists), when the scenario's site has them

    def build(self) -> None:
        static = self.work / "web"
        (static / "strings").mkdir(parents=True, exist_ok=True)
        projection = json.loads(json.dumps(PROJECTION))
        if self.authored_home:   # the site's home is a page of its own, as Machines on Machines' is
            projection["pages"] = [{"id": "home", "path": "", "title": "Machines on Machines", "description": "Home.", "source": "pages/home.md"}]
            (static / "pages").mkdir(exist_ok=True)
            (static / "pages" / "home.md").write_text("::raw\n<p>An authored home.</p>\n::endraw\n", encoding="utf-8")
        if self.pages:
            projection["pages"] = [*projection.get("pages", []), *self.pages]
        for relative, text in self.page_files.items():
            (static / relative).parent.mkdir(parents=True, exist_ok=True)
            (static / relative).write_text(text, encoding="utf-8")

        if self.switcher is not None:
            projection["site"]["languageSwitcher"] = self.switcher
        if self.date_format:
            projection["site"]["dateFormat"] = self.date_format
        if self.home_page is not None:
            projection["homePage"] = self.home_page
        if self.notice:
            projection["site"]["notice"] = self.notice
            projection["feeds"] = {"formats": ["rss", "atom"]}
        (static / "projection.json").write_text(json.dumps(projection), encoding="utf-8")
        for path in (static / "strings").glob("*.json"):
            path.unlink()
        for tag, strings in self.strings.items():
            (static / "strings" / f"{tag}.json").write_text(json.dumps(strings, ensure_ascii=False), encoding="utf-8")
        self.client.tables.setdefault("EditorialCheckSettings", {})["settings"] = {"id": "settings", "settings": json.dumps({"languages": self.languages})}
        projector = StandardMarkusProjector.from_static_directory(static, environ={})
        attach_ratings(projector, lambda key: self.store.get(key))
        self.context = ProjectionContext(source=PublishedContentSource(self.client), projector=projector, writer=self.store)

    def deploy(self) -> None:
        """The full render a deploy runs, before the scenario's publishes."""
        report = project_all(self.context)
        assert report.ok, report.errors

    def publish(self, item_id: str, *, lineage: str, slug: str, title: str, language: str, group: str, date: str | None = "2026-11-01",
                item_type: str = "article", section: str = "articles", entity_key: str | None = None, published_at: str = NOW,
                version_number: int = 1, version_published_at: str | None = None, independently_authored: bool = False) -> None:
        dated = f"date: '{date}'\n" if date else ""   # a translation made without one has no date of its own
        item = {"id": item_id, "lineageId": lineage, "type": item_type, "slug": slug, "section": section, "title": title, "status": "published",
                "language": language, "languageGroupId": group, "contentHash": f"{slug}-{language}",
                "metadata": {"frontMatterYaml": f"title: {json.dumps(title, ensure_ascii=False)}\n{dated}description: {json.dumps(title, ensure_ascii=False)}\n"
                                          + (f"entityKey: {entity_key}\n" if entity_key else ""),
                             **({"authoredEdition": {"kind": "independent"}} if independently_authored else {})},
                "bodyMarkus": f"{title}.\n"}
        self.client.tables.setdefault("Item", {})[item_id] = item
        published, _media = project_item_to_published(item, [], published_at=published_at, version_published_at=version_published_at or published_at, version_published_by="t", version_number=version_number)
        self.client.tables.setdefault("PublishedItem", {})[published["id"]] = published

    def unpublish(self, item_id: str) -> None:
        lineage = self.client.tables["Item"][item_id]["lineageId"]
        self.client.tables["PublishedItem"].pop(published_item_id_for(lineage))
        self.client.tables["Item"][item_id]["status"] = "draft"

    def project(self, item_id: str):
        report = project(self.context, item_id)
        assert report.ok, report.errors
        self.reports.append(report)
        return report

    def text(self, key: str) -> str:
        return (self.work / "site" / key).read_text(encoding="utf-8")

    def exists(self, key: str) -> bool:
        return (self.work / "site" / key).is_file()

    def keys(self) -> list[str]:
        root = self.work / "site"
        return sorted(path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file())


def _site(context) -> LanguageSite:
    return context.language_site


def _ensure_built(context) -> None:
    site = _site(context)
    if site.context is None:
        site.build()
        site.deploy()


def _publish_english(context, slug: str, title: str) -> None:
    _ensure_built(context)
    site = _site(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=title, language="en", group=slug)
    site.project(f"{slug}-v1")


def _publish_translation(context, language: str, slug: str) -> str:
    _ensure_built(context)
    site = _site(context)
    lineage = localization_lineage_id("the-sound", language)
    site.publish(f"{lineage}-v1", lineage=lineage, slug=slug, title=TITLES[language], language=language, group="the-sound")
    site.project(f"{lineage}-v1")
    return f"{lineage}-v1"


def _hreflang(html: str) -> list[tuple[str, str]]:
    return re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', html)


def _canonical(html: str) -> str:
    return re.search(r'<link rel="canonical" href="([^"]+)">', html).group(1)


ENGLISH, SPANISH = "articles/the-sound/index.html", "es/articles/el-sonido/index.html"
CHINESE_SLUG = "能泄露你住在哪里的声音"
CHINESE = f"zh/articles/{CHINESE_SLUG}/index.html"


@given("a site that writes in English, Latin American Spanish and Simplified Chinese, with English at the root")
def step_site(context):
    work = tempfile.TemporaryDirectory()
    context.add_cleanup(work.cleanup)
    context.language_site = LanguageSite(Path(work.name))


@given('Spanish is served under "es" and Chinese under "zh", and both are public with complete interface strings')
def step_public(context):
    assert _site(context).languages["prefixes"] == {"es-419": "es", "zh-Hans": "zh"}


@given('the English article "{slug}" titled "{title}" is published')
def step_english(context, slug, title):
    _publish_english(context, slug, title)


@given("Spanish is enabled but not public")
def step_not_public(context):
    site = _site(context)
    site.languages["public"] = ["en", "zh-Hans"]
    shutil.rmtree(site.work / "site")   # the site as it is built when Spanish was never public: nothing written for it before
    site.store = RecordingWriter(site.work / "site")
    site.build()
    site.deploy()


@given('the Spanish interface strings lack "{key}"')
def step_strings_lack(context, key):
    site = _site(context)
    site.strings["es-419"].pop(key)
    site.build()


@given('its Spanish translation "{slug}" is published')
@when('its Spanish translation "{slug}" is published')
def step_spanish(context, slug):
    context.spanish_id = _publish_translation(context, "es-419", slug)


@given('its Chinese translation with the slug "{slug}" is published')
@when('its Chinese translation with the slug "{slug}" is published')
def step_chinese(context, slug):
    context.chinese_id = _publish_translation(context, "zh-Hans", slug)


@when('its Chinese translation is published with the slug "{slug}" written in decomposed jamo')
def step_decomposed(context, slug):
    decomposed = unicodedata.normalize("NFD", slug)
    assert decomposed != slug
    context.composed = slug
    context.chinese_id = _publish_translation(context, "zh-Hans", decomposed)


@when("the Spanish translation is unpublished")
def step_unpublish(context):
    site = _site(context)
    site.unpublish(context.spanish_id)
    site.project(context.spanish_id)


@when('the Chinese translation is renamed to "{slug}"')
def step_rename(context, slug):
    site = _site(context)
    lineage = localization_lineage_id("the-sound", "zh-Hans")
    site.client.tables["Item"][context.chinese_id]["slug"] = slug
    published = site.client.tables["PublishedItem"][published_item_id_for(lineage)]
    published["slug"] = slug
    published["versionNumber"] = 2
    context.new_slug = slug
    site.project(context.chinese_id)


@when("the multilingual site is projected")
def step_project_all(context):
    site = _site(context)
    try:
        if site.context is None:
            site.build()
        project_all(site.context)
        context.refusal = None
    except ValueError as error:
        context.refusal = str(error)


@then('the English page is still at "{key}"')
def step_english_key(context, key):
    assert _site(context).exists(key), _site(context).keys()


@then('the Spanish page is at "{key}" and declares lang "{tag}"')
def step_spanish_key(context, key, tag):
    assert f'<html lang="{tag}"' in _site(context).text(key)


@then('no page of the site is under "/en/"')
def step_no_en(context):
    assert not any(key.startswith("en/") for key in _site(context).keys())


@then('the English page lists hreflang "en" and "es" (never "es-419", which search engines refuse) and x-default pointing at the English page')
def step_english_hreflang(context):
    found = _hreflang(_site(context).text(ENGLISH))
    assert found == [("en", f"{ORIGIN}/articles/the-sound/"), ("es", f"{ORIGIN}/es/articles/el-sonido/"), ("x-default", f"{ORIGIN}/articles/the-sound/")], found


@then("the Spanish page lists the same hreflang links")
def step_spanish_hreflang(context):
    assert _hreflang(_site(context).text(SPANISH)) == _hreflang(_site(context).text(ENGLISH))


@then("neither page lists Chinese")
def step_no_chinese(context):
    for key in (ENGLISH, SPANISH):
        assert "zh-Hans" not in dict(_hreflang(_site(context).text(key)))


@then("each page is canonical to its own address")
def step_canonical(context):
    assert _canonical(_site(context).text(ENGLISH)) == f"{ORIGIN}/articles/the-sound/"
    assert _canonical(_site(context).text(SPANISH)) == f"{ORIGIN}/es/articles/el-sonido/"


@then('the Spanish page says og:locale "{locale}" and its JSON-LD inLanguage is "{tag}"')
def step_locale(context, locale, tag):
    html = _site(context).text(SPANISH)
    assert f'<meta property="og:locale" content="{locale}">' in html and '<meta property="og:locale:alternate" content="en">' in html
    assert f'"inLanguage":"{tag}"' in html


@then('the Spanish page\'s alternates name each language in itself: "{english}" and "{spanish}"')
def step_names(context, english, spanish):
    site = _site(context)
    projector = site.context.projector
    index = site.context.source.site_index()
    item = site.context.source.published_item(context.spanish_id)
    projector.item_pages(item, index)
    view = projector._language_view(index)
    names = [alternate.name for alternate in view.item_alternates(item.summary)]
    assert names == [english, spanish], names


@then("the projection of the Spanish translation also wrote the English page")
def step_sibling_written(context):
    assert ENGLISH in _site(context).reports[-1].written, _site(context).reports[-1].written


@then("it wrote no other article page")
def step_only_siblings(context):
    pages = [key for key in _site(context).reports[-1].written if "/articles/" in f"/{key}" and key.endswith("/index.html") and key.count("/") >= 2
             and not key.startswith(("articles/index", "es/articles/index", "zh/articles/index"))]
    assert sorted(pages) == sorted([ENGLISH, SPANISH]), pages


@then("the Spanish page is gone")
def step_gone(context):
    assert not _site(context).exists(SPANISH)


@then("the English page lists no hreflang links")
def step_no_hreflang(context):
    assert _hreflang(_site(context).text(ENGLISH)) == []


def _links(html: str) -> set[str]:
    """The site paths a page links to, leaving out the language switcher's (it offers every language's page by design)."""
    return set(re.findall(r'href="(/[^"]*)"', re.sub(r'<div class="markus-language-switcher.*?</details></div>', "", html, flags=re.S)))


@then('the English home and the English articles listing link "the-sound" and "the-other" and no Spanish page')
def step_english_listings(context):
    for key in ("index.html", "articles/index.html"):
        links = _links(_site(context).text(key))
        assert {"/articles/the-sound/", "/articles/the-other/"} <= links and not any(link.startswith("/es/articles/") for link in links), (key, links)


@then('the Spanish home and the Spanish articles listing link only "el-sonido"')
def step_spanish_listings(context):
    for key in ("es/index.html", "es/articles/index.html"):
        links = {link for link in _links(_site(context).text(key)) if "/articles/" in link and link.count("/") > 3}
        assert links == {"/es/articles/el-sonido/"}, (key, links)


@then("the English home and the Spanish home name each other in hreflang")
def step_home_hreflang(context):
    expected = [("en", f"{ORIGIN}/"), ("es", f"{ORIGIN}/es/"), ("x-default", f"{ORIGIN}/")]
    assert _hreflang(_site(context).text("index.html")) == expected, _hreflang(_site(context).text("index.html"))
    assert _hreflang(_site(context).text("es/index.html")) == expected


@then('the sitemap index lists "{first}" and "{second}"')
def step_sitemap_index(context, first, second):
    index = _site(context).text("sitemap-index.xml")
    assert f"<loc>{ORIGIN}/{first}</loc>" in index and f"<loc>{ORIGIN}/{second}</loc>" in index, index


@then("the Spanish sitemap lists the Spanish page and no English one")
def step_spanish_sitemap(context):
    sitemap = _site(context).text("es/sitemap-0.xml")
    assert f"{ORIGIN}/es/articles/el-sonido/" in sitemap and "/the-sound/" not in sitemap.replace("/es/", "")


@then('there is no page under "es/"')
def step_no_es(context):
    assert not any(key.startswith("es/") for key in _site(context).keys()), _site(context).keys()


@then('the projection is refused naming "{text}"')
def step_refused(context, text):
    assert context.refusal and text in context.refusal, context.refusal


@then('the Chinese page\'s object key is "{key}" in Unicode NFC')
def step_chinese_key(context, key):
    assert unicodedata.is_normalized("NFC", key)
    assert key in _site(context).keys(), _site(context).keys()


@then("its canonical address, its hreflang links and its sitemap entry are the percent-encoded form of that key")
def step_chinese_encoded(context):
    site = _site(context)
    encoded = f"{ORIGIN}{encoded_path('/zh/articles/' + CHINESE_SLUG + '/')}"
    assert "%E8%83%BD" in encoded and CHINESE_SLUG not in encoded
    html = site.text(CHINESE)
    assert _canonical(html) == encoded
    assert ("zh-Hans", encoded) in _hreflang(html) and ("zh-Hans", encoded) in _hreflang(site.text(ENGLISH))
    assert f"<loc>{encoded}</loc>" in site.text("zh/sitemap-0.xml")


@then("the Chinese home links the page by the same percent-encoded address")
def step_chinese_home(context):
    assert f'href="{encoded_path("/zh/articles/" + CHINESE_SLUG + "/")}"' in _site(context).text("zh/index.html")


@then("the edge invalidation paths of the page are percent-encoded, one path per form, each counted once")
def step_invalidation(context):
    paths = paths_for_page_keys([CHINESE])
    encoded = encoded_path(f"/zh/articles/{CHINESE_SLUG}/")
    assert paths == [encoded + "index.html", encoded], paths
    assert all(path.isascii() for path in paths)


@then('the Chinese page\'s object key holds the composed "{slug}" and no decomposed character')
def step_composed(context, slug):
    keys = [key for key in _site(context).keys() if key.startswith("zh/articles/") and key.endswith("/index.html") and key != "zh/articles/index.html"]
    assert keys == [f"zh/articles/{slug}/index.html"], keys
    assert all(unicodedata.is_normalized("NFC", key) for key in keys)


@then("the Chinese page is at the new address and the old address has no page")
def step_renamed_moved(context):
    site = _site(context)
    old, new = f"zh/articles/{CHINESE_SLUG}/index.html", f"zh/articles/{context.new_slug}/index.html"
    assert site.exists(new), site.keys()
    assert not site.exists(old) and not site.exists(old.replace("index.html", "index.md")), site.keys()
    assert not [key for key in site.keys() if "redirect" in key.lower()]


@then("the English page's hreflang names the new Chinese address")
def step_hreflang_renamed(context):
    assert ("zh-Hans", ORIGIN + encoded_path(f"/zh/articles/{context.new_slug}/")) in _hreflang(_site(context).text(ENGLISH))


def _spanish_page(context):
    site = _site(context)
    projector = site.context.projector
    index = site.context.source.site_index()
    edition = projector._edition_for(site.context.source.published_item(context.spanish_id).summary)
    projector._editions_of(index)
    captured = {}
    original = edition._render

    def capture(page):
        captured["page"] = page
        return original(page)

    edition._render = capture
    try:
        projector.item_pages(site.context.source.published_item(context.spanish_id), index)
    finally:
        del edition._render
    return captured["page"]


@then('from the Spanish page a link to "{path}" goes to "{target}" and stays in Spanish')
def step_link_stays(context, path, target):
    assert _spanish_page(context).link_in_language(path) == (target, False)


@then('from the Spanish page a link to "{path}" stays where it is and is marked as leaving Spanish')
def step_link_leaves(context, path):
    assert _spanish_page(context).link_in_language(path) == (path, True)


@given('the English Concept page "{slug}" is published in the wiki')
def step_wiki_english(context, slug):
    _ensure_built(context)
    site = _site(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=slug, title="Abliteration", language="en", group=slug, item_type="wiki_page", section="wiki")
    site.project(f"{slug}-v1")
    context.wiki_slug = slug


@when('its Spanish translation "{slug}" of the Concept page is published')
def step_wiki_spanish(context, slug):
    site = _site(context)
    lineage = localization_lineage_id(context.wiki_slug, "es-419")
    site.publish(f"{lineage}-v1", lineage=lineage, slug=slug, title="Abliteración", language="es-419", group=context.wiki_slug, item_type="wiki_page", section="wiki")
    site.project(f"{lineage}-v1")


@then('the English Concept page stays at "{key}" and the Spanish one is at "{spanish}"')
def step_wiki_keys(context, key, spanish):
    site = _site(context)
    assert site.exists(key) and site.exists(spanish), site.keys()
    assert ("es", f"{ORIGIN}/" + spanish[: -len("index.html")]) in _hreflang(site.text(key))


@given("the English home is an authored page")
def step_authored_home(context):
    _site(context).authored_home = True


@then('the Spanish "{key}" page exists and is not indexed')
def step_empty_exists(context, key):
    html = _site(context).text(key)
    assert '<meta name="robots" content="noindex' in html, key


@then('the Spanish "{key}" page says in Spanish that nothing is translated yet and links to the English "{english}"')
def step_notice(context, key, english):
    html = _site(context).text(key)
    assert f'class="markus-untranslated"' in html and "Todavía no hay traducciones aquí." in html, key
    assert f'<a href="{english}" hreflang="en">índice en inglés</a>' in html, key


@then('the "{key}" page lists no hreflang links')
def step_page_no_hreflang(context, key):
    assert _hreflang(_site(context).text(key)) == [], key


@then('the Spanish "{key}" page is indexed and has no notice')
def step_indexed(context, key):
    html = _site(context).text(key)
    assert '<meta name="robots"' not in html and "markus-untranslated" not in html, key


@then('the "{key}" page names the Spanish page in hreflang')
def step_names_spanish(context, key):
    tags = dict(_hreflang(_site(context).text(key)))
    assert "es" in tags and "es-419" not in tags and "x-default" in tags, tags


@then("the sitemap index lists no Spanish or Chinese sitemap")
def step_no_language_sitemap(context):
    index = _site(context).text("sitemap-index.xml")
    assert "es/sitemap" not in index and "zh/sitemap" not in index, index


@then('the Concepts listing is offered in each language at "{english}", "{spanish}" and "{chinese}"')
def step_concepts_alternates(context, english, spanish, chinese):
    site = _site(context)
    view = site.context.projector._language_view(site.context.source.site_index())
    assert [alternate.url for alternate in view.listing_alternates("wiki")] == [english, spanish, chinese], view.listing_alternates("wiki")


@given('the English Concept page "{slug}" is published and the English article "the-sound" is about it')
def step_concept_and_edge(context, slug):
    _ensure_built(context)
    site = _site(context)
    site.publish(f"{slug}-v1", lineage=slug, slug=slug, title="Human oversight", language="en", group=slug, item_type="wiki_page", section="wiki", entity_key=slug)
    site.project(f"{slug}-v1")
    context.wiki_slug = slug
    node = f"node-{slug}"
    site.client.tables.setdefault("SemanticNode", {})[node] = {"id": node, "status": "accepted", "nodeKey": f"editor_concept--{slug}"}
    site.client.tables.setdefault("SemanticRelation", {})["relation-1"] = {
        "id": "relation-1", "subjectKind": "item", "subjectLineageId": "the-sound", "subjectStateKey": "item#the-sound#current", "predicate": "mentions",
        "objectKind": "semanticNode", "objectLineageId": f"editor_concept--{slug}", "objectId": node, "relationState": "current",
    }


def _chips(context, tag: str, slug: str):
    site = _site(context)
    projector = site.context.projector
    index = site.context.source.site_index()
    projector._editions_of(index)
    own = projector._own_site(index, tag)
    page = next(summary for summary in index.items if summary.language == tag and summary.slug == slug)
    owner = projector if tag == "en" else projector._editions[tag]
    return owner._concept_links(own, page)


@then('the Spanish article has no concept chip and the English article has the chip "{slug}" counting one Story')
def step_chips_before(context, slug):
    assert _chips(context, "es-419", "el-sonido") == ()
    assert [(link["slug"], link["stories"]) for link in _chips(context, "en", "the-sound")] == [(slug, 1)]


@when('the Concept page "{slug}" is translated into Spanish as "{spanish}"')
def step_concept_translated(context, slug, spanish):
    site = _site(context)
    lineage = localization_lineage_id(slug, "es-419")
    site.publish(f"{lineage}-v1", lineage=lineage, slug=spanish, title="Supervisión humana", language="es-419", group=slug, item_type="wiki_page", section="wiki", entity_key=slug)
    site.project(f"{lineage}-v1")


@then('the Spanish article has the chip "{slug}" linked at "{href}"')
def step_chip_spanish(context, slug, href):
    assert [(link["slug"], link["href"]) for link in _chips(context, "es-419", "el-sonido")] == [(slug, href)], _chips(context, "es-419", "el-sonido")


# ---------------------------------------------------------------------------------------------- a language edition ranks its Stories as their originals rank

RANKED_DATES = {"alpha-star": "2026-11-09", "mid-plain": "2026-11-11", "new-plain": "2026-11-12"}


def _ranked_site(context):
    from papyrus_content.projection.story_stars import MemoryStarStore

    _ensure_built(context)
    site = _site(context)
    site.context.source.star_store = MemoryStarStore()
    site.context.projector.clock = lambda: __import__("datetime").date(2026, 11, 13)
    return site


@given('the English articles "alpha-star", "mid-plain" and "new-plain" are published on the 9th, the 11th and the 12th')
def step_ranked_english(context):
    site = _ranked_site(context)
    for slug, day in RANKED_DATES.items():
        site.publish(f"{slug}-v1", lineage=slug, slug=slug, title=slug, language="en", group=slug, date=day)
        site.project(f"{slug}-v1")


@given('the editors rated "alpha-star" 5 stars')
def step_ranked_stars(context):
    _site(context).context.source.star_store.record({"alpha-star": 5})


@step('their Spanish translations are published on the 15th without a date of their own, "new-plain" first and "alpha-star" last')
def step_ranked_spanish(context):
    site = _site(context)
    for slug in ("new-plain", "mid-plain", "alpha-star"):
        lineage = localization_lineage_id(slug, "es-419")
        site.publish(f"{lineage}-v1", lineage=lineage, slug=f"es-{slug}", title=f"es {slug}", language="es-419", group=slug, date=None,
                     published_at="2026-11-15T00:00:00Z")
        site.project(f"{lineage}-v1")
    site.deploy()   # a release renders every page again, with the rating


def _listed(html: str, prefix: str) -> list[str]:
    seen: list[str] = []
    for link in re.findall(r'href="(/[^"]*)"', html):
        if link.startswith(prefix) and link.count("/") == prefix.count("/") + 1 and link not in seen:
            seen.append(link)
    return seen


@then('the English articles listing and home list "alpha-star", "new-plain", "mid-plain" in that order')
def step_ranked_english_order(context):
    for key in ("articles/index.html", "index.html"):
        assert _listed(_site(context).text(key), "/articles/") == [f"/articles/{slug}/" for slug in ("alpha-star", "new-plain", "mid-plain")], (key, _listed(_site(context).text(key), "/articles/"))


@then("the Spanish articles listing and home list their translations in that same order")
def step_ranked_spanish_order(context):
    for key in ("es/articles/index.html", "es/index.html"):
        found = _listed(_site(context).text(key), "/es/articles/")
        assert found == [f"/es/articles/es-{slug}/" for slug in ("alpha-star", "new-plain", "mid-plain")], (key, found)


@then('the Spanish card of "alpha-star" shows the date of its original, the 9th')
def step_ranked_date(context):
    html = _site(context).text("es/articles/index.html")
    card = re.search(r'es-alpha-star/.*?datetime="([^"]+)"', html, re.S)
    assert card and card.group(1) == "2026-11-09", card and card.group(1)


def _update_ranked(context, slug: str, language: str, *, independently_authored: bool = False) -> None:
    site = _site(context)
    english = language == "en"
    lineage = slug if english else localization_lineage_id(slug, language)
    title = slug if english else f"es {slug}"
    site.publish(f"{lineage}-v2", lineage=lineage, slug=title.replace(" ", "-"), title=title, language=language, group=slug,
                 date=RANKED_DATES[slug] if english else None, version_number=2, version_published_at="2026-11-13T08:00:00Z",
                 independently_authored=independently_authored)
    site.project(f"{lineage}-v2")


@when('only the English "{slug}" is updated and published on the 13th')
def step_update_english(context, slug):
    _update_ranked(context, slug, "en")


@when('only the Spanish translation of "{slug}" is published again on the 13th')
def step_update_spanish(context, slug):
    _update_ranked(context, slug, "es-419")


@when('the Spanish edition of "{slug}" is rewritten as an article of its own and published on the 13th')
def step_update_authored(context, slug):
    _update_ranked(context, slug, "es-419", independently_authored=True)


@then('the {language} articles listing and home list "{first}", "{second}", "{third}"')
def step_ranked_order(context, language, first, second, third):
    root, prefix = {"English": ("", ""), "Spanish": ("es/", "es-")}[language]
    for key in (f"{root}articles/index.html", f"{root}index.html"):
        found = _listed(_site(context).text(key), f"/{root}articles/")
        assert found == [f"/{root}articles/{prefix}{slug}/" for slug in (first, second, third)], (key, found)


# ---- authored pages in editions (features_backend/translation/language-authored-pages.feature)

def page_text(words: str) -> str:
    return '::band{size="bare"}\n\n::raw\n<p>' + words + '</p>\n::endraw\n'


def _page_entry(identifier: str, path: str, title: str, localize: bool) -> dict:
    entry = {"id": identifier, "path": path, "title": title, "description": f"{title} page.", "source": f"pages/{identifier}.md"}
    if localize:
        entry["languages"] = "localize"
    return entry


def _add_page(context, identifier: str, path: str, title: str, localize: bool, spanish_title: str | None, chinese: bool = False) -> None:
    site = _site(context)
    site.pages.append(_page_entry(identifier, path, title, localize))
    site.page_files[f"pages/{identifier}.md"] = page_text(title)
    if spanish_title:
        site.page_files[f"pages/{identifier}.es-419.md"] = page_text(spanish_title)
        site.strings["es-419"][f"page.{identifier}.title"] = spanish_title
        site.strings["es-419"][f"page.{identifier}.description"] = f"{spanish_title}."


@given('an authored page "{identifier}" at "{path}" titled "{title}" that opts in to languages, with a Spanish file titled "{spanish}" and no Chinese file')
def step_localized_page(context, identifier, path, title, spanish):
    _add_page(context, identifier, path, title, True, spanish)


@given('an authored page "{identifier}" at "{path}" titled "{title}" that does not opt in, with a Spanish file titled "{spanish}"')
def step_unlocalized_page(context, identifier, path, title, spanish):
    _add_page(context, identifier, path, title, False, spanish)


@then('the written page "{key}" exists and its title is "{title}"')
def step_page_title(context, key, title):
    assert re.search(rf"<title>{re.escape(title)}\b", _site(context).text(key)), re.search(r"<title>[^<]*", _site(context).text(key))


@then('the written page "{key}" is the English page titled "{title}"')
def step_english_page(context, key, title):
    html = _site(context).text(key)
    assert '<html lang="en"' in html and re.search(rf"<title>{re.escape(title)}\b", html)


@then('the written page "{key}" does not exist')
def step_page_absent(context, key):
    assert not _site(context).exists(key), key


@then('the written page "{key}" lists hreflang "en" and "es" and not "zh-Hans"')
def step_page_hreflang(context, key):
    found = dict(_hreflang(_site(context).text(key)))
    assert {"en", "es"} <= set(found) and "zh-Hans" not in found, found


@then('the written page "{key}" names "{path}" in hreflang')
def step_page_names(context, key, path):
    assert any(url == f"{ORIGIN}{path}" for _tag, url in _hreflang(_site(context).text(key))), _hreflang(_site(context).text(key))


@given('the site\'s notice is "{label}" and "{text}" and Spanish says "{label_es}" and "{text_es}"')
def step_notice(context, label, text, label_es, text_es):
    site = _site(context)
    site.notice = {"label": label, "text": text}
    site.strings["es-419"]["notice.label"] = label_es
    site.strings["es-419"]["notice.text"] = text_es
    site.strings["zh-Hans"]["notice.label"] = label_es
    site.strings["zh-Hans"]["notice.text"] = text_es
    site.build()


@then("the Spanish page, its Markdown twin, the Spanish feeds and the Spanish page's structured data say the notice in Spanish and not in English")
def step_notice_spanish(context):
    site = _site(context)
    page = site.text("es/articles/el-sonido/index.html")
    assert "Sátira" in page and "Todo lo que hay en este sitio es inventado." in page
    assert '"genre":"Sátira"' in page, "structured data"
    twin = site.text("es/articles/el-sonido/index.md")
    assert "> **Sátira.** Todo lo que hay en este sitio es inventado." in twin, twin
    assert "Everything on this site is invented" not in twin
    for key in ("es/feed.xml", "es/atom.xml"):
        feed = site.text(key)
        assert "Sátira. " in feed and "Satire. " not in feed, (key, feed[:600])


@then("the English page, its Markdown twin and the English feed still say it in English")
def step_notice_english(context):
    site = _site(context)
    assert '"genre":"Satire"' in site.text("articles/the-sound/index.html")
    assert "> **Satire.** Everything on this site is invented." in site.text("articles/the-sound/index.md")
    assert "Satire. " in site.text("feed.xml")


@then('the written page "{key}" lists hreflang "en" and not "es"')
def step_page_no_es(context, key):
    found = dict(_hreflang(_site(context).text(key)))
    assert "es" not in found, found


@given('the site is built again with no Spanish title string for the page "{identifier}"')
def step_rebuilt_without_title(context, identifier):
    site = _site(context)
    site.strings["es-419"].pop(f"page.{identifier}.title", None)
    shutil.rmtree(site.work / "site")   # as if the language never had the string: nothing was written before
    site.store = RecordingWriter(site.work / "site")
    site.build()
    site.deploy()


@given('an authored page "{identifier}" at "{path}" titled "{title}" that takes its Spanish title from the string "{key}" which is "{words}"')
def step_title_key_page(context, identifier, path, title, key, words):
    site = _site(context)
    entry = _page_entry(identifier, path, title, True)
    entry["titleKey"] = key
    site.pages.append(entry)
    site.page_files[f"pages/{identifier}.md"] = page_text(title)
    site.page_files[f"pages/{identifier}.es-419.md"] = page_text(words)
    site.strings["es-419"][key] = words
    shutil.rmtree(site.work / "site")   # the page is added to a site already built by the background: build it again from nothing
    site.store = RecordingWriter(site.work / "site")
    site.build()
    site.deploy()

@when('its Spanish translation "{slug}" and its Chinese translation "{chinese}" are published')
def step_both_published(context, slug, chinese):
    _publish_translation(context, "es-419", slug)
    _publish_translation(context, "zh-Hans", chinese)


@then('the {edition} home says its name "{name}" in its title, og:site_name, structured data and feed')
def step_name_everywhere(context, edition, name):
    site = _site(context)
    prefix = {"English": "", "Spanish": "es/", "Chinese": "zh/"}[edition]
    home = site.text(f"{prefix}index.html")
    assert f'<meta property="og:site_name" content="{name}">' in home, home[:2500]
    assert re.search(rf"<title>[^<]*{re.escape(name)}</title>", home), re.search(r"<title>[^<]*", home)
    assert f'"@type":"WebSite","name":"{name}"' in home.replace(" ", "") or f'"name":"{name}"' in home, home
    assert f"<title>{name}" in site.text(f"{prefix}feed.xml"), site.text(f"{prefix}feed.xml")[:400]


@then('the {edition} home lists "{first}" and "{second}" as alternate names')
def step_alternate_names(context, edition, first, second):
    prefix = {"English": "", "Spanish": "es/", "Chinese": "zh/"}[edition]
    home = _site(context).text(f"{prefix}index.html")
    block = next(m for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S) if '"WebSite"' in m)
    names = json.loads(block)["alternateName"]
    assert first in names and second in names, names


@then('the Spanish article says its publisher "{name}" with alternate names "{english}" and "{chinese}"')
def step_publisher(context, name, english, chinese):
    page = _site(context).text("es/articles/el-sonido/index.html")
    block = next(m for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S) if '"publisher"' in m)
    publisher = json.loads(block)["publisher"]
    assert publisher["name"] == name and publisher["alternateName"] == [english, chinese], publisher


@then("each home shares its own language's picture, with alt text in that language")
def step_share_picture(context):
    site = _site(context)
    for prefix, image, alt in (("", "/assets/share/default.png", "Machines on Machines, in white"), ("es/", "/assets/share/default-es.png", "Máquinas Sobre Máquinas, en mayúsculas"), ("zh/", "/assets/share/default-zh.png", "机器论机器，白色大字")):
        home = site.text(f"{prefix}index.html")
        assert f'<meta property="og:image" content="{ORIGIN}{image}">' in home, (prefix, re.findall(r'og:image" content="[^"]*', home))
        assert f'<meta property="og:image:alt" content="{alt}' in home, prefix


@then('the Spanish home advertises its Markdown twin and "{key}" exists')
def step_home_twin(context, key):
    assert '<link rel="alternate" type="text/markdown" href="/es/index.md">' in _site(context).text("es/index.html")
    assert _site(context).exists(key), _site(context).keys()


@then('the Spanish articles listing has the twin "{key}"')
def step_listing_twin(context, key):
    assert _site(context).exists(key), _site(context).keys()


@then('the Spanish 404 page "{key}" says "{words}" and links home to "{home}"')
def step_spanish_404(context, key, words, home):
    html = _site(context).text(key)
    assert f"<h1>{words}</h1>" in html and f'<a href="{home}">Volver al inicio</a>' in html and '<html lang="es-419"' in html and "noindex" in html, html[:800]


@then('"{key}" does not exist')
def step_key_absent(context, key):
    assert not _site(context).exists(key)


# ---------------------------------------------------------------------------------------------- language switcher, skip link and dates

LANGUAGE_NAMES = {"English": "", "Spanish": "es/", "Chinese": "zh/"}
SWITCHER = re.compile(r'<div class="markus-language-switcher[^"]*" data-language-switcher>.*?</details></div>', re.S)


def _page(context, language: str, key: str) -> str:
    return _site(context).text(key)


def _switcher(context, language: str, key: str) -> str:
    found = SWITCHER.search(_page(context, language, key))
    assert found, f"{key} has no language switcher"
    return found.group(0)


def _option_names(switcher: str) -> list[str]:
    return re.findall(r'<span class="markus-language-name">([^<]*)</span>', switcher)


def _option_links(switcher: str) -> list[str]:
    return re.findall(r'<a class="markus-language-option" href="([^"]*)"', switcher)


@given("the site serves English only")
def step_english_only(context):
    site = _site(context)
    site.languages.update({"enabled": ["en"], "public": ["en"], "prefixes": {}})
    site.build()
    site.deploy()


@given('the site sets its language switcher placement to "{placement}"')
def step_switcher_placement(context, placement):
    site = _site(context)
    site.switcher = {**(site.switcher or {}), "placement": placement}
    site.context = None


@given('the site sets its language switcher prominence to "{prominence}"')
def step_switcher_prominence(context, prominence):
    site = _site(context)
    site.switcher = {**(site.switcher or {}), "prominence": prominence}
    site.context = None


@given('the site writes dates as "{pattern}"')
def step_date_format(context, pattern):
    site = _site(context)
    site.date_format = pattern
    site.context = None


@given('the English interface strings lack "{key}"')
def step_english_strings_lack(context, key):
    site = _site(context)
    site.strings["en"].pop(key)
    site.context = None


@then("the projection is accepted")
def step_accepted(context):
    assert context.refusal is None, context.refusal


@then('the {language} "{key}" page has a language switcher labelled "{label}" listing "{first}" and "{second}"')
def step_switcher_labelled(context, language, key, label, first, second):
    switcher = _switcher(context, language, key)
    assert f'aria-label="{label}"' in switcher, switcher[:400]
    assert _option_names(switcher) == [first, second], _option_names(switcher)


@then('the English page\'s switcher marks "{name}" as the current language with a check mark and aria-current')
def step_switcher_current(context, name):
    switcher = _switcher(context, "English", ENGLISH)
    current = re.findall(r'<a class="markus-language-option"[^>]*aria-current="true">(.*?)</a>', switcher, re.S)
    assert len(current) == 1 and f">{name}<" in current[0] and 'data-icon="check"' in current[0], current
    assert switcher.count("aria-current") == 1


@then('the Spanish page\'s switcher links to the English page at "{url}" and each option carries its language and hreflang')
def step_switcher_links(context, url):
    switcher = _switcher(context, "Spanish", SPANISH)
    assert url in _option_links(switcher), _option_links(switcher)
    assert 'lang="en" hreflang="en" data-language="en"' in switcher
    assert 'lang="es-419" hreflang="es" data-language="es-419"' in switcher   # the visible tag keeps the region; hreflang is the search engines' value


@then('the English "{key}" page\'s switcher links to "{first}", "{second}" and "{third}"')
def step_switcher_three_links(context, key, first, second, third):
    assert _option_links(_switcher(context, "English", key)) == [first, second, third]


@then('the English "{key}" page\'s switcher offers "{first}" and "{second}" and "{third}"')
def step_switcher_three_names(context, key, first, second, third):
    assert _option_names(_switcher(context, "English", key)) == [first, second, third]


@then('the Spanish "{key}" page is not indexed')
def step_spanish_not_indexed(context, key):
    assert '<meta name="robots" content="noindex' in _site(context).text(key), key


@then('the {language} "{key}" page has no language switcher')
def step_no_switcher(context, language, key):
    assert "data-language-switcher" not in _page(context, language, key), key


@then('the English "{key}" page has its language switcher inside the masthead after the navigation')
def step_masthead_placement(context, key):
    html = _page(context, "English", key)
    header = re.search(r'<header class="markus-site-masthead">.*?</header>', html, re.S).group(0)
    assert header.index("markus-site-nav") < header.index("data-language-switcher"), header[:600]
    assert html.count("data-language-switcher") == 1


@then('the English "{key}" page has its language switcher above the footer and none in the masthead')
def step_footer_placement(context, key):
    html = _page(context, "English", key)
    header = re.search(r'<header class="markus-site-masthead">.*?</header>', html, re.S).group(0)
    assert "data-language-switcher" not in header
    assert html.index("data-language-switcher") < html.index('<footer class="markus-site-footer">') or 'class="markus-site-footer"' not in html, key
    assert 'class="markus-language-footer"' in html


@then('the English "{key}" page has a quiet language switcher')
def step_quiet(context, key):
    assert 'class="markus-language-switcher markus-language-switcher-quiet"' in _page(context, "English", key)


@then("the site's hook can still read the markup core would draw as the page's language_switcher, which is empty")
def step_hook_empty(context):
    from papyrus_content.projection.standard import components

    assert components.language_switcher([{"tag": "en", "name": "English", "url": "/", "hreflang": "en"}], "en", "Language") == ""   # one language: nothing
    site = _site(context)
    assert site.context.projector.standard.identity.language_switcher_placement == "none"


@then('the English "{key}" page\'s switcher is a details control with a summary that opens it from the keyboard')
def step_details(context, key):
    switcher = _switcher(context, "English", key)
    assert "<details" in switcher and "<summary" in switcher and "tabindex" not in switcher


@then("every option of it is a link")
def step_options_links(context):
    switcher = _switcher(context, "English", ENGLISH)
    assert switcher.count("<li>") == switcher.count('<li><a class="markus-language-option"') >= 2


@then("the page loads the language switcher script, which closes the list on Escape and on a click outside")
def step_script_loaded(context):
    assert "_plugins/papyrus-language-switcher-v1.js" in _page(context, "English", ENGLISH)
    script = _site(context).text("_plugins/papyrus-language-switcher-v1.js")
    assert '"Escape"' in script and "contains(event.target)" in script


@then("the site publishes that script")
def step_script_published(context):
    assert _site(context).exists("_plugins/papyrus-language-switcher-v1.js")


@then('the English "{key}" page\'s switcher needs no script to open or to follow an option')
def step_no_script_needed(context, key):
    switcher = _switcher(context, "English", key)
    assert "<script" not in switcher and "onclick" not in switcher and "<details" in switcher and "href=" in switcher


@then('the {language} "{key}" page\'s skip link says "{words}"')
def step_skip_link(context, language, key, words):
    html = _page(context, language, key)
    assert f'<a class="markus-skip-link" href="#main">{words}</a>' in html, re.findall(r'<a class="markus-skip-link"[^>]*>[^<]*', html)


@then('the {language} "{key}" page dates its card "{shown}"')
def step_card_date(context, language, key, shown):
    html = _page(context, language, key)
    dates = re.findall(r'<article class="markus-card">.*?<time class="markus-time" datetime="[^"]*">([^<]*)</time>', html, re.S)
    assert dates and all(date == shown for date in dates), (dates, key)


@then('the Spanish "{key}" page dates its byline "{shown}"')
def step_byline_date(context, key, shown):
    html = _page(context, "Spanish", key)
    assert f'<p class="markus-byline">{shown}</p>' in html, re.findall(r'<p class="markus-byline">[^<]*', html)


@then('no page of the Spanish edition shows a date as "{iso}"')
def step_no_iso(context, iso):
    site = _site(context)
    for key in site.keys():
        if key.startswith("es/") and key.endswith(".html"):
            assert f">{iso}<" not in site.text(key), key
