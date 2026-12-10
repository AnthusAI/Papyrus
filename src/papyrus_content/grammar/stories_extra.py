"""Story verbs that come from the old ``ratings`` and ``items`` groups (PPY-e509d3): ``suggest-rating``, ``confirm-rating``, ``raise-rating-review`` and ``backfill-reference-links``.

This module has VERBS only (no GROUP): the verbs belong to the stories group, which ``grammar/stories.py`` owns. ``suggest-rating`` and ``confirm-rating`` run the rows of the
operation table (``ratings_suggest``, ``ratings_confirm``) on the hosted tools and on the command line. An agent suggests stars and a person confirms them: an agent's
``confirm-rating`` is refused.
"""
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Positional, Verb

S = Positional("story", "id")

VERBS: tuple[Verb, ...] = (
    Verb("stories:rating-suggest", "stories", "suggest", "Write & Edit", "Suggest stars for a Story nobody has rated.",
         "Suggest three or four stars for a Story nobody has rated, or five for a five-star candidate. The suggestion sits beside the rating and is never the rating; a Story a person "
         "has rated is refused, because a person's rating always wins. A person decides it with stories rating confirm.",
         ("papyrus stories rating suggest story-1 --stars 4",), positionals=(S,), sub_noun="rating"),
    Verb("stories:rating-confirm", "stories", "confirm", "Write & Edit", "Make a Story's suggested stars your rating.",
         "Make the stars an agent suggested for a Story your rating, or give other stars with --stars instead. Only a person may confirm a rating: an agent is refused, "
         "so it should ask a person.",
         ("papyrus stories rating confirm story-1", "papyrus stories rating confirm story-1 --stars 3"), positionals=(S,), sub_noun="rating"),
    wrapped("stories", "raise-rating-review", "rating_cli:raise_review_command", "Write & Edit", "Raise the day's one review of suggested ratings.",
         "Usage: --day YYYY-MM-DD --suggestions JSON [--input-file PATH] [--dry-run]. Raises the day's one grouped review of the suggested ratings, or adds Stories to it while it is open. "
         "The words after the command are passed through unchanged.", examples=("papyrus stories raise-rating-review --day 2026-12-08 --suggestions suggestions.json --dry-run",),
         lane=CLI_ANY, writes=True, note=""),
    wrapped("stories", "backfill-reference-links", "items_commands:items_link_references", "Checklist & Links", "Link each Story to the References it used (operator backfill).",
         "Usage: --site KEY [--role ROLE] [--json] [--dry-run]; --help lists the roles. Needs AWS credentials, so run it as papyrus --auth iam stories backfill-reference-links. "
         "The words after the command are passed through unchanged.", examples=("papyrus stories backfill-reference-links --site shipped --dry-run",),
         lane=OPERATOR_WRITE, writes=True, note=""),
)

