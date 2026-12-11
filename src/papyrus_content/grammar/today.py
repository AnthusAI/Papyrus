"""The ``papyrus today`` command: what needs a person today, what the agents did and what it cost."""
from ..command_registry import Group, Verb

GROUP = Group("today", "Daily & Discovery", "What needs a person today, what agents did, and what it cost.", ("Discover",), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("today:show", "today", "", "Discover", "What needs a person today, what the agents did and what it cost.",
         "Show Today: first what only a person can move (Waiting for you and Needs attention, each with its one action) and what is due in the site's time zone, "
         "then what the agents did on one day: runs per responsibility by outcome, the reasons for doing nothing, the agents that did not run, and cost. "
         "--day is YYYY-MM-DD (default: today) and --time-zone a zone name such as America/New_York (default: the site's own). --runs also lists each run. "
         "Needs attention shows its first 10 items and says how many there are in all; --attention-limit N (1 to 200) sets the page and --attention-next-token, from the previous answer's "
         "next-page token, continues. "
         "Editors and admins only.",
         ("papyrus today", "papyrus today --day 2026-12-07 --time-zone America/New_York --runs", "papyrus today --attention-limit 50 --attention-next-token 10"), view="queue"),
)


def _text(result: dict, arguments: dict) -> list[str]:
    from ..today import render, run_lines

    return render(result) + (run_lines(result) if arguments.get("runs") else [])


TEXT_RENDERERS = {"today": _text}
