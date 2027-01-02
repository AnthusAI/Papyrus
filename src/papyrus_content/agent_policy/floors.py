"""The hard floors that bear on how high a rung may be set (architecture section 5.5; the gate that enforces them is ``agent_gate/floors.py``, slice E4, PPY-36e7c9).

A floor holds at every rung, in the gate: a five-star rating is a person's, and a call that publishes is a hard gate when it carries doubt. The gate honours every kind of doubt
it is given. Two kinds have no recorded source on a Story yet, so nothing can give them to it today:

* **a contradicted claim**, which no Story-level record holds (the fact-check packet's ``contradicted`` count lives on an Assignment's research, not on the Story that was written from it);
* **a legal-screen hit**, because no legal screen exists.

Until a source for each is built, no responsibility is set to ``publish_auto``: a fully automatic site would publish past a doubt nothing reports. The loop limit and an
error-level finding are already enforced (``wake_gate.py``, the stored editorial check read into ``StoryFacts.doubts``). Setting the rung is refused here, in
``set_rung``, ``remote`` (the newsroom's rung board) and ``announcements/review_policy.set_review``; the console offers no ``publish_auto`` choice.
"""
from __future__ import annotations

PUBLISH_AUTO = "publish_auto"


def publish_auto_refusal(responsibility: str) -> str:
    """Why ``responsibility`` may not be set to ``publish_auto`` now."""
    return (f"{responsibility} cannot be set to {PUBLISH_AUTO}: the hard floor says doubt stops automatic publishing at every rung, and a contradicted claim and a legal-screen hit "
            "have no recorded source the gate can read yet, so a fully automatic site would publish past them (PPY-36e7c9 enforces the floor in the gate; its follow-up builds those two sources). "
            "Use publish_soft or lower.")
