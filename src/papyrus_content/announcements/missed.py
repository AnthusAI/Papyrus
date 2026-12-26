"""Stories that meet an announcement rule, were published after it took effect, and still have no Delivery after a day (``papyrus announcements missed list``).

A Story the announce agent should have announced and did not is found here whatever the cause: a failed run, a wake that never arrived, or a run that ended with nothing to do.
It only lists. It never wakes the agent and never posts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping

from .eligibility import StoryFacts, trigger_moment
from .explain import WOULD_ANNOUNCE

DEFAULT_WINDOW = timedelta(days=14)
DEFAULT_QUIET_PERIOD = timedelta(hours=24)


def missed_announcements(rows: Iterable[Mapping[str, Any]], *, read_answer: Callable[[str], tuple[StoryFacts, Mapping[str, Any]]], now: datetime,
                         quiet_period: timedelta = DEFAULT_QUIET_PERIOD) -> list[dict[str, Any]]:
    """One line for each Story and channel whose answer is still ``would_announce`` a quiet period after the Story became announceable. ``rows`` are the published head rows;
    ``read_answer`` gives a Story's facts and its answer for each channel (``explain``). A Story whose time is not on record is listed with no time, because nothing shows it is too new."""
    found: list[dict[str, Any]] = []
    for row in rows:
        lineage = str(row.get("lineageId") or row["id"])
        story, answer = read_answer(lineage)
        became = trigger_moment(story)
        if became is not None and now - became < quiet_period:
            continue
        for channel in answer["channels"]:
            if channel.get("rule") != WOULD_ANNOUNCE:
                continue
            found.append({"story": story.lineage_id, "title": story.title, "stars": story.stars, "channel": channel["channel"], "words": channel["words"],
                          "becameAnnounceableAt": became.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if became else None,
                          "command": f"papyrus announcements explain --story {story.lineage_id}"})
    return sorted(found, key=lambda line: str(line["becameAnnounceableAt"] or ""))
