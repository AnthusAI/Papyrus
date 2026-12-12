"""The ``papyrus topics`` commands: what the References are about, and what is rising (plan of record PPY-2bb2a9)."""
from ..command_registry import Group, Verb

GROUP = Group("topics", "Daily & Discovery", "Topic analyses of the References, by Section and period.", ("Analyse",), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("topics:model", "topics", "model", "Analyse", "Preview what a topic analysis would read for a scope and period.",
         "Name a scope (--section, or the whole publication), a period on the source publication date (--period week|month|quarter|year, ending today in the site's time zone, or --from DATE --to DATE as YYYY-MM-DD) "
         "and a sample size (--sample N, default 2000). --dry-run answers with how many ready References are in scope, how many are left out and why, the number sampled, the fraction and the totals per day, "
         "and fits nothing and calls no model. When the scope holds more than the sample, every day keeps the same fraction, so a topic's share over time is not biased; the same --seed and an unchanged scope draw the same References. "
         "A Reference counts as ready when it is in the scope and has a summary vector; stale vectors and missing text are found when the fit reads the sampled summaries, and the run records what it dropped. "
         "Only accepted References with a source date are in any period. Fitting is not available yet: --dry-run is required.",
         ("papyrus topics model --section security --period quarter --dry-run", "papyrus topics model --from 2026-03-01 --to 2026-05-31 --sample 500 --dry-run"),
         flags={"fromDay": "from", "toDay": "to", "dryRun": "dry-run"}),
)
