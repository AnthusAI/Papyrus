"""Project a published story through the standard site hooks and Markus includes."""
import dataclasses
import json
import sys
from pathlib import Path

from behave import given, then, when
from lxml import html

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from features_backend.fixtures.spime_page import opened_history
from procedures.newsroom.tests.standard_frontend_content_support import DirectorySite, item, settings


@given("an existing article whose project cost was corrected after history rollout")
def given_story(context):
    context.spime_rows = [
        dict(kind="correction", occurredAt="2026-12-10T09:00:00.000Z", eventKey="2026-12-10T09:00:00.000Z#correct-1",
             operationId="correct-1", visibility="public", previousPublishedVersionId="v1", publishedVersionId="v4",
             affectedVersionIds=["v1"], affectedPublishedVersionNumbers=[1], publicReason="The approved expenditure was verified.", publicApprovalLabel=None,
             publicEvidence=[{"label": "Town budget", "url": "https://town.example/budget"}],
             provenance={"actorKind": "agent", "executionMode": "autonomous", "agentProduct": "Recorder", "agentVendor": "Studio",
                         "modelName": "Editor", "modelVersionStatus": "unavailable", "actorSub": "private-principal"}),
        dict(kind="correction", visibility="private", operationId="never-public", occurredAt="2026-12-11T09:00:00.000Z",
             publicReason="private correction", previousPublishedVersionId="never-published", publishedVersionId="v4"),
        dict(kind="rating", visibility="public", operationId="rate", occurredAt="2026-12-12T09:00:00.000Z", before=1, after=5),
        dict(kind="note", visibility="private", operationId="note", occurredAt="2026-12-13T09:00:00.000Z", publicReason="private note"),
    ]


@given("the editor has suppressed the older version and its picture")
def suppression(context):
    context.spime_rows.append(dict(kind="suppression", visibility="private", suppressedVersionIds=["v1"], suppressedAssetIds=["photo1"],
                                   occurredAt="2026-12-14T09:00:00.000Z", operationId="hold"))


@given("the correction has never been published")
def no_public_changes(context):
    context.spime_rows[0]["visibility"] = "private"


@given("the article was first published earlier on the day of its correction")
def published_on_correction_day(context):
    context.published_at = "2026-12-10T06:00:00.000Z"


@then("the page shows no updated date")
def no_updated_date(context):
    assert not context.spime_page.xpath('//time[@class="spime-updated-date"]')
    assert "Updated" not in context.spime_page.xpath('string(//body)').replace("Story details updated", "")


