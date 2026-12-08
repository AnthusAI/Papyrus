"""The one way a grammar module declares a command-line command that wraps an existing function (PPY-e509d3).

The words after the command are handed, unparsed, to the function the old command always ran; ``--help`` prints the usage entry of ``papyrus.operator.command_usage``
and never runs the function. The lane is always stated by the caller: ``CLI_ANY`` for a command that wrote on either lane before (signed in with ``papyrus login``, or
AWS credentials with ``papyrus --auth iam``), ``OPERATOR_WRITE`` for one that needs AWS credentials.
"""
from ..command_registry import Verb

TAKES_ITS_FLAGS = "Takes the flags it always took; add --help for them."


def wrapped(noun: str, verb: str, function: str, stage: str, summary: str, help_text: str, example: str = "", *, sub_noun: str = "", lane: str) -> Verb:
    words = " ".join(word for word in (noun, sub_noun, verb) if word)
    return Verb("", noun, verb, stage, summary, f"{help_text} The words after the command are passed through unchanged.", (f"papyrus {words} {example}".strip(),),
                sub_noun=sub_noun, lane=lane, cli_function=function)
