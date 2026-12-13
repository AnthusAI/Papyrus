"""The ``papyrus topics`` commands: what the References are about, and what is rising (plan of record PPY-2bb2a9)."""
from ..command_registry import PAGE_HELP, RID, OPERATOR_WRITE, Group, Verb
from ._flag_types import TEXT
from ._wrapped import wrapped

GROUP = Group("topics", "Daily & Discovery", "Topic analyses of the References, by Section and period.", ("Analyse", "Read"), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("topics:model", "topics", "model", "Analyse", "Start a topic analysis of a scope and period, or preview it.",
         "Name a scope (--section, or the whole publication), a period on the source publication date (--period week|month|quarter|year, ending today in the site's time zone, or --from DATE --to DATE as YYYY-MM-DD) "
         "and a sample size (--sample N, default 2000). --dry-run answers with how many ready References are in scope, how many are left out and why, the number sampled, the fraction and the totals per day, "
         "and fits nothing and calls no model. When the scope holds more than the sample, every day keeps the same fraction, so a topic's share over time is not biased; the same --seed and an unchanged scope draw the same References. "
         "A Reference counts as ready when it is in the scope and has a summary vector; stale vectors and missing text are found when the fit reads the sampled summaries, and the run records what it dropped. "
         "Only accepted References with a source date are in any period. Without --dry-run it records a run and returns its run id at once; the same request returns the stored run and never fits twice. "
         "A signed-in editor's own session records the run (the site's data API stores it); the hosted tools record it the same way. "
         "Until the shared job stack exists an operator fits a run by hand with papyrus topics fit --run RUN.",
         ("papyrus topics model --section security --period quarter --dry-run", "papyrus topics model --from 2026-03-01 --to 2026-05-31 --sample 500 --dry-run"),
         flags={"fromDay": "from", "toDay": "to", "dryRun": "dry-run"}),
    Verb("topics:list", "topics", "list", "Read", "List an analysis's topics with counts, direction and examples.",
         "Read one analysis: with --run RUN, or the latest finished run for exactly the same scope flags as `topics model` (--section, --period or --from and --to, --sample, --seed); with none it says there is "
         "none and how to start one. Each topic has a label, keywords, a count and share of the sample (every count says it is of the sample, the fraction and the scope total), a direction (rising, with "
         "the window found and its corrected significance, or none) and its representative References. --uncovered lists only the topics none of whose sampled References is linked to a Story (any stage, a spiked one included), "
         "read through the links for those References only. A run where most documents fall in no topic ends 'not enough to cluster' with its counts.",
         ("papyrus topics list --run topics-0123456789abcdef", "papyrus topics list --section security --period quarter"),
         flags={"fromDay": "from", "toDay": "to"}),
    Verb("topics:context", "topics", "context", "Analyse", "Place the pending References into an analysis's clusters.",
         "Take a finished analysis (--run RUN, or the same scope flags as `topics list`) and place every pending Reference into its clusters: inside the nearest cluster it reaches, or outside every cluster. "
         "A cluster's reach is taken from its own accepted members (the least similar member to its centre), so no threshold is set by hand. For each cluster it reports the accepted References, the pending "
         "References inside it and the published Stories linked to its members with their star ratings: the facts the Cyclotron is given as context for a pending Reference. It reads the pending References by index and "
         "their summary vectors by key, only for the pending References it has not placed under this run before; no score is computed and no model is called. The result is stored beside the run, from a signed-in editor's own session too.",
         ("papyrus topics context --run topics-0123456789abcdef",), flags={"fromDay": "from", "toDay": "to"}),
    Verb("topics:show", "topics", "show", "Read", "Show one topic: keywords, trend window and example References.",
         "Show one topic of an analysis, chosen like `topics list` (--run, or the same scope flags), with its trend window, its representative References, the Stories linked to its members (with stage, status and link roles) and, for a covered topic, "
         "the members whose source date is after the Story's last version (new evidence). The member list is `topics members`.",
         ("papyrus topics show 3 --run topics-0123456789abcdef",), positionals=(RID,), flags={"fromDay": "from", "toDay": "to"}),
    Verb("topics:members", "topics", "members", "Read", "List the sampled References that belong to one topic.",
         f"List the sampled References of one topic, oldest source date first, chosen like `topics list`. {PAGE_HELP}",
         ("papyrus topics members 3 --run topics-0123456789abcdef --limit 20",), positionals=(RID,), flags={"fromDay": "from", "toDay": "to"}),
    wrapped("topics", "fit", "topics_commands:topics_fit", "Analyse", "Fit a recorded topic analysis by hand.",
            "Until the shared job stack exists (PPY-4e2423) an operator fits a run that `topics model` recorded: it reads the run's saved sample, the sampled References' summary vectors and "
            "summaries (nothing is embedded), drops the documents with no vector or no text and records how many, fits with Biblicus, stores the analysis as the run's output and records the label "
            "model's calls, tokens and cost on the run. Run it where Biblicus and BERTopic are installed. A run fits once.",
            "--run topics-0123456789abcdef", lane=OPERATOR_WRITE, writes=True, options={"run": TEXT}, required=("run",)),
)
