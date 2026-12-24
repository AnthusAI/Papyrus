"""How old a post may be and still go out without a person asking for it (PPY-26fe9d).

A Story's announcement is news for two days. A machine that looks at an older post again, because a check was fixed or a run failed, leaves it alone and says why; only a
person's own act (``papyrus announcements resume``, release or retry) sends a post that old.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

RECOVERY_WINDOW = timedelta(hours=48)


def _moment(value: Any) -> datetime:
    text = str(value).strip()
    parsed = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def within_recovery_window(started_at: Any, now: datetime | str | None = None) -> bool:
    """Whether something that began at ``started_at`` (a Story's wake, a Delivery's first draft) is still inside the window. A time that is not known is outside it."""
    if not started_at:
        return False
    current = _moment(now) if isinstance(now, str) else (now or datetime.now(timezone.utc))
    return current - _moment(started_at) <= RECOVERY_WINDOW


LEFT_ALONE_WORDS = "left alone: older than 48 hours; a person resumes it"
