"""Ranked discovery: ``stories list``, ``stories search``, ``references list`` and ``references search`` (PPY-388a28).

This module has VERBS only (no GROUP): the verbs belong to the stories and references groups, which other modules own. All four read the site's search
document (``papyrus_content.search_document``); none scans a table.
"""
from ..command_registry import PAGE_HELP, QUERY, Positional, Verb
from ..story_reference_list import REFERENCE_LIST_HELP, STORY_LIST_HELP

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
    Verb("stories:list", "stories", "list", "Discover", "List Stories newest first.",
         "List Stories newest first, read from the table indexes. Each row carries the public id and public address beside the lineage id. " + STORY_LIST_HELP + " --since takes today (from the start of the site's day), a date (2026-12-01) or a span (7d, 36h, 2w). " + PAGE_HELP,
         ("papyrus stories list --stage reporting --since 7d", "papyrus stories list --type post --status published", "papyrus stories list --include-translations")),
    Verb("stories:search", "stories", "search", "Discover", "Find Stories by the words in any text field, best first.",
         "Find Stories by the words in their title, headline, dek, blurb, address or text, best first. Given one public id or one link to a Story instead of words, it returns that Story. Each row carries the public id and public address beside the lineage id. " + _FOUND + _STORY_HELP,
         ("papyrus stories search budget --sort recent", 'papyrus stories search "school board" --include-archived --language es-419'),
         positionals=(QUERY,)),
    Verb("stories:coverage", "stories", "coverage", "Discover", "Check what the newsroom already covers about a lead, before pitching it.",
         "Before a pitch is committed, ask what the newsroom has already published or is drafting about a lead. Give exactly one lead: --story (a Story's lineage id or slug), --reference (a Reference id), "
         "--url (an address already in the corpus) or the lead's own words as the text. The answer is a short ranked list (--limit, 8 by default) of published Stories and active drafts of any Section and any age: "
         "each with its link, what it covers (its dek) and the evidence for it: the keywords it shares, the References both rest on (Story-Reference links) and the topic cluster the lead falls in "
         "(the lead's summary vector placed into the latest stored cluster context; a site with no stored topic analysis has no cluster source, and papyrus topics context stores one). If any search is broken the command fails with that error: "
         "fix or report it, and do not record no prior coverage. Free text is embedded with the model the summary vectors use (it needs the site's OpenAI key; when it cannot be embedded the command fails with the reason). "
         "Read the Stories it lists (papyrus stories show) before you decide whether the lead adds anything. This checks one lead against the whole archive; it is not the recent-Reference trend scan. Read only.",
         ("papyrus stories coverage 'Stuff treated an updated police release as a fresh story'", "papyrus stories coverage --reference ref-1 --limit 5", "papyrus stories coverage --url https://example.org/report", "papyrus stories coverage --story story-1"),
         positionals=(Positional("text", "text", variadic=True),), flags={"lineageId": "story"}),
    Verb("references:list", "references", "list", "Discover", "List References newest first.",
         "List References newest first, read from the table indexes. " + REFERENCE_LIST_HELP + " --since takes today (from the start of the site's day), a date (2026-12-01) or a span (7d, 36h, 2w). " + PAGE_HELP
         + _REFERENCE_BACKEND_HELP,
         ("papyrus references list --since today", "papyrus references list --sort prediction --limit 10"),
         cli_flags={"backend": "backend"}, local_inputs=("backend",)),
    Verb("references:search", "references", "search", "Discover", "Find References by the words in any text field, best first.",
         "Find References by the words in their title, authors, address, summary or captured text, best first. " + _FOUND + _REFERENCE_HELP,
         ("papyrus references search agent memory --limit 10", 'papyrus references search "climate bill" --status accepted'),
         positionals=(QUERY,)),
)

