"""Work item A07: the three seed and doctrine verbs of the knowledge group, moved onto the caller's own sign-in.

``knowledge sections update`` already runs as a registered command on both surfaces, so it is not part of this module.
Each verb here is admin only: the mission and the policy steer every agent, and the section seed creates the sections agents work in.
"""
from ..grammar import knowledge as knowledge_grammar
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

SECTIONS_IMPORT_WORDS = "knowledge sections import-from-file"
DOCTRINE_IMPORT_WORDS = "knowledge doctrine import-from-file"
DOCTRINE_UPDATE_WORDS = "knowledge doctrine update"
SEED_FILE_ARGUMENT = "config"
DOCTRINE_FILE_ARGUMENT = "file"


def _wrapped_verb(words: str):
    return next(verb for verb in knowledge_grammar.VERBS if verb.words == words and verb.cli_function)


def _seed_text_required_on_the_connector(move, *, argument_names: tuple[str, ...]):
    """The command line may fall back to the example seed file in the checkout; a hosted call has no checkout, so it must send the text of its own seed file."""
    inner = move.handler

    def handler(staff, principal, **arguments):
        from ..command_runner import InvalidArgument

        if getattr(staff, "through", None) != "cli" and not any(arguments.get(name) is not None for name in argument_names):
            raise InvalidArgument(f"papyrus {move.words} needs the text of its seed file: give it as body or {argument_names[-1]}.", field=argument_names[-1])
        return inner(staff, principal, **arguments)

    return type(move)(move.words, move.declaration, move.command, move.verb, move.handler_name, handler)


SECTIONS_IMPORT_MOVE = _seed_text_required_on_the_connector(
    move_wrapped_verb(_wrapped_verb(SECTIONS_IMPORT_WORDS), ParityDeclaration(least_role=ADMIN, file_inputs={SEED_FILE_ARGUMENT: "config"})),
    argument_names=("body", f"{SEED_FILE_ARGUMENT}Text"))
DOCTRINE_IMPORT_MOVE = move_wrapped_verb(_wrapped_verb(DOCTRINE_IMPORT_WORDS), ParityDeclaration(least_role=ADMIN, file_inputs={SEED_FILE_ARGUMENT: "config"}))
DOCTRINE_UPDATE_MOVE = move_wrapped_verb(_wrapped_verb(DOCTRINE_UPDATE_WORDS), ParityDeclaration(least_role=ADMIN, file_inputs={DOCTRINE_FILE_ARGUMENT: "file"}))

MOVED, COMMANDS, VERBS, HANDLERS = module_parts((SECTIONS_IMPORT_MOVE, DOCTRINE_IMPORT_MOVE, DOCTRINE_UPDATE_MOVE))
