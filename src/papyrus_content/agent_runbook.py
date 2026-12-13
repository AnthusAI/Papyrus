"""The runbook of one agent, and the inventory of all of them, generated (PPY-7b05f7, slice D3).

A runbook answers, for one agent on one site and in words and marks, what a person needs when something is wrong: what wakes it, how far it may go here and what that allows,
what it may write and must never do, how to pause it, how to undo what a run did, what Outcome unknown means for it and how to settle one, and who it asks. It is made from three
things and holds nothing else, so it cannot disagree with them:

* the agent's definition (``agent_definitions``: the registered copy on the site, or the core file),
* the site's agent policy (its rung, whether it is paused),
* the operation table (``images/operations.py``): the rung each operation needs and the commands that pause, undo and wake. A command in a runbook is the operation's own, read from the
  table, so a renamed command changes the runbook and nothing here types one.

``runbook`` is pure: it reads nothing and makes no call, so the newsroom's rung board, ``papyrus procedures runbook show`` and the MCP tool give the same answer. ``inventory`` is the page of every
definition, the same lines in the same order, kept in ``docs/automated-processes.md`` between two markers; a guard test fails when the page and the definitions differ.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from .agent_rungs import RUNGS

#: What each rung lets an agent do (architecture section 5.1), the same words the newsroom shows.
RUNG_MEANS = {
    "off": "It does not run: it is not woken.",
    "observe": "It reads and records what it would have done. It writes nothing else.",
    "propose": "It files suggestions beside records. It changes no content.",
    "draft": "It writes drafts and candidates that nobody outside the newsroom sees.",
    "prepare": "It takes work to the door and stops, then asks a person.",
    "publish_soft": "It goes through the door unless a person stops it in time, or publishes and then asks for a read.",
    "publish_auto": "It goes through the door and no request is raised. It appears in the digest.",
}
ALLOWED, ASKS, NOT_THERE, STOPPED = "✓ Does it", "? Asks a person", "✗ Not in the operation table", "– Nothing runs"
OUTCOME_WORDS = {"acted": "✓ Did it", "nothing": "– Nothing to do", "asked": "? Asked", "failed": "✗ Failed", "unknown": "! Outcome unknown"}


def _operation(name: str):
    from .images.operations import operation

    return operation(name)


def _command(name: str, **flags: str) -> str:
    """The operation's own command line with its flags, as the table has them: ``papyrus procedures pause --agent announce --reason TEXT``."""
    found = _operation(name)
    properties = found.input.get("properties", {})
    given = " ".join(f"--{_kebab(prop)} {flags.get(prop, _placeholder(prop))}" for prop in properties if prop in flags or prop in found.input.get("required", ()))
    return f"{found.command} {given}".strip()


def _kebab(name: str) -> str:
    return "".join(f"-{char.lower()}" if char.isupper() else char for char in name)


def _placeholder(prop: str) -> str:
    return {"reason": "TEXT", "run": "RUN_ID", "agent": "AGENT", "subject": "SUBJECT"}.get(prop, prop.upper())


def _wakes(wakes: Mapping[str, Any]) -> list[str]:
    from .agent_dispatchers import DISPATCHERS

    lines: list[str] = []
    for change in wakes.get("changes") or []:
        selector = ", ".join(f"{key} is {value}" for key, value in (change.get("filter") or {}).items())
        lines.append(f"The {change['kind']} record changes: {change['change'].replace('_', ' ')}" + (f" ({selector})" if selector else "") + ".")
    if wakes.get("schedule"):
        lines.append(f"On a timer: cron {wakes['schedule']['cron']} in {wakes['schedule']['timeZone']}.")
    if wakes.get("dispatcher"):
        lines.append(f"Started by {DISPATCHERS.get(wakes['dispatcher'], wakes['dispatcher'])}.")
    if wakes.get("monitor"):
        lines.append(f"A new item delivered by the router monitor {wakes['monitor']['id']}.")
    if wakes.get("stage"):
        stage = wakes["stage"]
        lines.append(f"A Story entering the stage {stage['on']}" + (f", which moves it on to {stage['next']}" if stage.get("next") else "") + ".")
    return lines


def _operations(definition: Mapping[str, Any], rung: str) -> tuple[list[str], list[str]]:
    """Each operation the agent uses, with whether this rung lets it do it. The second list is the ones it asks a person for."""
    lines, asks = [], []
    for name, needed in definition["operations"].items():
        found = _operation(name)
        said = found.summary if found else "no longer in the operation table"
        if found is None:
            mark = NOT_THERE
        elif RUNGS.index(rung) >= RUNGS.index(needed):
            mark = ALLOWED
        else:
            mark = f"{ASKS} (needs {needed})"
            asks.append(name)
        lines.append(f"{mark}: {name}. {said}")
    return lines, asks