#: Flags the old commands had that no longer exist, by the words of the verb that replaced them: the unknown-flag error says so.
RETIRED_FLAGS = {
    ("stories list", "bucket"): "is not available; see papyrus stories list --help.",
    ("stories list", "max-stars"): "is not available; see papyrus stories search --help (--min-stars filters a search).",
    ("stories list", "stars"): "is not available; see papyrus stories search --help (--min-stars filters a search).",
    ("stories search", "bucket"): "is not available; see papyrus stories search --help.",
    ("stories search", "max-stars"): "is not available; see papyrus stories search --help (--min-stars is the floor).",
    ("stories search", "stars"): "is not available; see papyrus stories search --help (--min-stars is the floor).",
    ("stories list", "min-stars"): "is not available on a list; ranked or multi-field discovery is papyrus stories search.",
    ("stories list", "section"): "is not available on a list; ranked or multi-field discovery is papyrus stories search.",
    ("stories list", "sort"): "is not available on a list (it is newest first); ranked discovery is papyrus stories search.",
    ("stories list", "language"): "is not available on a list; ranked or multi-field discovery is papyrus stories search.",
    ("stories list", "include-archived"): "is not available on a list; ranked or multi-field discovery is papyrus stories search.",
    ("references list", "section"): "is not available on a list; ranked or multi-field discovery is papyrus references search.",
    ("references list", "min-stars"): "is not available on a list; ranked or multi-field discovery is papyrus references search.",
    ("references list", "min-prediction"): "is not available on a list; ranked or multi-field discovery is papyrus references search.",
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
                        str(row["title"] or row["headline"] or ""), str(row["lineageId"]), str(row.get("publicId") or "-"), str(row.get("publicUrl") or row.get("publicPath") or "-"),
                        ",".join(row.get("matchedIn") or [])]) for row in result.get("stories") or []]
    return [*lines, _footer(result, len(lines))]


def _reference_lines(result: dict, arguments: dict) -> list[str]:
    lines = ["\t".join([str(row["starRating"] or "-"), str(row["status"] or ""), "-" if row["prediction"] is None else f"{row['prediction']:.2f}",
                        _day(row["arrivedAt"] or row["publishedAt"] or row["updatedAt"]), str(row["title"] or ""), str(row["lineageId"]),
                        str(row["sourceUri"] or ""), ",".join(row.get("matchedIn") or [])]) for row in result.get("references") or []]
    return [*lines, _footer(result, len(lines))]


def _footer(result: dict, shown: int) -> str:
    """Search counts every match (``total``); a list reads an index page by page and knows only how many rows it shows."""
    count = f"total {result['total']}" if "total" in result else f"{shown} shown"
    return count + (f"; more: add --next-token {result['nextToken']}" if result.get("nextToken") else "")


def _evidence_text(item: dict) -> str:
    if item["source"] == "keyword":
        return f"keywords {', '.join(item['matched'])} ({item['matchedCount']} shared; {round(item['share'] * 100)}% of the lead's distinctive words{'; in its title or dek' if item['inTitleOrDek'] else ''})"
    if item["source"] == "references":
        return f"shares Reference {item.get('referenceTitle') or item['referenceLineageId']} ({item['referenceLineageId']}, {item.get('role') or 'linked'}; {item['how']})"
    return f"topic cluster {item['label']} (cluster {item['topicId']}, similarity {item['similarity']}, via {item['via']})"


def _coverage_lines(result: dict, arguments: dict) -> list[str]:
    lead = result["lead"]
    lines = ["\t".join(["stories", "coverage", "lead", lead["kind"], str(lead.get("title") or ""), str(lead.get("lineageId") or ""), f"{lead['words']} words"]),
             "\t".join(["stories", "coverage", "summary", result["summary"]])]
    for number, row in enumerate(result["hits"], 1):
        where = "published" if row["published"] else f"draft ({row['stage']})"
        lines.append("\t".join(["hit", str(number), where, f"{row['stars']} stars" if row.get("stars") else "unrated", str(row["title"] or ""), str(row["lineageId"]), row.get("console") or row["show"]]))
        if row.get("covers"):
            lines.append("\t".join(["covers", str(row["covers"])]))
        lines.extend("\t".join(["evidence", _evidence_text(item)]) for item in row["evidence"])
    for name, state in result["sources"].items():
        detail = f"{state['found']} Stor{'y' if state['found'] == 1 else 'ies'}" + (f"; {state['note']}" if state.get("note") else "")
        if state.get("placements"):
            detail += "; " + "; ".join(f"{p['via']} " + (f"in cluster {p['label']}" if p["inside"] else "outside every cluster") for p in state["placements"])
        if state.get("embedding"):
            detail += f"; embedded the lead with {state['embedding']['model']} ({state['embedding']['tokens']} tokens, ${state['embedding']['costUsd']:.6f})"
        lines.append("\t".join(["source", name, detail]))
    if result["total"] > len(result["hits"]):
        lines.append("\t".join(["stories", "coverage", f"{result['total']} related Stories; the {len(result['hits'])} best are shown, --limit shows more"]))
    if result.get("consoleNote"):
        lines.append("\t".join(["stories", "coverage", "console links unavailable", result["consoleNote"]]))
    return lines


TEXT_RENDERERS = {"stories coverage": _coverage_lines, "stories list": _story_lines, "stories search": _story_lines, "references list": _reference_lines, "references search": _reference_lines}
