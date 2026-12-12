"""Story verbs that come from the old ``ratings`` and ``items`` groups (PPY-e509d3): ``suggest-rating``, ``confirm-rating``, ``raise-rating-review`` and ``backfill-reference-links``.

This module has VERBS only (no GROUP): the verbs belong to the stories group, which ``grammar/stories.py`` owns. ``suggest-rating`` and ``confirm-rating`` run the rows of the
operation table (``ratings_suggest``, ``ratings_confirm``) on the hosted tools and on the command line. An agent suggests stars and a person confirms them: an agent's
``confirm-rating`` is refused.
"""
from ._wrapped import wrapped
from .knowledge import _options, _choice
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
         "Raises the day's one grouped review of the suggested ratings, or adds Stories to it while it is open. --day is the day (YYYY-MM-DD); --input-file is a JSON file holding "
         "the suggestions; --dry-run shows what would be raised and writes nothing.", examples=("papyrus stories raise-rating-review --day 2026-12-08 --input-file suggestions.json --dry-run",),
         lane=CLI_ANY, writes=True, note="", options=_options(text="day input-file", switch="dry-run"), required=("day",)),
    wrapped("stories", "backfill-reference-links", "items_commands:items_link_references", "Checklist & Links", "Link each Story to the References it used (operator backfill).",
         "Finds the Stories whose text links to the source of a Reference of the site and writes the missing links. A Story that matches one Reference is based_on it; one that matches several "
         "cites them, unless --role (consulted, cited or based_on) says otherwise. --site names the site in the output. Needs AWS credentials, so run it as papyrus --auth iam stories "
         "backfill-reference-links. Safe to repeat.", examples=("papyrus stories backfill-reference-links --site shipped --dry-run",),
         lane=OPERATOR_WRITE, writes=True, note="", options=_options(text="site", switch="json dry-run", role=_choice("consulted", "cited", "based_on")), required=("site",)),
    wrapped("stories", "link-references", "items_commands:items_link_story_references", "Checklist & Links", "Link Stories to References in bulk, from the operator lane.",
         "Links each Story and Reference pair in --file (a list of {story, reference, role}) with the same link as stories references link, for an operator with AWS credentials and no editor "
         "session. Every pair is checked first with the editor path's refusals and one refused pair writes nothing. A pair already linked is left. Each write records the declared provenance. "
         "--dry-run lists what would be linked.", examples=("papyrus --auth iam stories link-references --file pairs.json --dry-run",),
         lane=OPERATOR_WRITE, writes=True, note="", options=_options(text="file", switch="json dry-run"), required=("file",)),
)
