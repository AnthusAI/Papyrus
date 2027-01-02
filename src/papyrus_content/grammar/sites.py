"""The ``papyrus sites`` commands: the sites you can work on."""
from ..command_registry import Group, Verb

GROUP = Group("sites", "System & Navigation", "The sites you can work on and your role on each.", ("Discover",), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("sites:list", "sites", "list", "Discover", "List the sites you can work on, with your role on each.",
         "List the sites you can work on, each with its id, name, domain and your role. With one site, every command uses it and --site is optional. "
         "With more than one, name the site on every command with --site <id or domain> (or PAPYRUS_SITE on the command line); a command that names none "
         "is refused with this list. Nothing on the server remembers a current site.",
         ("papyrus sites list",)),
)


def _line(site: dict, arguments: dict) -> str:
    return f"{'*' if site['default'] else ' '} {site['id']}  {site['name']}  {site['domain']}  {site['role'] or 'signed out'}"


TEXT_RENDERERS = {"sites list": lambda result, arguments: [_line(site, arguments) for site in result["sites"]]}
