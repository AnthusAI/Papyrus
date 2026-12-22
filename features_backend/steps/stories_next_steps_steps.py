"""Reading `papyrus stories procedure show` output: a step is still to do while its state is open ("not_done") or stale."""
from __future__ import annotations

from behave import then

STILL_TO_DO = ("not_done", "open", "stale")


def _states(context) -> dict[str, str]:
    return {line[1]: line[2] for line in (row.split("\t") for row in context.output.splitlines()) if line[:1] == ["step"] and len(line) > 2}


@then('the next-steps output lists "{key}" as still to do')
def lists_still_to_do(context, key):
    assert _states(context).get(key) in STILL_TO_DO, context.output


@then('the next-steps output does not list "{key}" as still to do')
def not_still_to_do(context, key):
    assert _states(context).get(key) not in STILL_TO_DO, context.output


@then('the next-steps output lists "{key}" only as published before the step existed')
def only_historic(context, key):
    """The step reads as the records show it, and the one line that lists it as open says it is not required of the published record."""
    lines = [row.split("\t") for row in context.output.splitlines() if row.split("\t")[:2] == ["open", key]]
    assert lines and all(line[-1] == "published before this step existed" for line in lines), context.output


@then('the checklist library refuses the step "{key}" marked done saying "{text}"')
def library_refuses(context, key, text):
    """The site's refusal is longer than the 500 characters the command line shows, so the whole message is read where it is written."""
    from papyrus_content import story_checklist as checklist
    from story_checklist_steps import EDITOR, client_of, evidence_patches, lineage_of

    try:
        with evidence_patches(context):
            checklist.set_step(client_of(context), lineage_of(context), key, "done", actor=EDITOR, note="It looks fine")
    except checklist.ChecklistError as error:
        assert text in str(error), str(error)
    else:
        raise AssertionError("the step was marked done")


from behave import given, when  # noqa: E402


@given('the signed-in editor is named "{name}"')
def signed_in_named(context, name):
    """The person the command line is signed in as: a step or a stage move is recorded under this name."""
    from story_procedure_steps import site_of

    site_of(context).actor = name


@when('the operator saves the Story\'s next version with the text "{text}" and the reason "{reason}" as a rewrite')
def operator_saves_rewrite(context, text, reason):
    operator_saves(context, text, reason, extra="--rewrite")


@when('the operator saves the Story\'s next version with the text "{text}" and the reason "{reason}"')
def operator_saves(context, text, reason, extra=""):
    from unittest.mock import patch

    from story_procedure_steps import LINEAGE, site_of
    from stories_bridge import save_revision_from_files

    with patch("papyrus_content.editorial_commands.check_saved_version_best_effort", lambda item_id, execute=None: {"itemId": item_id, "notChecked": "test"}):
        ran = save_revision_from_files(site_of(context), LINEAGE, text, reason, extra=extra)
    context.succeeded, context.error = ran.status == 0, None if ran.status == 0 else ran.text
    context.output, context.errors = ran.out, ran.err
