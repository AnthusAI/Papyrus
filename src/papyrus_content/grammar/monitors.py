"""The ``papyrus monitors`` commands: what the site's monitors are collecting (PPY-50ce3b).

The editorial side only reads. It has no command that turns a monitor on or off. The worker commands (run, checkpoint, backfills, web queries) are command-line commands that pass the
words after them, unparsed, to the function they always ran; ``--help`` on one prints the text here.
"""
from ._flag_types import POSITIVE_COUNT, REPEATED_TEXT, SWITCH, TEXT, WHOLE_NUMBER
from ._wrapped import wrapped
from ..command_registry import OPERATOR_WRITE, Group, Positional, Verb, RID

GROUP = Group("monitors", "Automation", "What monitors collect.", ("Discover", "Operate"), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("monitors:list", "monitors", "list", "Discover", "List the site's monitoring feeds, or one page of a monitoring list.",
         "With no --section, list the site's monitoring feeds with the router state, usage and the site's automatic-acceptance status (the bar now, the editor votes behind it, the learned wait, what has been accepted, and how many more votes would lower the bar). --section runs, router-runs, items, email-submissions, classifier-status or feedback-waiting lists that list one page "
         "at a time; pass --cursor from the previous page to continue. --held narrows email-submissions to the held ones. --scope all (admins only) reads the whole pipeline instead of this "
         "site's publication. feedback-waiting counts the editor votes that still have no final receipt, per site, as the feedback pass last counted them (read-only; the answer says when it was counted). It reads through your papyrus login session, not through AWS credentials.",
         ("papyrus monitors list", "papyrus monitors list --section email-submissions --held", "papyrus monitors list --section feedback-waiting --scope all")),
    Verb("monitors:status", "monitors", "status", "Discover", "Read a monitor's settings, routing and when it runs next.",
         "Reads the monitor's definition as data: its type, whether it is enabled, its settings (the X account binding and read allowance only for an admin), the routing to your site, its last "
         "run and, for an X news monitor, each mode's frequency, window, last run and next run. --scope all (admins only) shows the routing to every site.",
         ("papyrus monitors status news-mom",), positionals=(RID,)),
    Verb("monitors:create", "monitors", "create", "Operate", "Create a monitor of any type, as data.",
         "Creates the monitor disabled. --type is one of the monitor types in `papyrus guide monitors` (X news: `papyrus guide x-news-monitors`); --settings is the type's settings as JSON (each type's settings are listed there) and --routing "
         "names your publication (its id, site and corpus). A refusal lists every problem. Spend settings (an X monitor's account binding and read allowance) are an admin's. A shared monitor "
         "(no routing of its own) is created by an admin with --scope all.",
         ('papyrus monitors create news-mom --type x-news --settings \'{"newsModes": {"sections": {}}}\' --routing \'{"publicationId": "mine", "site": "mine.example", "corpusId": "knowledge-corpus-mine"}\'',),
         positionals=(RID,)),
    Verb("monitors:update", "monitors", "update", "Operate", "Change a monitor's settings or your site's routing to it.",
         "--settings changes the monitor's own settings (merged over the stored ones and checked together); --routing changes your site's routing entry. On a shared monitor a site changes only its "
         "routing; its source settings need an admin with --scope all. Every change is recorded with who made it.",
         ('papyrus monitors update news-mom --settings \'{"newsModes": {"searches": {"queries": ["a search"], "everyDays": 1, "windowHours": 24}}}\'',), positionals=(RID,)),
    Verb("monitors:run", "monitors", "run", "Operate", "Run a monitor now, in the background.",
         "Starts one run of the monitor now through the collector, ignoring an X news mode's interval (--mode runs only that mode). It needs a monitor you may change and an enabled one. "
         "Read the result with monitors status. The site's X read budget still applies: a call that would pass it is not made.",
         ("papyrus monitors run news-mom --mode searches",), positionals=(RID,)),
    Verb("monitors:enable", "monitors", "enable", "Operate", "Let a monitor run.", "Enables the monitor. Schedules stay off until Always-on is ready: a monitor runs when you run it by hand.",
         ("papyrus monitors enable news-mom",), positionals=(RID,)),
    Verb("monitors:disable", "monitors", "disable", "Operate", "Stop a monitor from running.", "Disables the monitor: it is skipped, even by a manual run, until it is enabled again.",
         ("papyrus monitors disable news-mom",), positionals=(RID,)),
    Verb("monitors:prime-rubric", "monitors", "prime-rubric", "Operate", "Show, or send, the rubric that primes your site's classifier.",
         "Without --send it only shows: the exact text that would be sent to the classifier (written by a model from your site's mission, policies and section guidance, in its own words, and saved until those change; writing it costs a cent or two against the site's AI budget), its length in characters and its fingerprint, "
         "and whether it would be sent (not if the same text was already primed). It makes no Cyclotron call and changes nothing. With --send (a site admin's, with --reason) it sends that text for this one monitor and "
         "your site's publication, ignoring the hourly priming switch, and answers Cyclotron's outcome (filled, replaced, primed or hint) and revision. It never replaces a rubric a retrain wrote. "
         "A site admin may give the exact text in the body instead: no model writes anything, the preview shows that text with its length and fingerprint, and --send sends exactly it. --replaces FINGERPRINT names the rubric "
         "Papyrus last sent that this text is meant to replace; the command is refused if Papyrus last sent a different one (Papyrus can only check what it sent itself, not what Cyclotron holds).",
         ("papyrus monitors prime-rubric web-machines-on-machines", 'papyrus monitors prime-rubric web-machines-on-machines --send --reason "first priming"'), positionals=(RID,)),
    Verb("monitors:pause", "monitors", "pause", "Operate", "Stop one site's deliveries from a monitor, or from every monitor.",
         "Sets only `paused` on that publication's routing entry, on the monitor named by --monitor or on every monitor that routes to it. Every other site's entry is left exactly as it is. "
         "--dry-run lists what would change and writes nothing; otherwise --reason is required and is recorded with who made the change. Nothing already stored is deleted: deliveries still waiting stay "
         "as they are and carry on after `monitors resume`. A site admin pauses their own site; any other site needs an admin with --scope all.",
         ("papyrus monitors pause data-parade --dry-run", 'papyrus monitors pause data-parade --monitor web-data-parade --reason "the old site is gone" --scope all'),
         positionals=(Positional("publication", "publication"),)),
    Verb("monitors:resume", "monitors", "resume", "Operate", "Let a site receive deliveries from a monitor again.",
         "The reverse of `monitors pause`: sets only `paused` back to false on that publication's routing entry, on one monitor or every monitor that holds it, with the same dry run, reason and rights.",
         ("papyrus monitors resume data-parade --dry-run",), positionals=(Positional("publication", "publication"),)),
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
    wrapped("monitors", "migrate", "monitoring_commands:migrate_command", "Operate", "Move monitor definitions into the monitoring table (dry run first).",
            "Seeds the roster from the monitors file and moves the saved-posts entries of the stack parameter into each monitor's own record. Prints what it would do and writes only with --apply; "
            "running it again changes nothing. The router configs are already in the table and are not copied.", "--monitors-file monitors.txt", lane=OPERATOR_WRITE, writes=True,
            options={"monitors-file": TEXT, "saved-posts-parameter": TEXT, "saved-posts-version": POSITIVE_COUNT, "apply": SWITCH}, required=("monitors-file",)),
)
