"""Story verbs that come from the old ``ratings`` and ``items`` groups (PPY-e509d3): ``suggest-rating``, ``confirm-rating``, ``raise-rating-review`` and ``backfill-reference-links``.

This module has VERBS only (no GROUP): the verbs belong to the stories group, which ``grammar/stories.py`` owns. ``suggest-rating`` and ``confirm-rating`` run the rows of the
operation table (``ratings_suggest``, ``ratings_confirm``) on the hosted tools and on the command line. An agent suggests stars and a person confirms them: an agent's
``confirm-rating`` is refused. ``CLI_VERBS`` runs the verbs on the command line whether or not the stories group has moved to the grammar yet.
"""
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Former, Positional, Verb

S = Positional("story", "id")

VERBS: tuple[Verb, ...] = (
    Verb("stories:suggest-rating", "stories", "suggest-rating", "Write & Edit", "Suggest stars for a Story nobody has rated.",
         "Suggest three or four stars for a Story nobody has rated, or five for a five-star candidate. The suggestion sits beside the rating and is never the rating; a Story a person "
         "has rated is refused, because a person's rating always wins. A person decides it with stories confirm-rating.",
         ("papyrus stories suggest-rating story-1 --stars 4",), positionals=(S,)),
    Verb("stories:confirm-rating", "stories", "confirm-rating", "Write & Edit", "Make a Story's suggested stars your rating.",
         "Make the stars an agent suggested for a Story your rating, or give other stars with --stars instead. Only a person may confirm a rating: an agent is refused, "
         "so it should ask a person.",
         ("papyrus stories confirm-rating story-1", "papyrus stories confirm-rating story-1 --stars 3"), positionals=(S,)),
    Verb("", "stories", "raise-rating-review", "Write & Edit", "Raise the day's one review of suggested ratings.",
         "Usage: --day YYYY-MM-DD --suggestions JSON [--input-file PATH] [--dry-run]. Raises the day's one grouped review of the suggested ratings, or adds Stories to it while it is open. "
         "The words after the command are passed through unchanged.", ("papyrus stories raise-rating-review --day 2026-12-08 --suggestions suggestions.json --dry-run",),
         lane=CLI_ANY, cli_function="rating_cli:raise_review_command"),
    Verb("", "stories", "backfill-reference-links", "Checklist & Links", "Link each Story to the References it used (operator backfill).",
         "Usage: --site KEY [--role ROLE] [--json] [--dry-run]; --help lists the roles. Needs AWS credentials, so run it as papyrus --auth iam stories backfill-reference-links. "
         "The words after the command are passed through unchanged.", ("papyrus stories backfill-reference-links --site shipped --dry-run",),
         lane=OPERATOR_WRITE, cli_function="items_commands:items_link_references"),
)

# The verbs run on the command line even while the stories group is served by the old dispatch.
CLI_VERBS = VERBS

FORMER = (
    Former("ratings", (), "is gone. Rate with papyrus stories set-rating, suggest stars with papyrus stories suggest-rating, confirm them with papyrus stories confirm-rating "
           "and raise the day's review with papyrus stories raise-rating-review."),
    Former("ratings set", ("stories set-rating",)), Former("ratings suggest", ("stories suggest-rating",)), Former("ratings confirm", ("stories confirm-rating",)),
    Former("ratings suggestions-review", ("stories raise-rating-review",)),
    Former("items", (), "is gone. Its one command is papyrus --auth iam stories backfill-reference-links."),
    Former("items link-references", ("stories backfill-reference-links",)),
)
