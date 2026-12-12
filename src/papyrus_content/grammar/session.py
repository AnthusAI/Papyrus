"""The session commands (PPY-6326a5): ``login``, ``logout``, ``whoami``, ``doctor`` and ``links``.

They stay top-level words, as ``today`` does: ``papyrus login`` is the usual command-line word for signing in, and the site, the released CLIs and every document print it.
Each runs ahead of the checkout root guard and of any ``--site`` check, as these commands always did, and passes the words after it unchanged to the function it always ran.
"""
from ._flag_types import SWITCH, TEXT
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, Group, Positional, Verb

_STAGE = ("Session",)
GROUPS: tuple[Group, ...] = (
    Group("login", "System & Navigation", "Sign in to a site with Google newsroom sign-in, in a browser.", _STAGE, cli_migrated=True),
    Group("logout", "System & Navigation", "Sign out of a site and remove its local session.", _STAGE, cli_migrated=True),
    Group("whoami", "System & Navigation", "Show who you are signed in as on each site.", _STAGE, cli_migrated=True),
    Group("doctor", "System & Navigation", "Check the install, the sign-in and the site connection.", _STAGE, cli_migrated=True),
    Group("links", "System & Navigation", "Console addresses of a Story, Reference, Concept, Assignment or review.", _STAGE, cli_migrated=True),
)


SITES = Positional("sites", "site-host", variadic=True)
SITE_SELECTION_OPTIONS = {"sites": TEXT, "all": SWITCH, "config": TEXT, "publication": TEXT}


def _session(name: str, summary: str, help_text: str, function: str, examples: tuple[str, ...], *, writes: bool, options: dict, positionals: tuple[Positional, ...] = ()) -> Verb:
    return wrapped(name, "", function, "Session", summary, help_text, examples=examples, lane=CLI_ANY, writes=writes, note="", before_site_checks=True, options=options, positionals=positionals)


VERBS: tuple[Verb, ...] = (
    _session("login", "Sign in to a site with Google newsroom sign-in, in a browser.",
             "Sign in to a site with Google newsroom sign-in in a browser, and keep the session on this machine. Pass the site's host, such as newsroom.shipped.anth.us (a site publishes its CLI sign-in on its newsroom host, not its public one). Prints nothing secret. "
             "On a machine with no browser (a headless or agent session) use --remote: it prints an approval address and a short code and waits up to 10 minutes while a person opens the address "
             "on another device, signs in with Google and approves; --expect-email EMAIL refuses, and stores nothing, unless that person approved; the site must publish a remote sign-in broker. "
             "--print-client only prints which sign-in client the site names (the last four characters of its id), its callback and whether remote login is offered, and signs in to nothing.",
             "cli_user_auth:login_command", ("papyrus login newsroom.shipped.anth.us",), writes=True,
             options={**SITE_SELECTION_OPTIONS, "remote": SWITCH, "expect-email": TEXT, "print-client": SWITCH}, positionals=(SITES,)),
    _session("logout", "Sign out of a site and remove its local session.",
             "Remove the local session of a site, or of every site with --all, and ask the sign-in provider to revoke it.",
             "cli_user_auth:logout_command", ("papyrus logout newsroom.shipped.anth.us",), writes=True, options=SITE_SELECTION_OPTIONS, positionals=(SITES,)),
    _session("whoami", "Show who you are signed in as on each site.",
             "Renew the session of each signed-in site and print who you are on it, as JSON. --no-renew prints what is stored locally without renewing or calling the site.",
             "cli_user_auth:whoami_command", ("papyrus whoami", "papyrus whoami --no-renew"), writes=False,
             options={**SITE_SELECTION_OPTIONS, "no-renew": SWITCH}, positionals=(SITES,)),
    _session("doctor", "Check the install, the sign-in and the site connection.",
             "Check this install, the sign-in of the selected site and the connection to it, and say what to fix. --offline skips the check for a newer release.",
             "cli_doctor:run", ("papyrus doctor", "papyrus doctor --offline"), writes=False, options={"offline": SWITCH}),
    _session("links", "Console addresses of a Story, Reference, Concept, Assignment or review.",
             "Print the console address of a Story (one version, or the drawer), Reference, Concept, Assignment or review item, to hand to a person.",
             "console_links:links_command", ("papyrus links --story story-1",), writes=False,
             options={"story": TEXT, "version": TEXT, "reference": TEXT, "concept": TEXT, "assignment": TEXT, "review": TEXT, "console-url": TEXT, "json": SWITCH}),
)

