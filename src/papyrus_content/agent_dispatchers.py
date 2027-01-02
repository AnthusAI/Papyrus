"""The engine's dispatchers, read by the definition check and by the runbook (which the agent-policy function builds, so this module imports nothing)."""

#: The engine's dispatchers that start an agent's runs themselves, with the run's input, instead of a change feed's wake or a schedule (``wakes.dispatcher``).
#: The listener index and the schedules ignore them, so a dispatched agent is never also woken by a feed.
DISPATCHERS = {"localization": "the translation dispatcher (localize/dispatch.py): one run for each LocalizationRequest that becomes wanted, through the automation it names"}