def project(context, *, include, include_attributes='mode="summary"'):
    from papyrus_content.projection.directory_source import DirectoryContentSource
    from papyrus_content.projection.standard.projector import StandardMarkusProjector
    from papyrus_content.projection.spimes import build_public_spime, PublicActor, SpimeMedia, SpimeVersion
    hook = {} if include else {"hooks.py": 'def page_body(page):\n    if page.kind == "item":\n        return page.fragment + page.story_updated_date() + page.story_spime(mode="detailed")\n'}
    body = "Read the published story."
    if include:
        body += f'\n\n::include{{kind="spime" {include_attributes}}}\n\n::include{{kind="story-updated"}}\n'
    site = DirectorySite(settings(**({"hooks": "hooks.py"} if hook else {})), [item("town", body=body)], hook)
    context.add_cleanup(site.cleanup)
    source = DirectoryContentSource(site.content)
    index = source.site_index()
    summary = dataclasses.replace(index.items[0], published_at=getattr(context, "published_at", "2026-11-19T10:00:00.000Z"), lineage_id="town")
    versions = {
        "v1": SpimeVersion(1, "Town budget", '## The cost\n\nIt cost **$1.5 million**.\n\n::image{src="assets/before.jpg" alt="Old estimate"}',
                           {"assets/before.jpg": SpimeMedia("photo1", "/history-media/old.webp")}),
        "v4": SpimeVersion(4, "Town budget", '## The cost\n\nIt cost **$150,000**.\n\n::image{src="assets/after.jpg" alt="Correct estimate"}',
                           {"assets/after.jpg": SpimeMedia("photo2", "/history-media/new.webp")}),
    }
    if getattr(context, "lost_picture", False):
        versions["v1"] = dataclasses.replace(versions["v1"], body_markus="![Yesterday](https://media.example/changes.jpg)", media={})
    if getattr(context, "reused_picture", False):
        versions["v4"] = dataclasses.replace(versions["v4"],
            media={"assets/after.jpg": SpimeMedia("photo1", "/another-copy/historical.webp")})
    if getattr(context, "night_cover", False):
        from papyrus_content.projection.spimes import published_spime_version
        for number, side in ((1, "old"), (4, "new")):
            versions[f"v{number}"] = published_spime_version({
                "versionNumber": number, "headline": "Town project", "bodyMarkus": "The same text.",
                "metadata": {"frontMatterYaml": f"cover: same-day.webp\ncoverDark: {side}-night.webp"}},
                media={"same-day.webp": SpimeMedia("day", "/history/day.webp"),
                       f"{side}-night.webp": SpimeMedia(side, f"/history/{side}.webp")})
    if getattr(context, "cover_with_evidence", False):
        from papyrus_content.projection.spimes import published_spime_version
        for number, side, record in (
            (1, "old", {"srcPath": "old.webp", "credit": "Archive photographer", "approvedBy": "Private approver", "approvedAt": "2026-11-02"}),
            (4, "new", {"srcPath": "new.webp", "credit": "City photographer", "approvedBy": "Private account",
                        "approvedAt": "2026-12-09", "publicApprovalLabel": "A. Editor"}),
        ):
            path = f"{side}.webp"
            versions[f"v{number}"] = published_spime_version({
                "versionNumber": number, "headline": "Town project", "bodyMarkus": "The same text.",
                "metadata": {"projection": {"frontMatter": {"cover": path, "coverImage": record}}},
            }, media={path: SpimeMedia(side, f"/history/{path}")})
    if getattr(context, "cover_replaced_in_place", False):
        for number, side in ((1, "old"), (4, "new")):
            versions[f"v{number}"] = dataclasses.replace(
                versions[f"v{number}"], cover_src="cover.webp", body_markus="The same text.",
                media={"cover.webp": SpimeMedia(side, f"/history/{side}.webp",
                                               PublicActor("autonomous", product="Image desk", model="Cover artist") if side == "new" else None)},
            )
    if getattr(context, "repeated_paragraph", False):
        from papyrus_content.projection.spimes import withdrawn_text_hashes
        first = dataclasses.replace(versions["v1"], body_markus="The confidential source was **Alice Gray**.")
        corrected = dataclasses.replace(versions["v4"], body_markus="The source requested anonymity.")
        context.spime_rows.append({"kind": "suppression", "suppressedTextHashes": list(withdrawn_text_hashes(first, corrected))})
        versions.update(v1=first, v4=corrected, v5=dataclasses.replace(corrected, number=5, body_markus="The confidential source was *Alice Gray*."))
        context.spime_rows.append(dict(kind="revision_published", visibility="public", operationId="later", occurredAt="2026-12-18T12:00:00Z",
                                       previousPublishedVersionId="v4", publishedVersionId="v5"))
    if getattr(context, "table_alignment", False):
        for version_id, alignment in (("v1", ":---"), ("v4", "---:")):
            versions[version_id] = dataclasses.replace(versions[version_id], body_markus=f"|Authorized expenditure|\n|{alignment}|\n|$20|")
    if getattr(context, "unnumbered_before", False):
        versions["v1"] = dataclasses.replace(versions["v1"], number=None)
    snapshots = {(ref, "snapshot-" + ref): version for ref, version in versions.items()}
    for row in context.spime_rows:
        for source_key, snapshot_key in (("previousPublishedVersionId", "previousSnapshotId"), ("publishedVersionId", "publishedSnapshotId")):
            if row.get(source_key) in versions:
                row[snapshot_key] = "snapshot-" + row[source_key]
    if getattr(context, "same_item_id", False):
        snapshots = {("one", "old-snapshot"): versions["v1"], ("one", "new-snapshot"): versions["v4"]}
        row = context.spime_rows[0]
        row.update(previousPublishedVersionId="one", publishedVersionId="one", previousSnapshotId="old-snapshot", publishedSnapshotId="new-snapshot",
                   versionProvenance=row["provenance"], provenance={"actorKind": "person", "publicDisplayName": "Town desk"})
    reads = []
    def load_snapshot(ref, digest):
        reads.append((ref, digest))
        return snapshots[(ref, digest)]
    def load_spime(story):
        return build_public_spime(story, context.spime_rows, rollout_at="2026-12-08T10:00:00.000Z", current_public_version=6, load_snapshot=load_snapshot)
    index = dataclasses.replace(index, items=(summary,), load_spime=load_spime)
    live = dataclasses.replace(source.load_item(summary.item_id), summary=summary)
    projector = StandardMarkusProjector.from_static_directory(site.static, environ=site.environ)
    result = projector.item_pages(live, index)
    context.projected_spime = result
    context.history_robots = projector.static_files()["robots.txt"].decode()
    context.public_html = next(v.decode() for k,v in result.items() if k.endswith(".html"))
    context.spime_page = opened_history(context.public_html, result.__getitem__)
    context.spime_reads = reads


