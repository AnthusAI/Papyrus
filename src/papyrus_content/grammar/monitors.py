"""The ``papyrus monitors`` commands: what the site's monitors are collecting (PPY-50ce3b).

The editorial side only reads. It has no command that turns a monitor on or off. The worker commands (run, checkpoint, backfills, web queries) are command-line commands that pass the
words after them, unparsed, to the function they always ran; ``--help`` on one prints the text here.
"""
from ._flag_types import POSITIVE_COUNT, REPEATED_TEXT, SWITCH, TEXT, WHOLE_NUMBER
from ._wrapped import wrapped
from ..command_registry import OPERATOR_WRITE, Group, Verb, RID

GROUP = Group("monitors", "Automation", "What monitors collect.", ("Discover", "Operate"), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("monitors:list", "monitors", "list", "Discover", "List the site's monitoring feeds, or one page of a monitoring list.",
         "With no --section, list the site's monitoring feeds with the router state, usage and the site's automatic-acceptance status (the bar now, the editor votes behind it, the learned wait, what has been accepted, and how many more votes would lower the bar). --section runs, router-runs, items, email-submissions or classifier-status lists that list one page "
         "at a time; pass --cursor from the previous page to continue. --held narrows email-submissions to the held ones. --scope all (admins only) reads the whole pipeline instead of this "
         "site's publication. It reads through your papyrus login session, not through AWS credentials.",
         ("papyrus monitors list", "papyrus monitors list --section email-submissions --held")),
    Verb("monitors:show", "monitors", "show", "Discover", "Read one monitoring feed.", "Read one monitoring feed by its id, as monitors list shows it.", ("papyrus monitors show hn",), positionals=(RID,)),
)


_EXAMPLE_FLAGS = {
    "run-worker": "--config monitors/hn.json --auth iam", "show-checkpoint": "--config monitors/hn.json", "collect-local": "--directory ~/hn-queue", "backfill-history": "--monitor hf --since 2026-01-01T00:00:00Z",
    "backfill-decision-relations": "--monitor hn", "draft-web-queries": "--publication anth-us",
}


def _worker(words: str, function: str, summary: str, help_text: str, *, writes: bool, options: dict, required: tuple[str, ...] = ()) -> Verb:
    return wrapped("monitors", words, f"monitoring_commands:{function}", "Operate", summary, help_text, _EXAMPLE_FLAGS[words], lane=OPERATOR_WRITE, writes=writes, options=options, required=required)


VERBS += (
    _worker("run-worker", "run_worker_command", "Collect one due Hacker News batch through the worker intake.",
            "--watch is an explicit local loop and installs no scheduler; --force is one recovery run before it is due.", writes=True,
            options={"config": TEXT, "auth": {"type": "string", "enum": ["iam"]}, "watch": SWITCH, "max-runs": WHOLE_NUMBER, "force": SWITCH}, required=("config", "auth")),
    _worker("show-checkpoint", "show_checkpoint_command", "Read the worker's local checkpoint.", "Reads the checkpoint file only: no source or backend calls.", writes=False, options={"config": TEXT}, required=("config",)),
    _worker("collect-local", "collect_local_command", "Collect public Hacker News RSS into private review files.",
            "No app sign-in and no classification.", writes=True,
            options={"directory": TEXT, "interval-seconds": WHOLE_NUMBER, "shown-records": TEXT}, required=("directory",)),
    _worker("backfill-history", "backfill_history_command", "Load a Hugging Face monitor's history for its configured filters.",
            "Pages the whole window, waits out rate limits and can be interrupted and resumed; nothing is written without --apply.", writes=True,
            options={"monitor": TEXT, "since": TEXT, "until": TEXT, "apply": SWITCH}, required=("monitor", "since")),
    _worker("backfill-decision-relations", "backfill_decision_relations_command", "Write the relevance-decision relations the router left out.",
            "A dry run unless --apply; --apply and --dry-run exclude each other.", writes=True,
            options={"monitor": TEXT, "publication": REPEATED_TEXT, "since": TEXT, "apply": SWITCH, "dry-run": SWITCH}),
    _worker("draft-web-queries", "draft_web_queries_command", "Draft one web-search query for each enabled section and for the site.",
            "Name one publication with --publication or every one with --all. It shows which old queries retire; it writes only with --execute; --approved-by needs --execute.", writes=True,
            options={"publication": TEXT, "all": SWITCH, "execute": SWITCH, "approved-by": TEXT, "retire-editor": SWITCH, "out": TEXT}),
)

