"""Story verbs that come from the old ``ratings`` and ``items`` groups (PPY-e509d3): ``suggest-rating``, ``confirm-rating``, ``raise-rating-review`` and ``backfill-reference-links``.

This module has VERBS only (no GROUP): the verbs belong to the stories group, which ``grammar/stories.py`` owns. ``suggest-rating`` and ``confirm-rating`` run the rows of the
operation table (``ratings_suggest``, ``ratings_confirm``) on the hosted tools and on the command line. An unattended run suggests stars and a signed-in editor, a person or an agent in that person's session, confirms them: only an unattended run's
``confirm-rating`` is refused.
"""
from ._wrapped import wrapped
from .knowledge import _options, _choice
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Positional, Verb

S = Positional("story", "id")
STALE_VERSION = "--version-id is the version-id that quality show printed (none for the first save); a stale one is refused, so read it again."

VERBS: tuple[Verb, ...] = (
    Verb("stories:rating-suggest", "stories", "suggest", "Write & Edit", "Suggest stars for a Story nobody has rated.",
         "Suggest three or four stars for a Story nobody has rated, or five for a five-star candidate. The suggestion sits beside the rating and is never the rating; a Story a person "
         "has rated is refused, because a person's rating always wins. A signed-in editor (a person, or an agent in that person's session) decides it with stories rating confirm.",
         ("papyrus stories rating suggest story-1 --stars 4",), positionals=(S,), sub_noun="rating"),
    Verb("stories:rating-confirm", "stories", "confirm", "Write & Edit", "Make a Story's suggested stars your rating.",
         "Make the stars an agent suggested for a Story your rating, or give other stars with --stars instead. A person, or an agent working in a signed-in session, may confirm; an unattended run under the site's agent policy never does.",
         ("papyrus stories rating confirm story-1", "papyrus stories rating confirm story-1 --stars 3"), positionals=(S,), sub_noun="rating"),
    Verb("stories:quality-show", "stories", "show", "Write & Edit", "Read the quality rubric for a Story type, or all of the site's rubrics.",
         "Read the explicit quality rubric the star suggestion starts from. --type names a Story type and answers its own rubric, else the site-wide one (scope type or site); without --type it answers "
         "the site-wide rubric and lists every type's. It prints the version-id that quality set-rubric must quote (none when the site has written none). The rubric is a person's: "
         "the Cyclotron only adds learned criteria after it and never rewrites it.",
         ("papyrus stories quality show", "papyrus stories quality show --type release"), sub_noun="quality"),
    Verb("stories:quality-set-rubric", "stories", "set-rubric", "Write & Edit", "Write the quality rubric for a Story type, or for the whole site.",
         "Write what a good Story is, as a rubric the star suggestion is judged against: --text for --type NAME, or for every type with none of its own when --type is left out; --clear removes it. "
         f"It is saved as the next version of the site's quality-rubric guidelines. {STALE_VERSION} Only an admin saves, or an agent acting for one in the admin's signed-in session (--on-instruction-of names the person, --quote their words, --agent the agent; the version records them). The next star suggestion for that type uses the new text at once, and the type's track record says it was measured before the change until stories quality prove is run again. Give the text in the tool's text argument; on the command line --text 'TEXT'.",
         ('papyrus stories quality set-rubric --type release --text "A release note names what changed and what it breaks." --reason "First rubric" --version-id none',),
         sub_noun="quality", flags={"expectedCurrentVersionId": "version-id"}),
    wrapped("stories", "teach", "story_quality_cli:stories_quality_teach", "Maintain", "Teach the star suggestion from the ratings people gave.",
            "Teach the quality cyclotron of each Story type (or --type NAME) from the stars people rated published Stories three to five, with the comments they left, and save its store "
            "to the site's own bucket, where the rating agent reads it. Ratings an agent wrote, suggestions and ratings under three stars never teach. Run it when a site is set up and "
            "again after people have rated more Stories: the agent only decides. Needs AWS credentials, so run it as papyrus --auth iam stories quality teach; --tenant and --bucket name the site "
            "when you are not signed in to it.", examples=("papyrus --auth iam stories quality teach --type release",),
            sub_noun="quality", lane=OPERATOR_WRITE, writes=True, note="", options=_options(text="type tenant bucket", switch="json")),
    wrapped("stories", "prove", "story_quality_cli:stories_quality_prove", "Maintain", "Measure the star suggestion against held-out person ratings.",
            "Measure, for each Story type (or --type NAME), how often the quality decision behind the site's rubric agrees with held-out person ratings (cross-validated: every rated Story is "
            "held out once), overall, for each star level and for each Section, and save the report to the site's bucket beside the type's store. A type with too few ratings is reported as "
            "not yet provable with the reason and no numbers. The agent always suggests; the proof is the track record shown beside each suggestion, so run it again after the rubric, writing guidelines, mission or policy "
            "change. Dry run by default: it lists what is provable and calls no model; --apply runs the proof and needs the decision model's key. --proof-id names it; --folds sets the fold "
            "count. Needs AWS credentials, so run it as papyrus --auth iam stories quality prove.", examples=("papyrus --auth iam stories quality prove --proof-id q-2026-12 --type release --apply",),
            sub_noun="quality", lane=OPERATOR_WRITE, writes=True, note="", options=_options(text="proof-id type tenant bucket", whole="folds", switch="apply json"), required=("proof-id",)),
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