@then("the article sends only the history control and the current story")
def article_shell(context):
    article = html.fromstring(context.public_html)
    assert article.xpath('//details[@class="spime"][@data-spime-url]')
    assert not article.xpath('//details[@class="spime"]//ol')
    assert "$1.5 million" not in article.text_content()
    assert "/history/" not in context.public_html


@then("the history delivers a small timeline and separately requested comparisons")
def separate_comparison(context):
    article = html.fromstring(context.public_html)
    timeline_path, = article.xpath('//details[@class="spime"]/@data-spime-url')
    timeline = json.loads(context.projected_spime[timeline_path.lstrip("/")])["html"]
    timeline_html = html.fragment_fromstring(timeline, create_parent=True)
    assert "$1.5 million" not in timeline
    path, = timeline_html.xpath('//details[@id="spime-correct-1"]/@data-spime-url')
    comparison = json.loads(context.projected_spime[path.lstrip("/")])["html"]
    assert "$1.5 million" in comparison
    assert "/history-media/" in comparison


@then("the dedicated history path is excluded for general and named search crawlers")
def history_crawl_policy(context):
    assert "User-agent: *\nAllow: /\nDisallow: /_story-history/" in context.history_robots
    from papyrus_content.projection.standard.sitemap import robots_text
    from papyrus_content.projection.standard.environment import SiteEnvironment

    robots = robots_text("single", SiteEnvironment(True, None), ("", "User-agent: Googlebot", "Allow: /"), history_path="/news/_story-history/")
    assert "User-agent: Googlebot\nAllow: /\nDisallow: /news/_story-history/" in robots
    grouped = robots_text(
        "single", SiteEnvironment(True, "https://example.org"),
        ("", "User-agent: Googlebot", "Allow: /", "", "User-agent: Google-Extended", "Allow: /", ""),
        history_path="/_story-history/",
    )
    assert grouped == (
        "User-agent: *\nAllow: /\nDisallow: /_story-history/\n"
        "\nUser-agent: Googlebot\nAllow: /\nDisallow: /_story-history/\n"
        "\nUser-agent: Google-Extended\nAllow: /\nDisallow: /_story-history/\n"
        "\nSitemap: https://example.org/sitemap.xml\n"
    ), grouped


@when("its publisher projects the detailed history and updated date on the article")
def detailed(context):
    project(context, include=False)


@when("its publisher projects the summary include in its Markus story layout")
def compact(context):
    project(context, include=True)


@when('its publisher sets the "{mode}" history include expanded to "{expanded}"')
def explicit_disclosure(context, mode, expanded):
    project(context, include=True, include_attributes=f'mode="{mode}" expanded="{expanded}"')


@then('the history panel starts "{state}" and the correction starts collapsed')
def initial_disclosure(context, state):
    history, = context.spime_page.xpath('//details[@class="spime"]')
    assert ("open" in history.attrib) == (state == "expanded")
    correction, = history.xpath('.//details[@id="spime-correct-1"]')
    assert "open" not in correction.attrib


@then("the dated correction identifies the affected version and its autonomous AI editor")
def has_action(context):
    p = context.spime_page
    assert p.xpath('//details[@class="spime"][@open]//details[@id="spime-correct-1" and not(@open)]')
    assert "Version 4" in p.xpath('//details[@id="spime-correct-1"]/summary')[0].text_content()
    for required in ("Autonomous AI", "Version 1", "Recorder", "Editor", "Model version unavailable", "Town budget"):
        assert required in p.text_content(), required
    assert not p.xpath('//a[@href="#spime-correct-1"]')
    assert p.xpath('//a[@href="https://town.example/budget"]')
    assert "private-principal" not in context.public_html


