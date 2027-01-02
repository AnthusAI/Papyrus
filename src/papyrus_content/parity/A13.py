"""Work item A13: topic sets as drafts (create, add, update, archive, promote, review, exports), moved onto the caller's own site sign-in.

Every verb runs its existing function unchanged through the adapter. The roles follow what the site's data API lets an editor's token do (``amplify/data/schema.ts``):

* The four exports only read ``CategorySet``, ``Category``, ``SteeringProposal``, ``SteeringDecision`` and ``LexicalSteeringRule``, so an editor may run them. The file each writes
  comes back in the answer on the hosted tools; ``export-lexical-steering`` may be given its seed file as ``lexicalConfigText``.
* ``create-draft``, ``add-draft-topic``, ``update-draft-topic`` and ``archive-draft-topic`` write ``CategorySet`` and ``Category`` rows, which the editor group may write.
* ``promote-draft`` replaces the site's current topic set, so it is admin even though an editor's token can write the rows.
* ``create-draft`` sorts the topics with a helper that is declared with two parameters though a sort key passes one, so it fails on every run; a shim runs it with a
  one-parameter key and leaves the command module as it is (the fix belongs in ``categories_commands.py``, listed in the hand-off for the integrator).
* ``review-proposal`` updates a ``SteeringProposal``, which the editor group may only read, so it is admin.
"""
from dataclasses import replace

from ..grammar.knowledge import VERBS as KNOWLEDGE_WRAPPED_VERBS
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

OUTPUT_ARGUMENT = "output"
LEXICAL_CONFIG_ARGUMENT = "lexicalConfig"

CREATE_DRAFT_WORDS = "knowledge topics create-draft"
ADD_DRAFT_TOPIC_WORDS = "knowledge topics add-draft-topic"
UPDATE_DRAFT_TOPIC_WORDS = "knowledge topics update-draft-topic"
ARCHIVE_DRAFT_TOPIC_WORDS = "knowledge topics archive-draft-topic"
PROMOTE_DRAFT_WORDS = "knowledge topics promote-draft"
REVIEW_PROPOSAL_WORDS = "knowledge topics review-proposal"
EXPORT_CATEGORY_SET_WORDS = "knowledge topics export-category-set"
EXPORT_CATEGORY_TREE_WORDS = "knowledge topics export-category-tree"
EXPORT_STEERING_FEEDBACK_WORDS = "knowledge topics export-steering-feedback"
EXPORT_LEXICAL_STEERING_WORDS = "knowledge topics export-lexical-steering"

EXPORT_WORDS = (EXPORT_CATEGORY_SET_WORDS, EXPORT_CATEGORY_TREE_WORDS, EXPORT_STEERING_FEEDBACK_WORDS, EXPORT_LEXICAL_STEERING_WORDS)
DRAFT_EDIT_WORDS = (CREATE_DRAFT_WORDS, ADD_DRAFT_TOPIC_WORDS, UPDATE_DRAFT_TOPIC_WORDS, ARCHIVE_DRAFT_TOPIC_WORDS)


CREATE_DRAFT_FUNCTION = "papyrus_content.parity.A13:create_draft_sorting_topics_by_a_one_parameter_key"


def create_draft_sorting_topics_by_a_one_parameter_key(flags: list[str]) -> None:
    """The create-draft function with the topic sort key it always meant: depth, then rank, then key. Runs are serial through the adapter, so the swap is not seen elsewhere."""
    from .. import categories_commands

    original = categories_commands.compare_categories_for_draft
    categories_commands.compare_categories_for_draft = lambda left, right=None: original(left, right)
    try:
        categories_commands.categories_draft_create(flags)
    finally:
        categories_commands.compare_categories_for_draft = original


RUNNABLE_EXAMPLES = {
    CREATE_DRAFT_WORDS: ('papyrus knowledge topics create-draft --from-category-set topics-v1 --title "Spring topics" --reason "Rework the elections branch"',),
    ADD_DRAFT_TOPIC_WORDS: ('papyrus knowledge topics add-draft-topic --category-set topics-draft-v2 --display-name "School boards" --parent-key category.education',),
    UPDATE_DRAFT_TOPIC_WORDS: ('papyrus knowledge topics update-draft-topic --category category.school-boards --display-name "School board elections"',),
    ARCHIVE_DRAFT_TOPIC_WORDS: ('papyrus knowledge topics archive-draft-topic --category category.school-boards --reason "Folded into elections"',),
    PROMOTE_DRAFT_WORDS: ("papyrus knowledge topics promote-draft --category-set topics-draft-v2 --dry-run",),
    REVIEW_PROPOSAL_WORDS: ("papyrus knowledge topics review-proposal --proposal proposal-1 --action reject --note Duplicate",),
    EXPORT_CATEGORY_SET_WORDS: ("papyrus knowledge topics export-category-set --category-set topics-v1 --output category-set.json",),
    EXPORT_CATEGORY_TREE_WORDS: ("papyrus knowledge topics export-category-tree --category-set topics-v1 --output category-tree.json",),
    EXPORT_STEERING_FEEDBACK_WORDS: ("papyrus knowledge topics export-steering-feedback --category-set topics-v1 --output steering-feedback.json",),
    EXPORT_LEXICAL_STEERING_WORDS: ("papyrus knowledge topics export-lexical-steering --output lexical-steering.json",),
}


def _wrapped_verb(words: str):
    return replace(next(candidate for candidate in KNOWLEDGE_WRAPPED_VERBS if candidate.words == words), examples=RUNNABLE_EXAMPLES[words])


def _move(words: str, declaration: ParityDeclaration):
    return move_wrapped_verb(_wrapped_verb(words), declaration)


EXPORT_READ = ParityDeclaration(least_role=EDITOR, file_outputs={OUTPUT_ARGUMENT: "output"}, offered_on_shared_stack=True)
DRAFT_WRITE = ParityDeclaration(least_role=EDITOR)

MOVES = (
    _move(EXPORT_CATEGORY_SET_WORDS, EXPORT_READ),
    _move(EXPORT_CATEGORY_TREE_WORDS, EXPORT_READ),
    _move(EXPORT_STEERING_FEEDBACK_WORDS, EXPORT_READ),
    _move(EXPORT_LEXICAL_STEERING_WORDS, ParityDeclaration(least_role=EDITOR, file_outputs={OUTPUT_ARGUMENT: "output"},
                                                           file_inputs={LEXICAL_CONFIG_ARGUMENT: "lexical-config"}, offered_on_shared_stack=True)),
    move_wrapped_verb(replace(_wrapped_verb(CREATE_DRAFT_WORDS), cli_function=CREATE_DRAFT_FUNCTION), DRAFT_WRITE),
    _move(ADD_DRAFT_TOPIC_WORDS, DRAFT_WRITE),
    _move(UPDATE_DRAFT_TOPIC_WORDS, DRAFT_WRITE),
    _move(ARCHIVE_DRAFT_TOPIC_WORDS, DRAFT_WRITE),
    _move(PROMOTE_DRAFT_WORDS, ParityDeclaration(least_role=ADMIN)),
    _move(REVIEW_PROPOSAL_WORDS, ParityDeclaration(least_role=ADMIN)),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