def _policy_entry(policy: Mapping[str, Any], responsibility: str) -> dict[str, Any]:
    entry = (policy.get("agents") or {}).get(responsibility) or {}
    site = policy.get("site") or {}
    paused = site.get("paused") or entry.get("paused")
    why = f"the site is paused: {site.get('pausedReason')}" if site.get("paused") else (f"it is paused: {entry.get('pausedReason')}" if entry.get("paused") else None)
    return {"rung": entry.get("rung") or "off", "overrides": len(entry.get("overrides") or []), "inNamedPolicy": responsibility in (policy.get("agents") or {}),
            "paused": bool(paused), "pausedWhy": why}


def runbook(definition: Mapping[str, Any], policy: Mapping[str, Any]) -> dict[str, Any]:
    """The runbook of the agent ``definition`` describes, on a site whose agent policy document is ``policy``. ``sections`` is the whole of it, in words and marks;
    ``text`` is the same, as plain lines to print."""
    agent, responsibility, template = definition["id"], definition["responsibility"], definition["template"]
    state = _policy_entry(policy, responsibility)
    rung = state["rung"]
    operations, asks = _operations(definition, rung)
    if state["paused"]:
        status = f"{STOPPED}: {state['pausedWhy']}. Its wakes arrive and each run record says it did nothing because it is paused."
    elif rung == "off":
        status = f"{STOPPED}: it is off on this site" + ("" if state["inNamedPolicy"] else " because the site's policy does not name it") + "."
    else:
        status = f"✓ It runs, at {rung}."
    rung_lines = [status, f"Its rung on this site is {rung}. {RUNG_MEANS[rung]}", *(["It is narrower or wider for some scopes: " f"{state['overrides']} scoped override(s) set their own rung."] if state["overrides"] else []),
                  "What it uses, and whether this rung lets it:", *operations]
    paid = "It calls a paid model (tier " + definition["tier"] + "), so it waits for a quiet moment and counts against the budget." if definition["paid"] else "It makes no paid model call."
    unknown = (["It is safe to repeat: every write it makes is keyed. If its first attempt dies, the queue's second delivery runs it once more under the same key, and a second attempt that also dies is Failed, not guessed.",
                "So Outcome unknown is rare for it. If you see one, look at what the run wrote first (" + _command("agents_run_writes") + "), then mark it settled on Today (Settle), "
                "or on the command line with papyrus procedures acknowledge-run --run RUN_ID."]
               if definition["safeToRepeat"] else
               ["It is not safe to repeat. If its first attempt dies, nothing runs again: the run is recorded as ! Outcome unknown and one flag is raised for a person.",
                "To settle one: look at what the run wrote (" + _command("agents_run_writes") + "), undo it if it half-did the work (" + _command("agents_undo") + "), then wake the agent again for the same subject ("
                + _command("agents_wake") + ") and mark the old run settled (papyrus procedures acknowledge-run --run RUN_ID)."])
    asked = ([f"It asks a person before it does: {', '.join(asks)}. At this rung the one gate answers a person is needed, one review request is filed and the run ends {OUTCOME_WORDS['asked']}.",
              "The question appears on Today under Waiting for you, and in the review requests list. Answering it wakes the agent again."]
             if asks else ["At this rung nothing it uses needs a person's leave, so it asks nothing here. A person lowering its rung (papyrus procedures set-rung) makes it ask for more of what it does."])
    sections = [
        {"key": "wakes", "title": "What wakes it", "lines": [*_wakes(definition["wakes"]), f"In words: {template['trigger']}"]},
        {"key": "rung", "title": "Its rung on this site, and what that allows", "lines": rung_lines},
        {"key": "writes", "title": "What it may write, and what it must never do",
         "lines": ["It may write:", *(f"- {item}" for item in template["mayWrite"]), "It must never:", *(f"- {item}" for item in template["mustNever"]),
                   *(["Its standing instructions:", *(f"- {item}" for item in definition["instructions"])] if definition.get("instructions") else []),
                   "At the start of every run it is given the standard context: the publication's guidelines and the section's recent record, then these rules, then the site's own added instructions."]},
        {"key": "pause", "title": "How to pause it",
         "lines": [f"Pause this agent only: {_command('agents_pause', agent=responsibility)}.", f"Pause every agent on the site: {_command('agents_pause')} with no agent.",
                   f"Resume it: {_command('agents_resume', agent=responsibility)}. A change wake the pause stopped is sent once more for each subject; a timer's skipped ticks are not.",
                   "In the newsroom, an admin does the same from the Automation page. Pausing is for a person; an agent cannot pause itself or another agent."]},
        {"key": "undo", "title": "How to undo what a run did",
         "lines": [f"Where it is seen and reversed: {template['seenAndReversed']}",
                   f"See what one run wrote: {_command('agents_run_writes')}.", f"Undo it: {_command('agents_undo')}. Add --dry-run to list the writes without changing anything.",
                   "Undo restores a record that still stands as the run left it, leaves alone what somebody changed since, and lists what cannot be taken back (a sent email, a post) without touching it. "
                   "A run that did not complete, or one that did not list its writes, is refused."]},
        {"key": "unknown", "title": "What Outcome unknown means for it, and how to settle one", "lines": unknown},
        {"key": "asks", "title": "Who it asks", "lines": asked},
        {"key": "records", "title": "What it leaves behind, what it costs and how it fails",
         "lines": [f"Records: {template['records']}", f"If it fails: {template['fails']}", paid, f"Cost and bound: {template['costAndBound']}"]},
    ]
    return {"agent": agent, "responsibility": responsibility, "rung": rung, "paused": state["paused"], "running": not state["paused"] and rung != "off", "sections": sections,
            "text": _text(agent, responsibility, sections)}


