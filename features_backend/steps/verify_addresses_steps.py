"""Steps for features_backend/site/verify-addresses.feature.

The site is a set of stored pages answered through the edge's routing twin (``papyrus_content.edge_routes``), so the id route a deployed site runs is the one checked.
"""

from __future__ import annotations

from behave import given, then, when

from papyrus_content.edge_routes import EdgeFlags, route
from papyrus_content.verify_addresses import pre_switch_from_report, verify_addresses

ORIGIN = "https://news.example"


def _page(canonical: str, version: int = 3) -> bytes:
    return f'<html><head><link rel="canonical" href="{ORIGIN}{canonical}"></head><body></body></html>\n<!-- papyrus-source-version: {version} -->\n'.encode()


def _site(context, by_id: bool, stories: list[tuple[str, str]]) -> None:
    context.site_by_id = by_id
    context.site_pre_switch = []
    context.site_pages = {}
    context.site_redirects = {}
    context.site_fetched = []
    context.site_sitemap = []
    for directory, slug in stories:
        path = f"/{directory}/{slug}/" if by_id else f"/{directory}/"
        context.site_pages[f"/{directory}/index.html"] = _page(path)
        context.site_sitemap.append(path)


def _fetch(context):
    def fetch(url: str) -> tuple[int, bytes]:
        path = url[len(ORIGIN):]
        context.site_fetched.append(path)
        if path in context.site_redirects:
            return context.site_redirects[path], b""
        served = route(path, flags=EdgeFlags(story_address_id=context.site_by_id)).uri
        body = context.site_pages.get(served)
        return (200, body) if body is not None else (404, b"")
    return fetch


def _sitemap(context):
    def read_text(url: str) -> str:
        assert url == f"{ORIGIN}/sitemap.xml", url
        return "<urlset>" + "".join(f"<url><loc>{ORIGIN}{path}</loc></url>" for path in context.site_sitemap) + "</urlset>"
    return read_text


@given('a site addressed by id with the Stories "{first}" slug "{first_slug}" and "{second}" slug "{second_slug}"')
def step_id_site(context, first, first_slug, second, second_slug):
    _site(context, True, [(first, first_slug), (second, second_slug)])


@given('a site addressed by slug with the Story "{directory}"')
def step_slug_site(context, directory):
    _site(context, False, [(directory, "")])


@given('the site redirects "{path}" with status {status:d}')
def step_redirect(context, path, status):
    context.site_redirects[path] = status


@given('the stored page "{directory}" names "{canonical}" as canonical')
def step_old_canonical(context, directory, canonical):
    context.site_pages[f"/{directory}/index.html"] = _page(canonical)


@when("the addresses are verified")
def step_verify(context):
    context.verify_report = verify_addresses(ORIGIN, fetch=_fetch(context), read_text=_sitemap(context))


@then("{count:d} Stories are checked and none fails")
def step_all_pass(context, count):
    report = context.verify_report
    assert report["checked"] == count and report["failed"] == 0 and report["ok"], report


@then("each Story was fetched at its sitemap address, its id address and the id with another slug")
def step_fetched(context):
    for path in context.site_sitemap:
        public_id = path.rstrip("/").split("/")[-2]
        base = path[: path.index(public_id) + len(public_id) + 1]
        for wanted in (path, base, f"{base}not-the-slug-{public_id}/"):
            assert wanted in context.site_fetched, (wanted, context.site_fetched)


@then('the Story "{path}" fails because "{reason}"')
def step_fails(context, path, reason):
    report = context.verify_report
    assert not report["ok"], report
    story = next(story for story in report["stories"] if story["path"] == path)
    assert not story["ok"] and any(reason in problem for problem in story["problems"]), story["problems"]


@then("0 Stories are checked and the check fails saying the site does not address its Stories by id")
def step_nothing(context):
    report = context.verify_report
    assert report["checked"] == 0 and not report["ok"] and "does not address its Stories by id" in report["reason"], report


@then('the verb "{words}" reads only, runs before the site checks and requires --site-url')
def step_verb(context, words):
    from papyrus_content.grammar.system import VERBS

    noun, sub_noun, verb = words.split()
    found = next(item for item in VERBS if (item.noun, item.sub_noun, item.verb) == (noun, sub_noun, verb))
    assert found.writes is False and found.before_site_checks is True and "site-url" in found.required, found


@given('the Story "{directory}" kept its pre-switch page at "{old}"')
def step_pre_switch_page(context, directory, old):
    context.site_pages[f"/{old}/index.html"] = context.site_pages[f"/{directory}/index.html"]
    context.site_pre_switch.append({"publicId": directory.rsplit("/", 1)[-1], "legacyPaths": {"en": f"{old}/index.html"}})


@given('the pre-switch page "{old}" carries version {version:d}')
def step_pre_switch_version(context, old, version):
    canonical = next(path for path in context.site_sitemap if path.startswith("/articles/"))
    context.site_pages[f"/{old}/index.html"] = _page(canonical, version)


@when("the addresses are verified with the pre-switch addresses")
def step_verify_pre_switch(context):
    addresses = pre_switch_from_report({"stories": context.site_pre_switch})   # what record-pre-switch-addresses --json printed
    context.verify_report = verify_addresses(ORIGIN, fetch=_fetch(context), read_text=_sitemap(context), pre_switch=addresses)


@when("the addresses are verified without a list of pre-switch addresses")
def step_verify_skipped(context):
    context.verify_report = verify_addresses(ORIGIN, fetch=_fetch(context), read_text=_sitemap(context), pre_switch=None,
                                             pre_switch_skipped="no --pre-switch-file and the site's published rows could not be read")


@then("{count:d} pre-switch address is checked and none fails")
def step_pre_switch_pass(context, count):
    report = context.verify_report
    assert report["preSwitchChecked"] == count and all(address["ok"] for address in report["preSwitch"]) and report["ok"], report


@then('the pre-switch address "{path}" fails because "{reason}"')
def step_pre_switch_fails(context, path, reason):
    report = context.verify_report
    assert not report["ok"], report
    address = next(address for address in report["preSwitch"] if address["path"] == path)
    assert not address["ok"] and any(reason in problem for problem in address["problems"]), address["problems"]


@then("the report says the pre-switch check was skipped")
def step_skipped(context):
    assert "could not be read" in context.verify_report.get("preSwitchSkipped", ""), context.verify_report
