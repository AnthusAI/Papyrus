"""Steps for cover-in-front-matter.feature: the Story's source as the standard front end draws its page, with no site and no AWS."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.projection.standard.markdown import with_front_matter_cover  # noqa: E402

TEXT = "# Budget\n\nThe council voted.\n"


@given('a Story whose front matter records the cover "{src}" with its dark twin and the credit "{credit}"')
def recorded_cover(context, src, credit):
    context.front = {"title": "Budget", "image": src, "imageDark": src.replace(".png", ".dark.png"), "imageAlt": "A budget chart", "coverImage": {"srcPath": src, "credit": credit}}
    context.body = TEXT


@given('a Story whose front matter has only the card picture "{src}"')
def card_picture(context, src):
    context.front = {"title": "Budget", "image": src}
    context.body = TEXT


@given("the Story's text has no image line")
def no_image_line(context):
    assert "::image" not in context.body


@given('the Story\'s text already draws "{src}"')
def text_draws(context, src):
    context.body = f'# Budget\n\n::image{{src="{src}" alt="A budget chart"}}\n\nThe council voted.\n'


@when("the page's source is made")
def page_source(context):
    import yaml

    context.source = with_front_matter_cover(f"---\n{yaml.safe_dump(context.front)}---\n{context.body}", context.front)


@then('the page draws the cover "{src}" once, first, with its dark twin and the credit "{credit}"')
def drawn_first(context, src, credit):
    body = context.source.split("\n---\n", 1)[1].lstrip("\n")
    assert body.count("::image") == 1 and body.startswith("::image{"), body
    first = body.splitlines()[0]
    assert f'src="{src}"' in first and f'srcDark="{src.replace(".png", ".dark.png")}"' in first and f'credit="{credit}"' in first and 'alt="A budget chart"' in first, first


@then('the page draws the cover "{src}" once, where the text had it')
def drawn_where_it_was(context, src):
    assert context.source.count("::image") == 1 and context.source.split("\n---\n", 1)[1].lstrip("\n") == context.body, context.source


@then("the page source is the text as written")
def as_written(context):
    assert context.source.split("\n---\n", 1)[1] == context.body, context.source
