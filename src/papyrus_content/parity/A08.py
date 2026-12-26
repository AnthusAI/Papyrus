"""Work item A08: the Story tools (export, measure, link problems, repairs, translation corrections, edition import, rating reviews and bulk reference links) moved onto the caller's own sign-in.

Each verb runs the function it always ran, unchanged, on the caller's client. Four verbs of the item stay in the ledger: fire-triggers and repair-image-paths reach AWS themselves, suggest-associations may call an embedding model (it belongs to J06),
and export-files has an output flag named --body-file, a name the command line reserves for the text it reads itself (that needs a change in grammar_cli.py).
Editors may run the single-Story verbs; repair-versions and link-references touch many records, so they are for the admin group.
"""
import contextlib
import os
from dataclasses import replace

from ..grammar import stories, stories_extra
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

LIST_LINK_PROBLEMS_WORDS = "stories list-link-problems"
MEASURE_TEXT_WORDS = "stories measure-text"
CORRECT_TRANSLATION_WORDS = "stories correct-translation"
IMPORT_EDITION_WORDS = "stories import-edition"
RAISE_RATING_REVIEW_WORDS = "stories raise-rating-review"
REPAIR_VERSIONS_WORDS = "stories repair-versions"
LINK_REFERENCES_WORDS = "stories link-references"
LINK_REFERENCES_FUNCTION = "papyrus_content.parity.A08:link_references_with_the_callers_declared_provenance"


def _wrapped_verb(words: str):
    """The wrapped verb as its grammar module declares it; the merged registry does not exist yet while a parity module is imported."""
    return next(verb for verb in (*stories.VERBS, *stories_extra.VERBS) if verb.words == words and verb.cli_function)


def link_references_with_the_callers_declared_provenance(argv):
    """The function reads the provenance declaration from the environment, which a hosted call does not have. A hosted call declares its provenance on the call, so the
    function is given that declaration; on the command line the environment still decides."""
    from .. import story_provenance
    from ..items_commands import items_link_story_references

    declared = story_provenance.current_provenance()
    with contextlib.ExitStack() as stack:
        if declared is not None and not os.environ.get(story_provenance.DECLARATION_ENV):
            original = story_provenance.cli_declaration
            story_provenance.cli_declaration = lambda: declared
            stack.callback(setattr, story_provenance, "cli_declaration", original)
        return items_link_story_references(argv)


def _body_file_arrives_as_the_body(move):
    """The command line reads ``--body-file PATH`` itself and sends the text as the call's ``body`` before any verb sees the flag, so a verb with a file input of that name
    takes the text as ``body`` (the same name the hosted tools use) and hands it to the function as the text of that file."""
    inner = move.handler

    def handler(staff, principal, **arguments):
        if "body" in arguments:
            arguments = {**{name: value for name, value in arguments.items() if name != "body"}, "bodyFileText": arguments["body"]}
        return inner(staff, principal, **arguments)

    command = replace(move.command, optional={**move.command.optional, "body": {"type": "string"}})
    return type(move)(move.words, move.declaration, command, replace(move.verb, body="body"), move.handler_name, handler)


def _link_references_on_the_callers_token(verb):
    """The verb that runs the shim function, with a help and an example that no longer send the caller to the AWS lane."""
    help_text = verb.help.replace("from the operator lane", "").replace(", for an operator with AWS credentials and no editor session", "")
    return replace(verb, cli_function=LINK_REFERENCES_FUNCTION, help=help_text, summary="Link Stories to References in bulk.",
                   examples=("papyrus stories link-references --file pairs.json --dry-run",))


def _measure_text_without_the_inline_body_flag(verb):
    """``--body`` (the draft's text on the command line) is the name the adapter gives a single file's text, so the moved verb takes the draft as ``--body-file`` on the command
    line and as ``bodyFileText`` or ``frontMatterFileText`` on the hosted tools."""
    return replace(verb, options={spelling: rule for spelling, rule in verb.options.items() if spelling != "body"})


LIST_LINK_PROBLEMS_MOVE = move_wrapped_verb(_wrapped_verb(LIST_LINK_PROBLEMS_WORDS), ParityDeclaration(least_role=EDITOR))
MEASURE_TEXT_MOVE = _body_file_arrives_as_the_body(move_wrapped_verb(_measure_text_without_the_inline_body_flag(_wrapped_verb(MEASURE_TEXT_WORDS)), ParityDeclaration(
    least_role=EDITOR, file_inputs={"bodyFile": "body-file", "frontMatterFile": "front-matter-file"})))
CORRECT_TRANSLATION_MOVE = move_wrapped_verb(_wrapped_verb(CORRECT_TRANSLATION_WORDS), ParityDeclaration(
    least_role=EDITOR, file_inputs={"editsFile": "edits-file"}))
IMPORT_EDITION_MOVE = _body_file_arrives_as_the_body(move_wrapped_verb(_wrapped_verb(IMPORT_EDITION_WORDS), ParityDeclaration(
    least_role=EDITOR, file_inputs={"bodyFile": "body-file", "frontMatterFile": "front-matter-file"})))
RAISE_RATING_REVIEW_MOVE = move_wrapped_verb(_wrapped_verb(RAISE_RATING_REVIEW_WORDS), ParityDeclaration(
    least_role=EDITOR, file_inputs={"inputFile": "input-file"}))
REPAIR_VERSIONS_MOVE = move_wrapped_verb(_wrapped_verb(REPAIR_VERSIONS_WORDS), ParityDeclaration(least_role=ADMIN))
LINK_REFERENCES_MOVE = move_wrapped_verb(_link_references_on_the_callers_token(_wrapped_verb(LINK_REFERENCES_WORDS)), ParityDeclaration(
    least_role=ADMIN, file_inputs={"file": "file"}))

MOVED, COMMANDS, VERBS, HANDLERS = module_parts((
    LIST_LINK_PROBLEMS_MOVE, MEASURE_TEXT_MOVE, CORRECT_TRANSLATION_MOVE, IMPORT_EDITION_MOVE, RAISE_RATING_REVIEW_MOVE, REPAIR_VERSIONS_MOVE,
    LINK_REFERENCES_MOVE))
