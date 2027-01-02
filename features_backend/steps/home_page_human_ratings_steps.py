"""The public home page puts rated References first and never prints the rating (features_backend/site/home-page-human-ratings.feature)."""

from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.home_page_snapshot_steps import FixtureClient, document, private_rating, run_snapshot, titled  # noqa: E402
from papyrus_content.home_page.export import EXCLUDED_REFERENCE_FIELDS  # noqa: E402
from procedures.newsroom.tests.standard_frontend_support import FIXTURES, ProjectedSite, fixture_settings  # noqa: E402

PAGES = {
    "by-confidence": '::band{size="bare"}\n::include{kind="references" select="confident" count="12"}\n',
    "suggested": '::band{size="bare"}\n::include{kind="references" select="recommended" count="12"}\n',
    "newest": '::band{size="bare"}\n::include{kind="references" select="recent" count="12"}\n',
    "weekly": '::band{size="bare"}\n::include{kind="references" select="recent" bucket="week" count="12"}\n',
    "daily": '::band{size="bare"}\n::include{kind="references" select="recent" bucket="day" count="12"}\n',
    "confident-weekly": '::band{size="bare"}\n::include{kind="references" select="confident" bucket="week" count="12"}\n',
}
AS_OF = date(2026, 10, 31)   # the UTC day rolling buckets count back from, fixed so the scenarios do not depend on today
PRIVATE_SENTINELS = ("starRating", "starRatedAt", "starRatedBy", "editor-who-rated@example.test", "2026-10-31T09:00:00.000Z")


def build_site(context, pages: dict[str, str]) -> None:
    settings = fixture_settings("flat")
    settings["homePage"] = {"references": {"corpus": "knowledge-corpus-example", "defaultCount": 12}}
    settings["pages"] = [{"id": name, "path": name, "title": name.title(), "description": name, "dependsOn": [], "source": f"pages/{name}.md"} for name in pages]
    context.client = FixtureClient()
    context.build_error = None
    context.reports = []
    context.base_path = ""
    try:
        context.site = ProjectedSite(settings=settings, content=FIXTURES / "flat" / "content", clock=lambda: AS_OF, extra_files={f"pages/{name}.md": text for name, text in pages.items()})
    except (AssertionError, ValueError) as error:
        context.build_error = str(error)
        return
    context.add_cleanup(context.site.cleanup)


def rate(context, title: str, stars: int) -> None:
    rows = [row for row in context.client.rows() if row["title"].startswith(title)]
    assert len(rows) == 1, (title, [row["title"] for row in context.client.rows()])
    rows[0].update({"starRating": stars, "starRatedAt": "2026-10-31T09:00:00.000Z", "starRatedBy": "editor-who-rated@example.test"})


@given("a home-page site whose pages place confident, recommended, recent, weekly, daily and weekly confident grids")
def site_with_every_grid(context) -> None:
    build_site(context, PAGES)
    assert context.build_error is None, context.build_error


@given('a home-page site with a page whose references include has the bucket "{bucket}"')
def site_with_a_bad_bucket(context, bucket: str) -> None:
    build_site(context, {"bad": f'::band{{size="bare"}}\n::include{{kind="references" select="recent" bucket="{bucket}" count="3"}}\n'})


@given("the day of the render is {day}")
def day_of_the_render(context, day: str) -> None:
    context.site.projector.clock = lambda: date.fromisoformat(day)


@given("editors rated these References: {ratings}")
def editors_rated(context, ratings: str) -> None:
    for title, count in re.findall(r'"([^"]+)"\s+(\d)', ratings):
        rate(context, title, int(count))


@given('a person chose "{title}", nobody rated it and the Cyclotron never predicted it')
def person_chose_unpredicted(context, title: str) -> None:
    entries = [entry for entry in context.client.fixture["references"] if entry["row"]["title"].startswith(title)]
    assert len(entries) == 1, title
    row = entries[0]["row"]
    assert row["curationStatus"] == "accepted", row["curationStatus"]
    row.update({"curationActorKind": "human", "starRating": None})
    for name in ("predictedAcceptProbability", "predictionDecidedAt"):
        row.pop(name, None)
    entries[0]["relations"] = []   # no decision either


@given("the home-page-snapshot task has run")
def snapshot_has_run(context) -> None:
    run_snapshot(context)
    context.before = document(context)
    context.before_ratings = {key: standing.rating for key, standing in context.state_store.state.entries.items()}


@when('an editor rates "{title}" {stars:d} stars and the home-page-snapshot task runs again')
def rate_and_run_again(context, title: str, stars: int) -> None:
    rate(context, title, stars)
    context.site.writer.operations.clear()
    run_snapshot(context)


