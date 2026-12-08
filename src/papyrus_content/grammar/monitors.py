"""The ``papyrus monitors`` commands: what the site's monitors are collecting (PPY-50ce3b).

The editorial side only reads. It has no command that turns a monitor on or off. The worker commands (run, checkpoint, backfills, web queries) are command-line commands that pass the
words after them, unparsed, to the function they always ran; ``--help`` on one prints the text here.
"""
from ._wrapped import wrapped
from ..command_registry import OPERATOR_WRITE, Former, Group, Verb, RID

GROUP = Group("monitors", "Automation", "What monitors collect.", ("Discover", "Operate"), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("monitors:list", "monitors", "list", "Discover", "List the site's monitoring feeds, or one page of a monitoring list.",
         "With no --section, list the site's monitoring feeds with the router state and usage. --section runs, router-runs, items, email-submissions or classifier-status lists that list one page "
         "at a time; pass --cursor from the previous page to continue. --held narrows email-submissions to the held ones. --scope all (admins only) reads the whole pipeline instead of this "
         "site's publication. It reads through your papyrus login session, not through AWS credentials.",
         ("papyrus monitors list", "papyrus monitors list --section email-submissions --held")),
    Verb("monitors:show", "monitors", "show", "Discover", "Read one monitoring feed.", "Read one monitoring feed by its id, as monitors list shows it.", ("papyrus monitors show hn",), positionals=(RID,)),
)


_EXAMPLE_FLAGS = {
    "run-worker": "--config monitors/hn.json --auth iam", "show-checkpoint": "--config monitors/hn.json", "collect-local": "--directory ~/hn-queue", "backfill-history": "--monitor hf --since 2026-01-01T00:00:00Z",
    "backfill-decision-relations": "--monitor hn", "draft-web-queries": "--publication anth-us",
}


def _worker(words: str, function: str, summary: str, help_text: str, *, writes: bool) -> Verb:
    return wrapped("monitors", words, f"monitoring_commands:{function}", "Operate", summary, help_text, _EXAMPLE_FLAGS[words], lane=OPERATOR_WRITE, writes=writes)


VERBS += (
    _worker("run-worker", "run_worker_command", "Collect one due Hacker News batch through the worker intake.",
            "Usage: --config FILE --auth iam [--watch] [--max-runs N] [--force]. --watch is an explicit local loop and installs no scheduler; --force is one recovery run before it is due.", writes=True),
    _worker("show-checkpoint", "show_checkpoint_command", "Read the worker's local checkpoint.", "Usage: --config FILE. Reads the checkpoint file only: no source or backend calls.", writes=False),
    _worker("collect-local", "collect_local_command", "Collect public Hacker News RSS into private review files.",
            "Usage: --directory DIR [--interval-seconds N] [--shown-records FILE]. No app sign-in and no classification.", writes=True),
    _worker("backfill-history", "backfill_history_command", "Load a Hugging Face monitor's history for its configured filters.",
            "Usage: --monitor ID --since ISO_TIME [--until ISO_TIME] [--apply]. Pages the whole window, waits out rate limits and can be interrupted and resumed; nothing is written without --apply.", writes=True),
    _worker("backfill-decision-relations", "backfill_decision_relations_command", "Write the relevance-decision relations the router left out.",
            "Usage: [--monitor ID] [--publication ID ...] [--since ISO_TIME] [--apply]. A dry run unless --apply.", writes=True),
    _worker("draft-web-queries", "draft_web_queries_command", "Draft one web-search query for each enabled section and for the site.",
            "Usage: (--publication ID | --all) [--execute [--approved-by NAME]] [--retire-editor] [--out FILE]. It shows which old queries retire; it writes only with --execute.", writes=True),
)

FORMER = (
    Former("monitors overview", ("monitors list",)), Former("monitors page", ("monitors list",)), Former("monitors run", ("monitors run-worker",)),
    Former("monitors status", ("monitors show-checkpoint",)), Former("monitors backfill", ("monitors backfill-history",)), Former("monitors web-queries", ("monitors draft-web-queries",)),
)
