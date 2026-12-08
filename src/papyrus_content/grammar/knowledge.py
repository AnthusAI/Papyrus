"""The ``papyrus knowledge`` commands."""
from ..command_registry import Group, Verb, RID, QUERY, PAGE_HELP

GROUP = Group("knowledge", "Knowledge & Distribution", "The newsroom's shared knowledge.", ("Discover",), {"concepts": "Concepts that tag Stories and References."})

VERBS: tuple[Verb, ...] = (
    Verb("references:concept-search", "knowledge", "search", "Discover", "Find Concepts by a phrase.",
         f"Find Concepts matching the phrase. A Concept is a named topic, person or organisation that Stories and References are tagged with. {PAGE_HELP}",
         ('papyrus knowledge concepts search "city council"',), sub_noun="concepts", positionals=(QUERY,)),
    Verb("references:concept-get", "knowledge", "show", "Discover", "Read one Concept.",
         "Read a Concept by its id.", ("papyrus knowledge concepts show concept-42",), sub_noun="concepts", positionals=(RID,)),
)
