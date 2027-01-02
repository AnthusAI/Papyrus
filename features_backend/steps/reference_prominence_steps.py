"""Reference prominence: the include, the hook API, re-rendering and privacy (features_backend/site/reference-prominence.feature)."""

from __future__ import annotations

import json
import re
import sys
from datetime import timedelta
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.engine import project_all  # noqa: E402
from papyrus_content.projection.standard import reference_prominence as rp  # noqa: E402
from papyrus_content.projection.standard.prominence_config import ProminenceSettings  # noqa: E402
from procedures.newsroom.tests import reference_prominence_support as support  # noqa: E402


def pairs(text: str) -> dict[str, int]:
    return {key: int(count) for key, count in re.findall(r'"([^"]+)"\s+(\d)', text)}


def names(text: str) -> list[str]:
    return re.findall(r'"([^"]+)"', text)


def started(context, site) -> None:
    context.site = site
    context.add_cleanup(site.cleanup)


@given("a Reference site rated {ratings} whose hook asks page.prominent_references")
def hooked_site(context, ratings: str) -> None:
    context.stars, context.prominence, context.hooks = pairs(ratings), None, True


@given("a Reference site rated {ratings} with listings.prominence")
def configured_site(context, ratings: str) -> None:
    context.stars, context.prominence, context.hooks = pairs(ratings), json.loads(context.text), False


@given("a Reference site rated {ratings}")
def rated_site(context, ratings: str) -> None:
    context.stars, context.prominence, context.hooks = pairs(ratings), None, False


@given("a Reference site with no ratings")
def unrated_site(context) -> None:
    context.stars, context.prominence, context.hooks = {}, None, False


@when("the Reference site is projected")
def projected(context) -> None:
    started(context, support.build(context.stars, prominence=context.prominence, hooks=context.hooks))


@given("the Reference site has been projected")
def has_been_projected(context) -> None:
    projected(context)


@when("the Reference site is projected again seven days later")
def projected_later(context) -> None:
    context.site.projector.clock = lambda: support.AS_OF + timedelta(days=7)
    report = project_all(context.site.context)
    assert report.ok, report.errors


def visible(markup: str) -> str:
    """The markup without the layout rules and the fill script the front carries."""
    return re.sub(r"<(style|script)[^>]*>.*?</\1>", "", markup, flags=re.S)


def front_of(context, path: str) -> dict:
    return support.front(support.main_of(context.site, path))


@then('the Reference page "{path}" is a newspaper front with {keys} in its main column')
def main_column(context, path: str, keys: str) -> None:
    assert [key for _tier, key in front_of(context, path)["main"]] == names(keys), front_of(context, path)


@then('the Reference page "{path}" shows {placements}')
def shows(context, path: str, placements: str) -> None:
    if " only as a brief" in placements:
        key = names(placements)[0]
        block = front_of(context, path)
        assert ("minimum", key) in block["rail"] + block["grid"], block
        assert key not in [found for _tier, found in block["main"]], block
        return
    wanted = re.findall(r'"([^"]+)" as (lead|feature)', placements)
    assert wanted, placements
    main = front_of(context, path)["main"]
    for key, tier in wanted:
        assert (tier, key) in main, (key, tier, main)


@then('the side column of the Reference page "{path}" lists {keys} in that order')
def side_column(context, path: str, keys: str) -> None:
    rail = front_of(context, path)["rail"]
    assert rail == [("minimum", key) for key in names(keys)], rail


@then('no Reference is shown twice on the Reference page "{path}"')
def shown_once(context, path: str) -> None:
    keys = support.KEY.findall(support.main_of(context.site, path))
    assert len(keys) == len(set(keys)), keys


@then('the Reference page "{path}" carries the layout rules once')
def rules_once(context, path: str) -> None:
    text = context.site.text(path)
    assert text.count('<style data-papyrus="prominence">') == 1 and text.count('<script data-papyrus="prominence">') == 1


@then('the Reference page "{path}" is a grid of briefs')
def grid_of_briefs(context, path: str) -> None:
    block = front_of(context, path)
    assert not block["main"] and block["grid"] and all(tier == "minimum" for tier, _key in block["grid"]), block


@then('no Reference on the Reference page "{path}" is drawn larger than a brief')
def nothing_larger(context, path: str) -> None:
    main = visible(support.main_of(context.site, path))
    assert 'data-tier="lead"' not in main and 'data-tier="feature"' not in main and "home-page-tile--" not in main


@then('the Reference page "{path}" draws no newspaper front')
def no_front(context, path: str) -> None:
    text = context.site.text(path)
    assert "papyrus-front" not in text and "data-tier" not in text and 'data-papyrus="prominence"' not in text, path


@then('the Reference page "{path}" carries no dwell window and no tier outside the layout names')
def layout_names_only(context, path: str) -> None:
    main = visible(support.main_of(context.site, path))
    assert not re.search(r"dwell|window|data-tier=\"(?!lead\"|feature\"|minimum\")", main, re.I), "only layout names"


@then('the Markdown twin of the Reference page "{path}" lists the same References as the Reference page "{plain}"')
def same_twin(context, path: str, plain: str) -> None:
    def links(key: str) -> list[str]:
        return re.findall(r"\]\((https://example\.org/[^)]+)\)", context.site.text(key.replace("index.html", "index.md")))
    assert links(path) and links(path) == links(plain), (links(path), links(plain))


@then('the hook list on the Reference page "{path}" is "{lead}" lead, "{feature}" feature, then {briefs} minimum')
def hook_list(context, path: str, lead: str, feature: str, briefs: str) -> None:
    found = re.findall(r'<li data-key="([^"]+)" data-tier="([a-z]+)"', context.site.text(path).split('<ol class="hooked">', 1)[1])
    featured_first = [found_ for found_ in found if found_[1] != "minimum"] + [found_ for found_ in found if found_[1] == "minimum"]
    assert featured_first == [(lead, "lead"), (feature, "feature"), *[(key, "minimum") for key in names(briefs)]], found


@then('the hook list on the Reference page "{path}" leaves out a key the snapshot does not hold')
def hook_leaves_out(context, path: str) -> None:
    assert 'data-key="nobody"' not in context.site.text(path)


@then('the hook list on the Reference page "{path}" names "{key}", given by its key and by its address, once')
def hook_once(context, path: str, key: str) -> None:
    assert context.site.text(path).split('<ol class="hooked">', 1)[1].count(f'data-key="{key}"') == 1


@given("the Reference rule")
def the_rule(context) -> None:
    context.settings = ProminenceSettings()


@then('a page showing "{key}" rated {stars:d} and accepted yesterday has the window pool "{pooled}" {tier}')
def pooled(context, key: str, stars: int, pooled: str, tier: str) -> None:
    assert rp.window_pool([support.record(key, 1, stars=stars)], context.settings, support.AS_OF) == [[pooled, tier]]


@then('a page showing "{key}" rated {stars:d} has an empty window pool')
def empty_pool(context, key: str, stars: int) -> None:
    assert rp.window_pool([support.record(key, 1, stars=stars)], context.settings, support.AS_OF) == []


@then("a pending Reference rated 5 has an empty window pool")
def pending_pool(context) -> None:
    pending = {**support.record("p1", 0, status="recommended"), "stars": 5}
    assert rp.window_pool([pending], context.settings, support.AS_OF) == []
