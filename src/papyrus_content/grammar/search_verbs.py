"""Ranked discovery: ``stories list``, ``stories search``, ``references list`` and ``references search`` (PPY-388a28).

This module has VERBS only (no GROUP): the verbs belong to the stories and references groups, which other modules own. All four read the site's search
document (``papyrus_content.search_document``); none scans a table.
"""
from ..command_registry import PAGE_HELP, QUERY, Verb

_STORY_HELP = ("By default human star ratings and freshness count together: a Story loses half its freshness every 7 days, and Stories rated 1 or 2 stars come "
               "after unrated ones. --sort recent, stars or quality picks one order. Spiked and retired Stories are left out unless --include-archived (or "
               "--stage names one). Only originals in the site's main language are listed unless --language names a language or is all. --since takes a "
               "date (2026-12-01) or a span (7d, 36h, 2w). Each row shows its star rating, stage, status, section, type and dates, never the text. " + PAGE_HELP)
_REFERENCE_HELP = ("By default human star ratings, the Cyclotron's predicted accept probability and freshness count together: a Reference loses half its freshness "
                   "every 7 days, and References rated 1 or 2 stars come after unrated ones. Unrated References rank by the Cyclotron's predicted accept "
                   "probability; --min-prediction takes 0 to 1. --sort recent, stars, prediction or quality picks one order. --since takes a date (2026-12-01) "
                   "or a span (7d, 36h, 2w). Each row shows its rating, prediction, status, section, type and dates, never the text. " + PAGE_HELP)
# --- legacy-routes slice: references list on the local pod ---
_REFERENCE_BACKEND_HELP = (" On the command line --backend local|cloud picks where to list from for this run (the operator config chooses otherwise); the local backend lists the "
                           "local pod, newest first, in the publication's default corpus, and needs no site, sign-in or AWS credentials (only --limit and --status narrow it).")
# --- end legacy-routes slice ---
_FOUND = "Every word must appear; each row says whether it matched in the title or the text. "

VERBS: tuple[Verb, ...] = (
    Verb("stories:list", "stories", "list", "Discover", "List Stories best first.",
         "List Stories best first. " + _STORY_HELP,
         ("papyrus stories list --type post --min-stars 3 --since 7d", "papyrus stories list --stage reporting --sort recent")),
    Verb("stories:search", "stories", "search", "Discover", "Find Stories by the words in any text field, best first.",
         "Find Stories by the words in their title, headline, dek, subtitle, blurb, address or text, best first. " + _FOUND + _STORY_HELP,
         ("papyrus stories search budget --sort recent", 'papyrus stories search "school board" --include-archived --language es-419'),
         positionals=(QUERY,)),
    Verb("references:list", "references", "list", "Discover", "List References best first.",
         "List References best first. " + _REFERENCE_HELP + _REFERENCE_BACKEND_HELP,
         ("papyrus references list --status pending --min-prediction 0.7", "papyrus references list --sort prediction --limit 10"),
         cli_flags={"backend": "backend"}),
    Verb("references:search", "references", "search", "Discover", "Find References by the words in any text field, best first.",
         "Find References by the words in their title, authors, address, summary or captured text, best first. " + _FOUND + _REFERENCE_HELP,
         ("papyrus references search agent memory --limit 10", 'papyrus references search "climate bill" --status accepted'),
         positionals=(QUERY,)),
)

#: Flags the old commands had that no longer exist, by the words of the verb that replaced them: the unknown-flag error says so.
RETIRED_FLAGS = {
    ("stories list", "bucket"): "is not available; see papyrus stories list --help.",
    ("stories list", "max-stars"): "is not available; see papyrus stories list --help (--min-stars is the floor).",
    ("stories list", "stars"): "is not available; see papyrus stories list --help (--min-stars is the floor).",
    ("references search", "show"): "is not available; see papyrus references search --help (--status picks pending, accepted or rejected).",
    ("references search", "cursor"): "is not available; see papyrus references search --help (pass --next-token).",
    ("references create", "rating"): "is not available; see papyrus references create --help (--stars rates it, as in references set-rating).",
    ("references list", "order"): "is not available; see papyrus references list --help (--sort picks the order).",
    ("references list", "corpus-key"): "is not available; see papyrus references list --help.",
}


def _day(value) -> str:
    return str(value or "")[:10]


def _story_lines(result: dict, arguments: dict) -> list[str]:
    lines = ["\t".join([str(row["starRating"] or "-"), str(row["stage"] or ""), str(row["status"] or ""), _day(row["publishedAt"] or row["updatedAt"]),
                        str(row["title"] or row["headline"] or ""), str(row["lineageId"]), ",".join(row.get("matchedIn") or [])]) for row in result.get("stories") or []]
    return [*lines, _footer(result)]


def _reference_lines(result: dict, arguments: dict) -> list[str]:
    lines = ["\t".join([str(row["starRating"] or "-"), str(row["status"] or ""), "-" if row["prediction"] is None else f"{row['prediction']:.2f}",
                        _day(row["arrivedAt"] or row["publishedAt"] or row["updatedAt"]), str(row["title"] or ""), str(row["lineageId"]),
                        str(row["sourceUri"] or ""), ",".join(row.get("matchedIn") or [])]) for row in result.get("references") or []]
    return [*lines, _footer(result)]


def _footer(result: dict) -> str:
    return f"total {result.get('total', 0)}" + (f"; more: add --next-token {result['nextToken']}" if result.get("nextToken") else "")


TEXT_RENDERERS = {"stories list": _story_lines, "stories search": _story_lines, "references list": _reference_lines, "references search": _reference_lines}