@then("the reader can compare the typeset words and the two retained pictures")
def has_comparison(context):
    p = context.spime_page
    assert p.xpath('//strong[text()="$1.5 million"]') and p.xpath('//strong[text()="$150,000"]')
    assert p.xpath('//img[@src="/history-media/old.webp"]') and p.xpath('//img[@src="/history-media/new.webp"]')


@then("the private rating, draft and note stay out of the public page and its update date")
def no_private(context):
    p = context.spime_page
    assert p.xpath('//time[@class="spime-updated-date" and starts-with(@datetime,"2026-12-10")]')
    for secret in ("private note", "private correction", "never-published", "2026-12-12", "2026-12-13"):
        assert secret not in context.public_html, secret


@then("the dated correction is still reachable and the old wording and image are absent")
def redacted(context):
    assert context.spime_page.xpath('//*[@id="spime-correct-1"]')
    for secret in ("$1.5 million", "old.webp", "Old estimate"):
        assert secret not in context.public_html
    assert all(ref != "v1" for ref, _ in context.spime_reads)
    assert "Affected: Version 1" in context.spime_page.text_content()


@then("the compact history identifies the correction and omits the expanded comparison")
def no_body(context):
    assert context.spime_page.xpath('//details[@id="spime-correct-1"]')
    assert not context.spime_page.xpath('//a[@href="#spime-correct-1"]')
    assert "$1.5 million" not in context.public_html


@then("only original publication is visible and there is no updated date")
def baseline(context):
    assert "This is published version 6." in context.spime_page.text_content()
    assert context.spime_page.xpath('//li[@id="spime-publication"]/strong[text()="First published"]')
    assert not context.spime_page.xpath('//a[@href="#spime-publication"]')
    assert context.spime_page.xpath('//details[@class="spime"]//time[starts-with(@datetime,"2026-11-19")]')
    assert not context.spime_page.xpath('//time[@class="spime-updated-date"]')


@given("the editor has withdrawn only the old picture by its retained identity")
def reused_picture(context):
    context.reused_picture = True
    context.spime_rows.append(dict(kind="suppression", visibility="private", suppressedAssetIds=["photo1"],
                                   occurredAt="2026-12-14T09:00:00.000Z", operationId="withdraw-media"))


@then("the dated correction is still reachable and all appearances of the withdrawn picture are withheld")
def withdrawn_picture(context):
    assert context.spime_page.xpath('//*[@id="spime-correct-1"]')
    assert "Historical material withheld." in context.spime_page.text_content()
    for old_text in ("old.webp", "historical.webp", "Old estimate", "Correct estimate"):
        assert old_text not in context.public_html


@given("the historical cover has no retained rendition")
def missing_media(context):
    context.lost_picture = True


@then("the comparison identifies the unavailable image and does not request the live URL")
def unavailable_image(context):
    assert "Historical picture unavailable." in context.spime_page.text_content()
    assert "https://media.example/changes.jpg" not in context.public_html

@given("only the night variant of the published cover has changed")
def night_cover(context):
    context.night_cover = True


@then("both versions retain their night cover and the same day illustration")
def two_night_covers(context):
    for label, source in (("before", "old"), ("after", "new")):
        side = context.spime_page.xpath(f'//section[@class="spime-{label}"]')[0]
        assert side.xpath(f'.//picture/source[@srcset="/history/{source}.webp"]')
        assert side.xpath('.//picture//img[@src="/history/day.webp"]')
        assert "The same text." not in side.text_content()

@given("a later snapshot repeats a paragraph removed by the suppression decision")
def repeated_paragraph(context):
    context.repeated_paragraph = True


@then("the later comparison also withholds that paragraph")
def all_paragraphs_withheld(context):
    assert "Alice" not in context.public_html
    assert context.spime_page.xpath('//*[@id="spime-later"]//*[text()="Historical material withheld."]')


@given("the two snapshots share an item identifier and a person published an AI edit")
def two_snapshots(context):
    context.same_item_id = True


@then("the comparison reads both exact snapshots and credits publication and editing separately")
def has_edit_credit(context):
    has_comparison(context)
    assert "Human editor · Town desk" in context.spime_page.text_content()
    assert "Edited by Autonomous AI · Studio · Recorder" in context.spime_page.text_content()
    assert set(context.spime_reads) == {("one", "old-snapshot"), ("one", "new-snapshot")}