def _text(agent: str, responsibility: str, sections: list[dict[str, Any]]) -> str:
    lines = [f"Runbook: {agent} ({responsibility})", ""]
    for section in sections:
        lines += [section["title"], *(f"  {line}" for line in section["lines"]), ""]
    return "\n".join(lines).rstrip() + "\n"


# --- the inventory -----------------------------------------------------------------------------------------------------------------------------------

START = "<!-- generated:agent-inventory -->"
END = "<!-- /generated:agent-inventory -->"
TEMPLATE_ORDER = (("trigger", "Trigger"), ("inputs", "Inputs"), ("decision", "The decision"), ("mayWrite", "May write"), ("mustNever", "Must never"),
                  ("seenAndReversed", "Seen and reversed"), ("records", "Records"), ("fails", "Fails"), ("costAndBound", "Cost and bound"), ("measured", "Measured"), ("gherkin", "Gherkin"))


def _wake_words(definition: Mapping[str, Any]) -> str:
    """The wakes in a table cell: each change as ``Kind change``, a timer as its cron, a dispatcher, monitor or stage by name."""
    wakes = definition["wakes"]
    found = [f"{change['kind']} {change['change'].replace('_', ' ')}" for change in wakes.get("changes") or []]
    found += [f"timer {wakes['schedule']['cron']} {wakes['schedule']['timeZone']}"] if wakes.get("schedule") else []
    found += [f"dispatcher {wakes['dispatcher']}"] if wakes.get("dispatcher") else []
    found += [f"monitor {wakes['monitor']['id']}"] if wakes.get("monitor") else []
    found += [f"stage {wakes['stage']['on']}"] if wakes.get("stage") else []
    return "; ".join(found)


def inventory(definitions: Iterable[Mapping[str, Any]]) -> str:
    """The inventory of every agent definition, the 11 lines each, as Markdown. The same definitions give the same page."""
    ordered = sorted(definitions, key=lambda item: item["id"])
    parts = [f"{len(ordered)} agent definitions, from `src/papyrus_content/agent_definitions/core/`. Each states the 11 lines of the template. Do not edit this block by hand: "
             "`python3 scripts/generate_agent_inventory.py` rewrites it, and a test fails when it differs from the definitions."]
    parts.append("| Agent | Responsibility | Procedure | Wakes | Paid | Safe to repeat | Highest rung it uses |\n| --- | --- | --- | --- | --- | --- | --- |\n" + "\n".join(
        f"| {item['id']} | {item['responsibility']} | {item['procedure']} | {_wake_words(item)} | {'yes' if item['paid'] else 'no'} | {'yes' if item['safeToRepeat'] else 'no'} | "
        f"{max(item['operations'].values(), key=RUNGS.index)} |" for item in ordered))
    for item in ordered:
        template = item["template"]
        block = [f"#### {item['id']}", ""]
        for key, label in TEMPLATE_ORDER:
            value = template[key]
            if isinstance(value, list):
                block.append(f"- **{label}.** {'; '.join(value)}" if key == "gherkin" else f"- **{label}.**")
                if key != "gherkin":
                    block += [f"  - {line}" for line in value]
            else:
                block.append(f"- **{label}.** {value}")
        parts.append("\n".join(block))
    return "\n\n".join(parts)


def replace_block(page: str, body: str) -> str:
    """The page with the text between the two markers replaced by ``body``. The markers must be there once, in order."""
    start, end = page.find(START), page.find(END)
    if start < 0 or end < start or page.count(START) != 1 or page.count(END) != 1:
        raise ValueError(f"The page must hold {START} and {END} once each, in that order.")
    return page[: start + len(START)] + "\n\n" + body + "\n\n" + page[end:]


def block_of(page: str) -> str:
    start, end = page.find(START), page.find(END)
    if start < 0 or end < start:
        raise ValueError(f"The page must hold {START} and {END}, in that order.")
    return page[start + len(START): end].strip("\n")


def stale_in(page: str, definitions: Iterable[Mapping[str, Any]]) -> str | None:
    """None when the page's block is the inventory of ``definitions``; otherwise a sentence that says the page is stale and how to rewrite it."""
    try:
        held = block_of(page)
    except ValueError as error:
        return str(error)
    if held != inventory(definitions):
        return "The agent inventory in the page differs from the agent definitions. Rewrite it with: python3 scripts/generate_agent_inventory.py"
    return None
