"""The refusals a Broadcaster raises, by name, so the site's broadcast function can report one and the remote side raise the same kind (``remote_broadcaster``)."""
from __future__ import annotations

from typing import Any, Mapping

from .records import RecordError

SUBMIT_REFUSED, HANDOFF_BLOCKED, RECORD = "submit_refused", "handoff_blocked", "record"


def error_code(error: Exception) -> str:
    from .attempts import HandoffBlocked
    from .caducus_x import SubmitRefused

    if isinstance(error, HandoffBlocked):
        return HANDOFF_BLOCKED
    return SUBMIT_REFUSED if isinstance(error, SubmitRefused) else RECORD


def refusal(answer: Mapping[str, Any]) -> Exception:
    message = str(answer.get("message") or "The site's broadcast function refused the request.")
    if answer.get("error") == SUBMIT_REFUSED:
        from .caducus_x import SubmitRefused

        return SubmitRefused(message)
    if answer.get("error") == HANDOFF_BLOCKED:   # the site refused before anything was handed to Caducus: a definite answer, not an unknown one
        from .attempts import HandoffBlocked

        return HandoffBlocked(message)
    return RecordError(message)
