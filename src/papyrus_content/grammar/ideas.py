"""The ``papyrus ideas`` commands: digest the References, generate story ideas from them, and export what editors decided about the ideas (PPY-e509d3).

Every command is a command-line command that passes the words after it, unparsed, to the function it always ran. Ideas are private Stories at the idea stage (or local
files with ``--store json``); an editor accepts one by moving it forward and declines it by spiking it with a reason.
"""
from ..command_registry import CLI_ANY, PAGE_HELP, RID, Group, Verb
from ._flag_types import NUMBER, POSITIVE_COUNT, REPEATED_TEXT, SWITCH, TEXT, WHOLE_NUMBER
from ._wrapped import wrapped

GROUP = Group("ideas", "Automation", "Generate story ideas and export what editors decided.", ("Generate", "Review & Export"), cli_migrated=True, sub_nouns={"packs": "The context packs the newsroom's signals found."})

_IDEAS = "ideas.commands:"
_MODEL = "Needs a model key (OPENAI_API_KEY)."
STORE = {"type": "string", "enum": ["items", "json"]}
GENERATION_OPTIONS = {"model": TEXT, "dedupe-threshold": NUMBER, "max-cost-usd": NUMBER, "story-days": POSITIVE_COUNT, "out": TEXT, "report": TEXT, "json": SWITCH}
_STORE = "--store items (the default) files the ideas as Stories at the idea stage; --store json keeps them as local files only."

VERBS = (
    Verb("ideas:packs-list", "ideas", "list", "Generate", "List the context packs the newsroom's signals found today.",
         f"List the context packs the router's last plan found (conversation, acceptance, resurfaced, hub and cluster signals): each with its signal, anchor, the window found and its corrected significance, "
         f"the accepted References it holds and whether an idea already covers its anchor. It reads one stored file: no model is called and nothing is written or filed. {PAGE_HELP}",
         ("papyrus ideas packs list", "papyrus ideas packs list --limit 5"), sub_noun="packs"),
    Verb("ideas:packs-show", "ideas", "show", "Generate", "Show one context pack with its References.",
         "Show one pack from `ideas packs list`: its signal and window, its concepts, each Reference with its summary (a pending Reference is marked not yet accepted, as context only) and the idea that already covers its anchor. "
         "It reads one stored file: no model is called and nothing is written.", ("papyrus ideas packs show pack-0123456789ab",), positionals=(RID,), sub_noun="packs"),
    wrapped("ideas", "write-digest", f"{_IDEAS}digest_command", "Generate", "Digest recent References by section and label into a local file.",
            "Digests recent References by section and "
            "Cyclotron label (not by concept cluster or link) and writes a local file; it changes nothing on the site.", "--publication shipped --since 7d", lane=CLI_ANY, writes=False, options={"publication": TEXT, "since": TEXT, "status": TEXT, "max-references": POSITIVE_COUNT, "excerpts": SWITCH, "out": TEXT, "json": SWITCH}, required=("publication",)),
    wrapped("ideas", "generate-from-digest", f"{_IDEAS}synthesize_command", "Generate", "Write private story ideas from a digest and file them.",
            "Takes a digest by --digest, or builds one from --since, --status and --excerpts. --max is how many ideas to write (default 5). "
            f"{_STORE} {_MODEL}", "--publication shipped --since 7d --max 5", lane=CLI_ANY, writes=True, options={"publication": TEXT, "digest": TEXT, "since": TEXT, "status": TEXT, "excerpts": SWITCH, "max-references": POSITIVE_COUNT, "max": POSITIVE_COUNT, "store": STORE, "feedback": TEXT, **GENERATION_OPTIONS}, required=("publication",)),
    wrapped("ideas", "generate-from-trends", f"{_IDEAS}trends_command", "Generate", "File ideas from a weekly knowledge snapshot's trends.",
            "--exclude-host skips a source host and may be repeated. It writes unless --dry-run. "
            f"{_STORE} {_MODEL}",
            "--site shipped --snapshot knowledge/index.json --dry-run", lane=CLI_ANY, writes=True, options={"site": TEXT, "snapshot": TEXT, "store": STORE, "dry-run": SWITCH, "max": POSITIVE_COUNT, "trend-config": TEXT, "exclude-host": REPEATED_TEXT, **GENERATION_OPTIONS}, required=("site", "snapshot")),
    wrapped("ideas", "generate-from-monitors", f"{_IDEAS}monitor_stories_command", "Generate", "File a cited idea for monitored References that have none.",
            "--packs-only and --single-only cannot be used together. It writes unless --dry-run. "
            f"{_STORE} {_MODEL}",
            "--site shipped --limit 3 --dry-run", lane=CLI_ANY, writes=True, options={"site": TEXT, "corpus-key": TEXT, "limit": POSITIVE_COUNT, "since": TEXT, "status": TEXT, "store": STORE, "dry-run": SWITCH, "exclude-host": REPEATED_TEXT, "packs-only": SWITCH, "single-only": SWITCH, **GENERATION_OPTIONS}, required=("site",)),
    wrapped("ideas", "convert-old-proposals", f"{_IDEAS}migrate_proposals_command", "Generate", "Move open story-draft Proposals to Stories at the idea stage.",
            "A dry run unless --write; it needs an editor session (papyrus login).", "--json", lane=CLI_ANY, writes=False, options={"write": SWITCH, "json": SWITCH}),
    wrapped("ideas", "export-decisions", f"{_IDEAS}labels_command", "Review & Export", "Export editors' accept and decline decisions as JSON Lines.",
            "The decisions editors made on generated ideas, as JSON Lines for a Cyclotron's priming import. It reads only.", "--out ideas-decisions.jsonl", lane=CLI_ANY, writes=False, options={"out": TEXT}),
    wrapped("ideas", "choose-for-sections", f"{_IDEAS}select_command", "Review & Export", "Select Stories for a feed or page by the site's signals.",
            "Pick the best ideas of one section (--section) or of every section (--all-sections) for research; --dry-run calls the model and writes nothing. docs/idea-selection.md explains the choice.", lane=CLI_ANY, writes=True, options={"section": TEXT, "all-sections": SWITCH, "recent-section": TEXT, "recent-site": TEXT, "max-new-stories": WHOLE_NUMBER, "per-days": WHOLE_NUMBER, "again": SWITCH, "model": TEXT, "dry-run": SWITCH, "json": SWITCH}),
)