@given("the editor only changes the table's number column from left to right alignment")
def aligned_table(context):
    context.table_alignment = True


@then("opening the comparison shows the same figures aligned differently in the two versions")
def compare_typesetting(context):
    for side, alignment in (("before", "left"), ("after", "right")):
        assert context.spime_page.xpath(f'//section[@class="spime-{side}"]//td[@style="text-align:{alignment}"][text()="$20"]')


@given("an opted-in published story initially has no history available")
def history_delta_setup(context):
    from papyrus_content.projection.directory_source import DirectoryContentSource
    from papyrus_content.projection.engine import ProjectionContext, project_all
    from papyrus_content.projection.standard.projector import StandardMarkusProjector
    from papyrus_content.projection.writers import LocalDirectoryWriter

    class Source(DirectoryContentSource):
        history = None

        def load_spime(self, summary):
            return self.history

        def site_index(self):
            return dataclasses.replace(super().site_index(), load_spime=self.load_spime)

    site = DirectorySite(settings(), [item("town", body='Read the budget.\n\n::include{kind="spime"}\n')])
    context.add_cleanup(site.cleanup)
    source = Source(site.content)
    projector = StandardMarkusProjector.from_static_directory(site.static, environ=site.environ)
    ctx = ProjectionContext(source=source, projector=projector, writer=LocalDirectoryWriter(site.out))
    assert not project_all(ctx).errors
    summary, = source.site_index().items
    key, *_ = projector.item_page_paths(summary)
    assert "papyrus-spime.css" not in site.text(key) and not (site.out / "css/papyrus-spime.css").exists()
    context.delta = site, ctx, summary, key


@when("a public history event queues the same item for projection")
def history_delta_project(context):
    from papyrus_content.projection.engine import project as project_one
    from papyrus_content.projection.spimes import PublicActor, PublicEvent, PublicStorySpime
    site, ctx, summary, key = context.delta
    at = "2026-12-10T12:00:00Z"
    ctx.source.history = PublicStorySpime("2026-12-01T12:00:00Z", None,
        (PublicEvent("public_metadata_changed", at, "related", PublicActor("unrecorded")),), at)
    report = project_one(ctx, summary.item_id)
    assert not report.errors and key in report.written


@then("the article gets its dated entry and content-versioned history stylesheet")
def history_delta_style(context):
    import hashlib
    site, ctx, summary, key = context.delta
    css = (site.out / "css/papyrus-spime.css").read_bytes()
    digest = hashlib.sha256(css).hexdigest()[:16]
    page = site.text(key)
    assert f'/css/papyrus-spime.css?v={digest}' in page
    assert opened_history(page, site.text).xpath('//*[@id="spime-related"]//time[starts-with(@datetime, "2026-12-10")]')
    assert ctx.source.published_item(summary.item_id).summary.version_number == summary.version_number


@then("the next build picks up a changed history stylesheet without a story edit")
def history_delta_stylesheet_refresh(context):
    from unittest.mock import patch
    from papyrus_content.projection.engine import project as project_one
    from papyrus_content.projection.standard import projector as standard
    site, ctx, summary, key = context.delta
    original = site.text(key)
    asset = "papyrus-spime.css"
    newer = (standard.ASSET_DIRECTORY / asset).read_bytes() + b"\n/* new release */\n"
    (site.work / asset).write_bytes(newer)
    (site.work / "papyrus-spime.js").write_bytes((standard.ASSET_DIRECTORY / "papyrus-spime.js").read_bytes())
    ctx.projector = standard.StandardMarkusProjector.from_static_directory(site.static, environ=site.environ)
    with patch.object(standard, "ASSET_DIRECTORY", site.work):
        report = project_one(ctx, summary.item_id)
    assert not report.errors and site.text(key) != original
    assert (site.out / "css" / asset).read_bytes() == newer
    history_delta_style(context)


