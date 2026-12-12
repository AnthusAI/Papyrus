"""The one way a grammar module declares a command-line command that wraps an existing function (PPY-e509d3, PPY-6326a5).

The words after the command are checked against the flags the verb declares (``options``, ``positionals`` and ``required``: an unknown flag, a missing required one or a bad value
answers with the usage line and runs nothing) and then handed, unchanged, to the function the old command always ran; ``--help`` prints the typed help and never runs the
function. Every wrapped verb states three things, with no default, so a new one cannot be added without deciding them:

* ``lane``: ``CLI_ANY`` for a command that wrote on either lane before (signed in with ``papyrus login``, or AWS credentials with ``papyrus --auth iam``),
  ``OPERATOR_WRITE`` for one that needs AWS credentials.
* ``writes``: whether the command can change the site. It is what ``[read]`` and ``[write]`` in the help say (a command that reads or only writes a local file is False; a command
  that writes, even only without ``--dry-run``, is True).
* ``options``: the flags the function takes, each with a JSON-schema rule (``{}`` for a command that takes none).

No other module builds a ``Verb`` with ``cli_function``; a local helper that fills in a noun, a stage or a help prefix calls ``wrapped``.
"""
from ..command_registry import Verb

PASSED_THROUGH = " The words after the command are passed through unchanged."


def wrapped(noun: str, verb: str, function: str, stage: str, summary: str, help_text: str, example: str = "", *, sub_noun: str = "", lane: str, writes: bool, options: dict,
            examples: tuple[str, ...] = (), note: str = PASSED_THROUGH, before_site_checks: bool = False, local_with: str = "",
            cloud_with: tuple[str, ...] = (), positionals: tuple = (), required: tuple[str, ...] = ()) -> Verb:
    """A verb whose words after it go to ``function`` unchanged. ``examples`` replaces the one example built from ``example``; ``note`` ends the help text (pass "" to leave it out)."""
    words = " ".join(word for word in (noun, sub_noun, verb) if word)
    return Verb("", noun, verb, stage, summary, f"{help_text}{note}", examples or (f"papyrus {words} {example}".strip(),),
                sub_noun=sub_noun, lane=lane, cli_function=function, writes=writes, before_site_checks=before_site_checks,
                local_with=local_with, cloud_with=cloud_with, options=options, positionals=positionals, required=required)
