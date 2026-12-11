"""The ``papyrus editions`` commands: plan an edition, dispatch its research and reporting, and purge editions (PPY-e509d3).

Each command passes the words after it, unparsed, to the function it always ran. They need a publication that has editions turned on.
"""
from ..command_registry import CLI_ANY, Group
from ._flag_types import SWITCH, TEXT, WHOLE_NUMBER
from ._wrapped import wrapped

GROUP = Group("editions", "Editorial & Visuals", "Plan an edition, dispatch its work and purge old ones.", ("Plan", "Dispatch", "Clean Up"), cli_migrated=True)

_EDITIONS = "editions_commands:"
PLANNING_OPTIONS = {
    "date": TEXT, "slug": TEXT, "section-budgets": TEXT, "section-targets": TEXT, "top-desks": TEXT, "slots": WHOLE_NUMBER, "ratio": TEXT, "max-assignments": WHOLE_NUMBER, "rotating-sections": TEXT,
    "focus-categories": TEXT, "track-lenses": TEXT, "context-profile": TEXT, "target-system-type": TEXT, "category-key": TEXT, "corpus-key": TEXT, "output": TEXT, "signal-report": TEXT, "dry-run": SWITCH, "json": SWITCH,
}

VERBS = (
    wrapped("editions", "plan", f"{_EDITIONS}editions_plan", "Plan", "Plan an edition from the section budgets and the signals.",
            "--date is the edition's day (YYYY-MM-DD); --section-budgets is a:2,b:1. It prints the plan and writes nothing to the "
            "site; dispatch-research and dispatch-reporting create the Assignments.", "--date 2026-12-08 --section-budgets culture:2,methods:1", lane=CLI_ANY, writes=False, options=PLANNING_OPTIONS, required=("date",)),
    wrapped("editions", "dispatch-research", f"{_EDITIONS}editions_dispatch_research", "Dispatch", "Create research Assignments for an edition.",
            "Takes the planning flags of editions plan; it writes unless --dry-run is given.", "--date 2026-12-08 --dry-run", lane=CLI_ANY, writes=True,
            options=PLANNING_OPTIONS, required=("date",)),
    wrapped("editions", "dispatch-reporting", f"{_EDITIONS}editions_dispatch_reporting", "Dispatch", "Create reporting Assignments for an edition.",
            "Takes the planning flags of editions plan; it writes unless --dry-run is given.", "--date 2026-12-08 --dry-run", lane=CLI_ANY, writes=True,
            options=PLANNING_OPTIONS, required=("date",)),
    wrapped("editions", "purge", f"{_EDITIONS}editions_purge", "Clean Up", "Delete one edition or all of them, with or without their items.",
            "Name one edition with --edition (id, slug or date) or every edition with --all. It deletes unless --dry-run is given; a dry run lists what would go.",
            "--mode edition-only --edition 2026-12-08 --dry-run", lane=CLI_ANY, writes=True,
            options={"mode": {"type": "string", "enum": ["edition-only", "edition-and-items"]}, "edition": TEXT, "all": SWITCH, "dry-run": SWITCH, "json": SWITCH}, required=("mode",)),
)

