"""Steps for features_backend/stories/link-means-both.feature."""
from __future__ import annotations

from pathlib import Path

from behave import then, when

DATA = Path(__file__).resolve().parents[2] / "src" / "papyrus_content" / "data"


def _text(*parts: str) -> str:
    return " ".join(DATA.joinpath(*parts).read_text(encoding="utf-8").split())


@when('I read the "{key}" step of the Story procedure')
def read_step(context, key):
    from papyrus_content.newsroom_process import STEPS

    context.step_text = " ".join(str(value) for step in STEPS if step.key == key for value in vars(step).values() if isinstance(value, str)) if hasattr(STEPS[0], "__dict__") else ""
    if not context.step_text:
        context.step_text = " ".join(str(value) for step in STEPS if step.key == key for value in step)


@then("the step text requires an inline hyperlink in the copy and the stored relation")
def step_both(context):
    text = context.step_text
    assert "inline hyperlink" in text and "stories related link" in text and "never a slug" in text, text[:300]


@then('the "copywriting" skill, the associations reference, the review-associations skill and the "publish" guide each require the hyperlink and the relation')
def docs_both(context):
    for parts in (("skills", "copywriting", "SKILL.md"), ("skills", "reporting", "references", "associations.md"),
                  ("skills", "papyrus-review-associations", "SKILL.md"), ("guides", "publish.md")):
        text = _text(*parts)
        assert "inline hyperlink" in text and "stories related link" in text and "slug" in text, parts
