"""The ``papyrus skills`` commands: the skills packaged with Papyrus, read from the one copy (PPY-41bb26)."""
from ..command_registry import Group, Positional, Verb
from ..figures.design_system_bundle import HELP as WITH_DESIGN_SYSTEM

GROUP = Group("skills", "System & Navigation", "The skills your agent can load.", ("Discover",), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("skills:list", "skills", "list", "Discover", "List the skills an agent can load, with what each is for.",
         "List the skills packaged with Papyrus: each one's name, what it is for and its audience. On the papyrus tool this lists the skills for editors; on the command line it lists "
         "the skills for editors and for procedure agents. Read one with skills show NAME.",
         ("papyrus skills list",), local=True),
    Verb("skills:show", "skills", "show", "Discover", "Print a skill's instructions, or one of its supporting files.",
         "Print a skill's SKILL.md, the instructions to follow. --file PATH prints one supporting file instead, by its path inside the skill's folder (for example references/checklist.md); "
         "a path outside the folder is refused. A skill that is not offered here is answered as not found: skills list names the ones that are. "
         f"{WITH_DESIGN_SYSTEM} Use it with the figures skill.",
         ("papyrus skills show citation-check", "papyrus skills show editorial-copyedit-cycle --file scripts/connect.sh", "papyrus skills show figures --with-design-system"),
         positionals=(Positional("name", "name"),), local=True),
)


def _list(result: dict, arguments: dict) -> list[str]:
    width = max((len(item["name"]) for item in result["skills"]), default=0)
    return [f"{item['name'].ljust(width)}  {item['audience'].ljust(6)}  {item['description']}" for item in result["skills"]]


def _show(result: dict, arguments: dict) -> list[str]:
    from ..figures.design_system_bundle import bundle_lines, KEY

    return result["text"].splitlines() + bundle_lines(result.get(KEY))


TEXT_RENDERERS = {"skills list": _list, "skills show": _show}