@given("a public comparison has been served from its own URL")
def comparison_already_served(context):
    from papyrus_content.projection.engine import project as project_one
    from papyrus_content.projection.spimes import PublicActor, PublicEvent, PublicStorySpime

    site, ctx, summary, key = context.delta
    at = "2026-12-10T12:00:00Z"
    event = PublicEvent("public_metadata_changed", at, "related", PublicActor("unrecorded"), related_link=(True, False))
    ctx.source.history = PublicStorySpime("2026-12-01T12:00:00Z", None, (event,), at)
    assert project_one(ctx, summary.item_id).ok
    article = html.fromstring(site.text(key))
    timeline, = article.xpath('//details[@class="spime"]/@data-spime-url')
    body = json.loads(site.text(timeline.lstrip("/")))["html"]
    target, = html.fragment_fromstring(body, create_parent=True).xpath('//*[@id="spime-related"]/@data-spime-url')
    context.history_target = target.lstrip("/")
    assert "Related link" in site.text(context.history_target)


@when('the editor withholds the comparison and the publisher refreshes "{scope}"')
def refresh_with_suppression(context, scope):
    from papyrus_content.projection.engine import project as project_one, project_all, project_item_pages

    _, ctx, summary, _ = context.delta
    history = ctx.source.history
    event, = history.events
    ctx.source.history = dataclasses.replace(history, events=(dataclasses.replace(event, withheld=True, related_link=None),))
    if scope == "the story":
        report = project_one(ctx, summary.item_id)
    elif scope == "all item pages":
        report = project_item_pages(ctx)
    else:
        report = project_all(ctx)
    assert report.ok and context.history_target in report.deleted


@then("the dated entry remains and its previous comparison URL is gone")
def withheld_comparison_url(context):
    site, _, _, key = context.delta
    assert not (site.out / context.history_target).exists()
    reader = opened_history(site.text(key), site.text)
    entry, = reader.xpath('//*[@id="spime-related"]')
    assert "Historical material withheld." in entry.text_content()
    assert entry.xpath('.//time[starts-with(@datetime, "2026-12-10")]')
    assert "data-spime-url" not in entry.attrib


@given("the old publication's snapshot has no verified public version number")
def unnumbered_before(context):
    context.unnumbered_before = True
    context.spime_rows[0].pop("affectedPublishedVersionNumbers")


@then("the reader sees the earlier words under an unnumbered Before heading")
def has_unnumbered_heading(context):
    p = context.spime_page
    assert p.xpath('//section[@class="spime-before"]/h4/text()') == ["Before"]
    assert p.xpath('//section[@class="spime-after"]/h4/text()') == ["After · Version 4"]
    assert p.xpath('//section[@class="spime-before"]//strong[text()="$1.5 million"]')


@given("the published cover has new retained bytes at the same address")
def same_address_cover_replaced(context):
    context.cover_replaced_in_place = True


@then('the collapsed update is labeled "{label}"')
def collapsed_image_label(context, label):
    summaries = context.spime_page.xpath('//details[@class="spime"]//details[not(@open)]/summary')
    assert any(label in summary.text_content() for summary in summaries)


@then("the expanded update identifies the recorded uploader separately")
def image_uploader(context):
    detail, = context.spime_page.xpath('//details[@id="spime-correct-1"]')
    assert "Headline image uploaded by Autonomous AI · Image desk · Cover artist" in detail.text_content()
    assert "Studio · Recorder · Editor" in detail.text_content()
    assert "private-principal" not in detail.text_content()


@given("the published cover changes with public credit and approval")
def cover_with_public_evidence(context):
    context.cover_with_evidence = True


@then("the cover comparison shows its public evidence without exposing newsroom approval")
def cover_comparison_evidence(context):
    detail, = context.spime_page.xpath('//details[@id="spime-correct-1"]')
    captions = " ".join(node.text_content() for node in detail.xpath(".//figcaption"))
    assert "Archive photographer" in captions and "City photographer" in captions
    assert "Approved by A. Editor" in captions
    assert "Private approver" not in captions and "Private account" not in captions
    assert all(b"Private approver" not in content and b"Private account" not in content
               for content in context.projected_spime.values())


@given("the retained headline image has been withheld")
def withhold_cover_evidence(context):
    context.spime_rows.append({"kind": "suppression", "suppressedAssetIds": ["new"]})


@then("the public history omits the withheld image credit and approval")
def no_withheld_cover_evidence(context):
    payloads = b"".join(context.projected_spime.values())
    assert b"Historical material withheld." in payloads
    assert b"City photographer" not in payloads and b"A. Editor" not in payloads
