"""Steps for features_backend/stories/story-rated.feature that read `stories procedure show` output."""
from behave import then


COMMAND_OF_STEP = {"rated": "papyrus stories set-rating", "draft": "papyrus stories save-revision", "publish": "papyrus stories publish"}


@then('the procedure output gives a hint with the command for "{key}"')
def output_suggests(context, key):
    wanted = COMMAND_OF_STEP.get(key, f"--step {key}")
    assert any(line.startswith("hint\t") and wanted in line.split("\t")[2] for line in context.output.splitlines()), context.output


@then("the procedure output says no step is next")
def output_nothing_next(context):
    assert any(line.startswith("next\tnone is due") or line.startswith("next\tnothing") for line in context.output.splitlines()), context.output
