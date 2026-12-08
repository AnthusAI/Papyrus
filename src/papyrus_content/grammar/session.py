"""The session commands (PPY-6326a5): ``login``, ``logout``, ``whoami``, ``doctor`` and ``links``.

They stay top-level words, as ``today`` does: ``papyrus login`` is the usual command-line word for signing in, and the site, the released CLIs and every document print it.
Each runs ahead of the checkout root guard and of any ``--site`` check, as these commands always did, and passes the words after it unchanged to the function it always ran.
"""
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, Former, Group, Verb

_STAGE = ("Session",)
GROUPS: tuple[Group, ...] = (
    Group("login", "System & Navigation", "Sign in to a site with Google newsroom sign-in, in a browser.", _STAGE, cli_migrated=True),
    Group("logout", "System & Navigation", "Sign out of a site and remove its local session.", _STAGE, cli_migrated=True),
    Group("whoami", "System & Navigation", "Show who you are signed in as on each site.", _STAGE, cli_migrated=True),
    Group("doctor", "System & Navigation", "Check the install, the sign-in and the site connection.", _STAGE, cli_migrated=True),
    Group("links", "System & Navigation", "Console addresses of a Story, Reference, Concept, Assignment or review.", _STAGE, cli_migrated=True),
)


def _session(name: str, summary: str, help_text: str, function: str, examples: tuple[str, ...], *, writes: bool) -> Verb:
    return wrapped(name, "", function, "Session", summary, help_text, examples=examples, lane=CLI_ANY, writes=writes, note="", before_site_checks=True)


VERBS: tuple[Verb, ...] = (
    _session("login", "Sign in to a site with Google newsroom sign-in, in a browser.",
             "Sign in to a site with Google newsroom sign-in in a browser, and keep the session on this machine. Pass the site's host, such as shipped.anth.us. "
             "--remote approves the sign-in in a browser on another device. Prints nothing secret.",
             "cli_user_auth:login_command", ("papyrus login shipped.anth.us",), writes=True),
    _session("logout", "Sign out of a site and remove its local session.",
             "Remove the local session of a site, or of every site with --all, and ask the sign-in provider to revoke it.",
             "cli_user_auth:logout_command", ("papyrus logout shipped.anth.us",), writes=True),
    _session("whoami", "Show who you are signed in as on each site.",
             "Renew the session of each signed-in site and print who you are on it, as JSON. --no-renew prints what is stored locally without renewing or calling the site.",
             "cli_user_auth:whoami_command", ("papyrus whoami", "papyrus whoami --no-renew"), writes=False),
    _session("doctor", "Check the install, the sign-in and the site connection.",
             "Check this install, the sign-in of the selected site and the connection to it, and say what to fix. --offline skips the check for a newer release.",
             "cli_doctor:run", ("papyrus doctor", "papyrus doctor --offline"), writes=False),
    _session("links", "Console addresses of a Story, Reference, Concept, Assignment or review.",
             "Print the console address of a Story (one version, or the drawer), Reference, Concept, Assignment or review item, to hand to a person.",
             "console_links:links_command", ("papyrus links --story story-1",), writes=False),
)

FORMER: tuple[Former, ...] = (
    Former("auth", (), "is gone: papyrus whoami --no-renew shows each signed-in session without renewing it."),
)
