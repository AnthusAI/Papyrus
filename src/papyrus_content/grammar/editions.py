"""The ``papyrus editions`` commands: plan an edition, dispatch its research and reporting, and purge editions (PPY-e509d3).

Each command passes the words after it, unparsed, to the function it always ran. They need a publication that has editions turned on.
"""
from ..command_registry import CLI_ANY, Group
from ._wrapped import wrapped

GROUP = Group("editions", "Editorial & Visuals", "Plan an edition, dispatch its work and purge old ones.", ("Plan", "Dispatch", "Clean Up"), cli_migrated=True)

_EDITIONS = "editions_commands:"

VERBS = (
    wrapped("editions", "plan", f"{_EDITIONS}editions_plan", "Plan", "Plan an edition from the section budgets and the signals.",
            "Usage: --date YYYY-MM-DD [--section-budgets a:2,b:1] [--signal-report FILE] [--json] and the other flags it always took. It prints the plan and writes nothing to the "
            "site; dispatch-research and dispatch-reporting create the Assignments.", "--date 2026-12-08 --section-budgets culture:2,methods:1", lane=CLI_ANY, writes=False),
    wrapped("editions", "dispatch-research", f"{_EDITIONS}editions_dispatch_research", "Dispatch", "Create research Assignments for an edition.",
            "Takes the flags it always took (the edition's date, the section budgets, --dry-run to preview); it writes unless --dry-run is given.", lane=CLI_ANY, writes=True),
    wrapped("editions", "dispatch-reporting", f"{_EDITIONS}editions_dispatch_reporting", "Dispatch", "Create reporting Assignments for an edition.",
            "Takes the flags it always took (the edition's date, the section budgets, --dry-run to preview); it writes unless --dry-run is given.", lane=CLI_ANY, writes=True),
    wrapped("editions", "purge", f"{_EDITIONS}editions_purge", "Clean Up", "Delete one edition or all of them, with or without their items.",
            "Usage: --mode edition-only|edition-and-items (--edition ID|SLUG|DATE | --all) [--dry-run] [--json]. It deletes unless --dry-run is given; a dry run lists what would go.",
            "--mode edition-only --edition 2026-12-08 --dry-run", lane=CLI_ANY, writes=True),
)

FORMER = ()
