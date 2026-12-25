"""Work item A17: the graph artifact reads and the classifier example export, moved onto the caller's own sign-in.

Moved, each an editor read (every row it reads is one an editor's token may read, so no server right is added):

* ``system analysis list-graph-artifacts`` reads the graph import runs, their artifacts and summary payloads.
* ``system analysis check-entity-graph`` reads the same, the accepted References, and the Concepts and relations an import made.
* ``system cyclotron export-examples`` reads the link and idea decisions people made and answers them as JSON Lines.

The two analysis verbs took ``--corpus-key``, which looks the corpus up in a steering file of the machine, so a hosted call has no such file. Here each also takes
``--corpus-id``, the corpus's own ID, and the shim in this file hands that ID to the unchanged function. ``--corpus-key`` and ``--config`` stay for the command line.

Not moved, and left in ``data/cli_only/A17.json`` with the reason: the verbs that read the analysis profiles file or the steering file of the machine, run Biblicus in a
subprocess, or write a store directory of the machine.
"""
from __future__ import annotations

import contextlib
from dataclasses import replace

from ..grammar._flag_types import TEXT
from ..grammar.system import VERBS as SYSTEM_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

CORPUS_ID_FLAG = "corpus-id"
EXAMPLES_OUTPUT_ARGUMENT = "out"
LIST_GRAPH_ARTIFACTS_WORDS = "system analysis list-graph-artifacts"
CHECK_ENTITY_GRAPH_WORDS = "system analysis check-entity-graph"
EXPORT_EXAMPLES_WORDS = "system cyclotron export-examples"
LIST_GRAPH_ARTIFACTS_FUNCTION = "papyrus_content.parity.A17:list_graph_artifacts_accepting_corpus_id"
CHECK_ENTITY_GRAPH_FUNCTION = "papyrus_content.parity.A17:check_entity_graph_accepting_corpus_id"


@contextlib.contextmanager
def corpus_id_taken_from_the_flag():
    """While the function runs, the corpus is the ``--corpus-id`` given, else what ``--corpus-key`` and the steering file say. The adapter runs one function at a time."""
    from .. import analysis_commands

    original = analysis_commands._graph_artifact_corpus_id_from_options

    def corpus_id_of(options):
        return options.get(CORPUS_ID_FLAG) or original(options)

    analysis_commands._graph_artifact_corpus_id_from_options = corpus_id_of
    try:
        yield
    finally:
        analysis_commands._graph_artifact_corpus_id_from_options = original


def list_graph_artifacts_accepting_corpus_id(flags: list[str]) -> None:
    from ..analysis_commands import analysis_graph_artifacts

    with corpus_id_taken_from_the_flag():
        analysis_graph_artifacts(flags)


def check_entity_graph_accepting_corpus_id(flags: list[str]) -> None:
    from ..analysis_commands import analysis_doctor_entity_graph

    with corpus_id_taken_from_the_flag():
        analysis_doctor_entity_graph(flags)


def _wrapped_verb(words: str):
    return next(verb for verb in SYSTEM_VERBS if verb.words == words)


def _analysis_verb(words: str, function: str, examples: tuple[str, ...]):
    original = _wrapped_verb(words)
    return replace(original, cli_function=function, options={**original.options, CORPUS_ID_FLAG: TEXT}, examples=examples)


def _export_examples_verb():
    original = _wrapped_verb(EXPORT_EXAMPLES_WORDS)
    return replace(original, examples=("papyrus system cyclotron export-examples --classifier reference-link-fit --corpus-id news --split train --out examples.jsonl",))


EDITOR_READ = ParityDeclaration(least_role=EDITOR)

_MOVES = (
    move_wrapped_verb(_analysis_verb(LIST_GRAPH_ARTIFACTS_WORDS, LIST_GRAPH_ARTIFACTS_FUNCTION,
                                     ("papyrus system analysis list-graph-artifacts --corpus-id news --json",)), EDITOR_READ),
    move_wrapped_verb(_analysis_verb(CHECK_ENTITY_GRAPH_WORDS, CHECK_ENTITY_GRAPH_FUNCTION,
                                     ("papyrus system analysis check-entity-graph --corpus-id news --json",)), EDITOR_READ),
    move_wrapped_verb(_export_examples_verb(), ParityDeclaration(least_role=EDITOR, file_outputs={EXAMPLES_OUTPUT_ARGUMENT: "out"})),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_MOVES)
