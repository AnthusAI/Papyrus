"""The ``papyrus ideas`` commands: digest the References, generate story ideas from them, and export what editors decided about the ideas (PPY-e509d3).

Every command is a command-line command that passes the words after it, unparsed, to the function it always ran. Ideas are private Stories at the idea stage (or local
files with ``--store json``); an editor accepts one by moving it forward and declines it by spiking it with a reason.
"""
from ..command_registry import CLI_ANY, Former, Group
from ._wrapped import wrapped

GROUP = Group("ideas", "Automation", "Generate story ideas and export what editors decided.", ("Generate", "Review & Export"), cli_migrated=True)

_IDEAS = "ideas.commands:"
_MODEL = "Needs a model key (OPENAI_API_KEY)."
_STORE = "--store items (the default) files the ideas as Stories at the idea stage; --store json keeps them as local files only."

VERBS = (
    wrapped("ideas", "write-digest", f"{_IDEAS}digest_command", "Generate", "Digest recent References by section and label into a local file.",
            "Usage: --publication KEY [--since 7d] [--status accepted[,pending]] [--max-references N] [--excerpts] [--out DIR] [--json]. Digests recent References by section and "
            "Cyclotron label (not by concept cluster or link) and writes a local file; it changes nothing on the site.", "--publication shipped --since 7d", lane=CLI_ANY, writes=False),
    wrapped("ideas", "generate-from-digest", f"{_IDEAS}synthesize_command", "Generate", "Write private story ideas from a digest and file them.",
            "Usage: --publication KEY [--digest ID|PATH | --since 7d [--status ...] [--excerpts]] [--max 5] [--store items|json] [--feedback FILE] [--model NAME] "
            f"[--dedupe-threshold X] [--max-cost-usd 0.50] [--story-days N] [--out DIR] [--report FILE] [--json]. {_STORE} {_MODEL}", "--publication shipped --since 7d --max 5", lane=CLI_ANY, writes=True),
    wrapped("ideas", "generate-from-trends", f"{_IDEAS}trends_command", "Generate", "File ideas from a weekly knowledge snapshot's trends.",
            "Usage: --site KEY --snapshot PATH|URL [--store items|json] [--dry-run] [--max 3] [--trend-config FILE] [--model NAME] [--dedupe-threshold X] [--max-cost-usd 0.50] "
            f"[--story-days N] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json]. It writes unless --dry-run. {_STORE} {_MODEL}",
            "--site shipped --snapshot knowledge/index.json --dry-run", lane=CLI_ANY, writes=True),
    wrapped("ideas", "generate-from-monitors", f"{_IDEAS}monitor_stories_command", "Generate", "File a cited idea for monitored References that have none.",
            "Usage: --site KEY [--corpus-key KEY] [--limit 3] [--since 7d] [--status accepted[,pending]] [--store items|json] [--dry-run] [--model NAME] [--dedupe-threshold X] "
            f"[--max-cost-usd 0.50] [--story-days N] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json] [--packs-only | --single-only]. {_STORE} {_MODEL}",
            "--site shipped --limit 3 --dry-run", lane=CLI_ANY, writes=True),
    wrapped("ideas", "convert-old-proposals", f"{_IDEAS}migrate_proposals_command", "Generate", "Move open story-draft Proposals to Stories at the idea stage.",
            "Usage: [--write] [--json]. A dry run unless --write; it needs an editor session (papyrus login).", "--json", lane=CLI_ANY, writes=False),
    wrapped("ideas", "export-decisions", f"{_IDEAS}labels_command", "Review & Export", "Export editors' accept and decline decisions as JSON Lines.",
            "Usage: [--out FILE]. The decisions editors made on generated ideas, as JSON Lines for a Cyclotron's priming import. It reads only.", "--out ideas-decisions.jsonl", lane=CLI_ANY, writes=False),
    wrapped("ideas", "choose-for-sections", f"{_IDEAS}select_command", "Review & Export", "Select Stories for a feed or page by the site's signals.",
            "Takes the flags it always took; the idea pipeline guide (docs/idea-selection.md) lists them.", lane=CLI_ANY, writes=True),
)

FORMER = (
    Former("ideas digest", ("ideas write-digest",)), Former("ideas synthesize", ("ideas generate-from-digest",)), Former("ideas trends", ("ideas generate-from-trends",)),
    Former("ideas monitor-stories", ("ideas generate-from-monitors",)), Former("ideas migrate-proposals", ("ideas convert-old-proposals",)),
    Former("ideas labels", ("ideas export-decisions",)), Former("ideas select", ("ideas choose-for-sections",)),
)