@then('the private state holds {stars:d} stars for the record titled "{title}"')
def state_has_stars(context, title: str, stars: int) -> None:
    assert private_rating(context, title) == stars, titled(context, title)


@then('the private state holds no stars for the record titled "{title}"')
def state_has_no_stars(context, title: str) -> None:
    assert private_rating(context, title) is None, titled(context, title)


@then("no record in the file has a star count, and the file does not list stars among its fields")
def no_stars_in_the_file(context) -> None:
    assert "stars" not in document(context)["fields"], document(context)["fields"]
    for record in document(context)["references"]:
        assert "stars" not in record, record


@when('an editor clears the rating of "{title}" and the home-page-snapshot task runs again')
def clear_and_run_again(context, title: str) -> None:
    rows = [row for row in context.client.rows() if row["title"].startswith(title)]
    assert len(rows) == 1
    rows[0].update({"starRating": None, "starRatedAt": None, "starRatedBy": None})
    context.site.writer.operations.clear()
    run_snapshot(context)


@then("no record in the file names who rated or when")
def no_rater_in_records(context) -> None:
    for record in document(context)["references"]:
        assert not [name for name in record if "star" in name.lower() or "rated" in name.lower()], record
        assert not set(record) & set(EXCLUDED_REFERENCE_FIELDS), record


@then("no file the site holds mentions who rated or when")
def no_rater_anywhere(context) -> None:
    for name, content in context.site.tree.items():
        for sentinel in PRIVATE_SENTINELS:
            assert sentinel.encode() not in content, f"{name} mentions {sentinel}"


@then("every record has a rank that is a position in the shared order, from 1 to the number of records")
def ranks_are_positions(context) -> None:
    records = document(context)["references"]
    assert sorted(record["rank"] for record in records) == list(range(1, len(records) + 1)), [record["rank"] for record in records]


@given("the task has written the site's public file")
def public_file_written(context) -> None:
    run_snapshot(context)


@given("the site cannot find the private ratings")
def site_without_ratings(context) -> None:
    from papyrus_content.home_page.runtime import ratings_reader_from_environment

    context.site.projector.attach_reference_ratings(ratings_reader_from_environment({}))   # a local build: no lock table, no backend name


@given("the private ratings hold only the first Reference of the file")
def ratings_of_another_file(context) -> None:
    first = document(context)["references"][0]["key"]
    context.site.projector.attach_reference_ratings(lambda: {first: None})


@when("the pages are projected again")
def pages_projected_again(context) -> None:
    from papyrus_content.projection.engine import project_all

    context.refusal = None
    try:
        report = project_all(context.site.context)
        context.refusal = "; ".join(report.errors) if not report.ok else None
    except ValueError as error:
        context.refusal = str(error)


@then('the projection stops, saying the private ratings "{problem}" and naming "{command}"')
def projection_refused(context, problem: str, command: str) -> None:
    assert context.refusal is not None, "the pages were written without the ratings"
    assert problem in context.refusal and command in context.refusal, context.refusal


@then("the public file of the Reference site carries no star count")
def reference_site_file_has_no_stars(context) -> None:
    import json

    text = context.site.text("_data/home-page/references.json")
    assert '"stars"' not in text and "starRating" not in text, text[:300]
    assert all("stars" not in record for record in json.loads(text)["references"])


@then("the only differences in the file are the ranks of the References that moved")
def only_rank_differs(context) -> None:
    def comparable(snapshot: dict) -> list[dict]:
        return [{key: value for key, value in record.items() if key != "rank"} for record in snapshot["references"]]

    assert comparable(document(context)) == comparable(context.before)


@then('the private state holds {stars:d} stars for "{title}" where it held {before} before')
def state_changed(context, title: str, stars: int, before: str) -> None:
    assert private_rating(context, title) == stars
    assert context.before_ratings[titled(context, title)["key"]] == (None if before == "none" else int(before)), context.before_ratings


@then("the file was not written again")
def file_not_written(context) -> None:
    assert context.report["written"] == [], context.report


@then("the pages that read the file were drawn again")
def pages_drawn_again(context) -> None:
    assert context.report["rewritten"], context.report


@then('the build failed saying "{first}" and "{second}" and "{third}"')
def build_failed_three(context, first: str, second: str, third: str) -> None:
    assert context.build_error is not None, "the build succeeded"
    for text in (first, second, third):
        assert text in context.build_error, context.build_error


@then('the file keeps "{title}" at rank {rank:d}')
def keeps_rank(context, title: str, rank: int) -> None:
    found = [record for record in document(context)["references"] if record["title"] == title]
    assert found and found[0]["rank"] == rank, found

