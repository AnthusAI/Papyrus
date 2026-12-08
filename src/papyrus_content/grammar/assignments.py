"""The ``papyrus assignments`` commands."""
from ..command_registry import Group, Verb, RID, PAGE_HELP

GROUP = Group("assignments", "Automation", "Work handed to people and agents.", ("Discover",))

VERBS: tuple[Verb, ...] = (
    Verb("assignments:list", "assignments", "list", "Discover", "List the Assignments for one Story.",
         f"List the Assignments for the Story named by --story. {PAGE_HELP}", ("papyrus assignments list --story story-1",), flags={"storyLineageId": "story"}),
    Verb("assignments:show", "assignments", "show", "Discover", "Read one Assignment.",
         "Read an Assignment by its id.", ("papyrus assignments show assignment-7",), positionals=(RID,)),
)
