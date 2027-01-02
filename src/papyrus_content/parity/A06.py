"""Work item A06: Concept curation (rename, aliases, link, duplicates, names, registry, relation types, name a cluster), moved onto the caller's own sign-in.

Every verb here runs its existing function unchanged on the caller's token through the adapter. An editor may run each verb that changes or reads a single Concept, a single
cluster or the Concept list; only importing the relation-type vocabulary, which rewrites the vocabulary every relation is checked against, is admin.
``knowledge proposals list --all`` and ``knowledge relations list --all`` are not here: those two verbs already run as registered commands, and widening them is an
edit to ``command_registry.py`` and ``mcp_knowledge.py``, which this item may not touch.
"""
from dataclasses import replace

from ..grammar.knowledge import VERBS as KNOWLEDGE_WRAPPED_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

SIGN_IN_CHOOSING_FLAG = "amplify-outputs"
REGISTRY_OUTPUT_ARGUMENT = "out"
REGISTRY_VOCABULARY_ARGUMENT = "vocabulary"
RELATION_TYPES_FILE_ARGUMENT = "config"

RENAME_WORDS = "knowledge concepts rename"
EDIT_ALIASES_WORDS = "knowledge concepts edit-aliases"
LINK_WORDS = "knowledge concepts link"
LIST_DUPLICATES_WORDS = "knowledge concepts list-duplicates"
LIST_LABELS_WORDS = "knowledge concepts list-labels"
WRITE_REGISTRY_WORDS = "knowledge concepts write-registry"
IMPORT_RELATION_TYPES_WORDS = "knowledge concepts import-relation-types"
NAME_CLUSTER_WORDS = "knowledge proposals name-cluster"


RUNNABLE_EXAMPLES = {
    RENAME_WORDS: ('papyrus knowledge concepts rename --key person--ada-lovelace --name "Augusta Ada King" --actor human --actor-name "Ed Editor"',),
    EDIT_ALIASES_WORDS: ('papyrus knowledge concepts edit-aliases --key person--ada-lovelace --add "Countess of Lovelace" --actor human --actor-name "Ed Editor"',
                         'papyrus knowledge concepts edit-aliases --key person--ada-lovelace --remove "A. Lovelace" --actor human --dry-run'),
    LINK_WORDS: ('papyrus knowledge concepts link --key person--ada-lovelace --to person--charles-babbage --note "Ada wrote the first program for Babbage\'s engine."',),
    LIST_DUPLICATES_WORDS: ("papyrus knowledge concepts list-duplicates", "papyrus knowledge concepts list-duplicates --kind person --json"),
    LIST_LABELS_WORDS: ("papyrus knowledge concepts list-labels --concept person--ada-lovelace --json",),
    WRITE_REGISTRY_WORDS: ("papyrus knowledge concepts write-registry --out registry.json",),
    IMPORT_RELATION_TYPES_WORDS: ("papyrus knowledge concepts import-relation-types",),
    NAME_CLUSTER_WORDS: ('papyrus knowledge proposals name-cluster --uid cluster-7 --name "School board elections" --actor human --actor-name "Ed Editor"',),
}


def _wrapped_verb_without_sign_in_choice(words: str):
    """The wrapped verb with the flag that points a run at another endpoint taken off (a moved verb runs on the caller's own site and sets no process-wide endpoint)
    and with examples that run, in place of the wrapped verb's help line."""
    verb = next(candidate for candidate in KNOWLEDGE_WRAPPED_VERBS if candidate.words == words)
    return replace(verb, options={name: rule for name, rule in verb.options.items() if name != SIGN_IN_CHOOSING_FLAG}, examples=RUNNABLE_EXAMPLES[words])


def _move(words: str, declaration: ParityDeclaration):
    return move_wrapped_verb(_wrapped_verb_without_sign_in_choice(words), declaration)


MOVES = (
    _move(RENAME_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(EDIT_ALIASES_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(LINK_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(LIST_DUPLICATES_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(LIST_LABELS_WORDS, ParityDeclaration(least_role=EDITOR)),
    _move(WRITE_REGISTRY_WORDS, ParityDeclaration(least_role=EDITOR, file_inputs={REGISTRY_VOCABULARY_ARGUMENT: "vocabulary"},
                                                  file_outputs={REGISTRY_OUTPUT_ARGUMENT: "out"})),
    _move(IMPORT_RELATION_TYPES_WORDS, ParityDeclaration(least_role=ADMIN, file_inputs={RELATION_TYPES_FILE_ARGUMENT: "config"})),
    _move(NAME_CLUSTER_WORDS, ParityDeclaration(least_role=EDITOR)),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
