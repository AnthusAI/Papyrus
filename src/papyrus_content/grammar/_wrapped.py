"""The one way a grammar module declares a command-line command that wraps an existing function (PPY-e509d3, PPY-6326a5).

The words after the command are handed, unparsed, to the function the old command always ran; ``--help`` prints the usage entry of ``papyrus.operator.command_usage``
and never runs the function. Every wrapped verb states two things, with no default, so a new one cannot be added without deciding them:

* ``lane``: ``CLI_ANY`` for a command that wrote on either lane before (signed in with ``papyrus login``, or AWS credentials with ``papyrus --auth iam``),
  ``OPERATOR_WRITE`` for one that needs AWS credentials.
* ``writes``: whether the command can change the site. It is what ``[read]`` and ``[write]`` in the help say, and it follows the ``Writes`` line of the command's entry
  in ``command_usage.py`` (``reads`` and ``local`` are False; a command that writes, even only without ``--dry-run``, is True).

No other module builds a ``Verb`` with ``cli_function``; a local helper that fills in a noun, a stage or a help prefix calls ``wrapped``.
"""
from ..command_registry import Verb

TAKES_ITS_FLAGS = "Takes the flags it always took; add --help for them."
PASSED_THROUGH = " The words after the command are passed through unchanged."


def wrapped(noun: str, verb: str, function: str, stage: str, summary: str, help_text: str, example: str = "", *, sub_noun: str = "", lane: str, writes: bool,
            examples: tuple[str, ...] = (), note: str = PASSED_THROUGH, before_site_checks: bool = False, local_with: str = "",
            cloud_with: tuple[str, ...] = (), options: dict | None = None, positionals: tuple = (), required: tuple[str, ...] = ()) -> Verb:
    """A verb whose words after it go to ``function`` unchanged. ``examples`` replaces the one example built from ``example``; ``note`` ends the help text (pass "" to leave it out)."""
    words = " ".join(word for word in (noun, sub_noun, verb) if word)
    return Verb("", noun, verb, stage, summary, f"{help_text}{note}", examples or (f"papyrus {words} {example}".strip(),),
                sub_noun=sub_noun, lane=lane, cli_function=function, writes=writes, before_site_checks=before_site_checks,
                local_with=local_with, cloud_with=cloud_with, options=options, positionals=positionals, required=required)
