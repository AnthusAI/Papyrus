"""The Announcements list, the Story drawer's lines and the "why not announced" question, on the signed-in lane (PPY-e4ae3a).

These are reads of the Announcement and Delivery records (``lines.py``) and of the rules that decide an Announcement (``explain.py``). They write nothing. Like the review
handlers they need neither the site's origin nor the X settings' secrets, and the records read the relation types (yaml) the image service function does not carry, so the
image operation table imports this module by the call (``images/handlers.py``) and the monitoring router's zip leaves it out.
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any, Callable

from papyrus_content.editorial_context import hosted_publication
from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome

from .records import now_iso
from papyrus_content import story_address

if TYPE_CHECKING:
    from papyrus_content.agent_policy import AgentPolicyStore

DEFAULT_PAGE = 25


def _publication(client: Any) -> str:
    try:
        return hosted_publication(client)["key"]
    except ValueError as error:
        raise ImageOperationError("service_unavailable", str(error)) from error


def where(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None, clock: Callable[[], str], functions: Any) -> Outcome:
    """Where a Story was announced: one line for each live Delivery under the Announcement that decided it."""
    from .lines import story_entries

    return Outcome({"story": arguments["story"], "announcements": story_entries(client, arguments["story"], clock())}, _publication(client))


def recent(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None, clock: Callable[[], str], functions: Any) -> Outcome:
    """The Announcements list, a page at a time, with what is overdue."""
    from .lines import recent as read_recent

    limit = int(arguments.get("limit") or DEFAULT_PAGE)
    return Outcome(read_recent(client, clock(), limit=limit, before=arguments.get("before") or None, with_text=bool(arguments.get("text"))), _publication(client))


def scheduled(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None, clock: Callable[[], str], functions: Any) -> Outcome:
    """The Deliveries waiting for a time, soonest first, a page at a time."""
    from .lines import scheduled as read_scheduled

    limit = int(arguments.get("limit") or DEFAULT_PAGE)
    return Outcome(read_scheduled(client, clock(), limit=limit, before=arguments.get("before") or None, after=arguments.get("after") or None), _publication(client))


def runs_that_need_a_person_for(client: Any, lineage_id: str) -> list[dict[str, Any]]:
    """The announce or newsletter runs for this Story that failed and still need a person, newest first, read from the attention index. An agent whose run failed has announced nothing:
    without these the answer for a qualifying Story would read as if the agent had simply not run yet."""
    from papyrus_content import run_attention

    found = [run for run in run_attention.list_attention(client)
             if run_attention.needs_attention(run) and run.get("subjectId") == lineage_id and run.get("responsibility") in ("announce", "newsletter")]
    found.sort(key=lambda run: str(run.get("dueAt") or ""), reverse=True)
    return [{"runId": run["id"], "responsibility": run.get("responsibility"), "outcome": run.get("outcome"), "reason": run.get("outcomeReason"),
             "at": run.get("finishedAt") or run.get("dueAt"), "error": str(run.get("errorSummary") or "")[:300] or None,
             "command": f"papyrus procedures runs show {run['id']}"} for run in found]


def explain(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None, clock: Callable[[], str], functions: Any) -> Outcome:
    """Why a Story was or was not announced, for each channel. Reads the rules and writes nothing."""
    from . import rules
    from .eligibility import load_story
    from .explain import explain as explain_story, explain_delivery
    from .handlers import Functions
    from .lines import story_entries

    if bool(arguments.get("story")) == bool(arguments.get("delivery")):
        raise ImageOperationError("invalid_input", "Ask about one thing: a Story (why it was or was not announced) or a Delivery (what its draft read).")
    if arguments.get("delivery"):
        from .deliveries import Deliveries

        deliveries = Deliveries(client)
        row = deliveries.get(arguments["delivery"])
        if row is None:
            raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
        from .x_announce import recorded_inputs

        named = (recorded_inputs(row) or {}).get("examples") or []
        return Outcome(explain_delivery(row, [found for found in (deliveries.get(example) for example in named) if found]), _publication(client))
    tenant = getattr(client, "tenant_id", None)
    if not tenant or policy is None:
        raise ImageOperationError("service_unavailable", "The site's tenant is not known: sign in to the site so the policy of one site is read.")
    try:
        story = load_story(client, arguments["story"], addresses=story_address.from_environment(os.environ))
    except (ValueError, KeyError, IndexError) as error:
        raise ImageOperationError("not_found", f"No Story {arguments['story']!r} on this site.") from error
    functions = functions or Functions(client)
    settings = rules.view(functions.read(), functions.status())
    answer = explain_story(story, settings, policy.read(str(tenant)), story_entries(client, story.lineage_id, clock()))
    answer["runsThatNeedAPerson"] = runs_that_need_a_person_for(client, story.lineage_id)
    return Outcome(answer, _publication(client))


def missed(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None, clock: Callable[[], str], functions: Any) -> Outcome:
    """The Stories that meet an announcement rule and have no Delivery a day after they could be announced. Reads the published head rows newest first, down to the window, and the rules; writes nothing."""
    from datetime import datetime, timedelta, timezone

    from . import rules
    from .eligibility import load_story
    from .explain import explain as explain_story
    from .handlers import Functions
    from .lines import story_entries
    from .missed import DEFAULT_QUIET_PERIOD, DEFAULT_WINDOW, missed_announcements
    from papyrus_content.list_cadence.assembler import INDEX, PUBLISHED, ROW_PAGE, worth_reading
    from papyrus_content.list_cadence.read_ahead import ReadAhead

    tenant = getattr(client, "tenant_id", None)
    if not tenant or policy is None:
        raise ImageOperationError("service_unavailable", "The site's tenant is not known: sign in to the site so the policy of one site is read.")
    now = datetime.fromisoformat(clock().replace("Z", "+00:00"))
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    window = timedelta(days=int(arguments["days"])) if arguments.get("days") else DEFAULT_WINDOW
    quiet = timedelta(hours=int(arguments["quietHours"])) if arguments.get("quietHours") is not None else DEFAULT_QUIET_PERIOD
    since = (now - window).strftime("%Y-%m-%dT%H:%M:%SZ")
    functions = functions or Functions(client)
    settings, state = rules.view(functions.read(), functions.status()), policy.read(str(tenant))
    addresses = story_address.from_environment(os.environ)

    rows = list(worth_reading(client.iterate_newest_first(INDEX, PUBLISHED, page_size=ROW_PAGE), since, str(tenant)))
    reads_ahead = ReadAhead(client)
    reads_ahead.warm(str(row.get("lineageId") or row["id"]) for row in rows)

    def read_answer(lineage: str):
        story = load_story(reads_ahead, lineage, addresses=addresses)
        return story, explain_story(story, settings, state, story_entries(client, lineage, clock()))

    return Outcome({"since": since, "missed": missed_announcements(rows, read_answer=read_answer, now=now, quiet_period=quiet)}, _publication(client))


READS_THE_SITES_POLICY = ("announcements_explain", "announcements_missed")

LIST_HANDLERS: dict[str, Callable[..., Outcome]] = {"announcements_where": where, "announcements_recent": recent, "announcements_scheduled": scheduled, "announcements_explain": explain,
                                                    "announcements_missed": missed}


def signed_in_handlers(client_factory: Callable[[], Any] | None = None, policy_factory: Callable[[Any], AgentPolicyStore] | None = None,
                       clock: Callable[[], str] = now_iso, functions: Any = None) -> dict[str, Handler]:
    """Each call opens the signed-in person's own client (and, for the question, the site's policy store). ``functions`` is the site's settings reader (``handlers.Functions``)."""
    def factory():
        if client_factory is not None:
            return client_factory()
        from papyrus_content.graphql_authoring import create_authoring_client

        return create_authoring_client()[0]

    def store(client):
        if policy_factory is not None:
            return policy_factory(client)
        from papyrus_content.agent_definitions.cli import _policy_store_for_site

        return _policy_store_for_site(client)

    def wrap(name: str, function):
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = factory()
            return function(client, arguments, caller, store(client) if name in READS_THE_SITES_POLICY else None, clock, functions)
        return handler

    return {name: wrap(name, function) for name, function in LIST_HANDLERS.items()}


#: What the console's announcements door (``announcementsRead``) serves. ``explain`` reads the site's agent policy and its settings function, which the image service function does not
#: bind; it is a command and an agents' tool. The two reads of the draft editor (PPY-9c6b89) are the editing operations' own handlers: a Delivery's versions and its channel preview.
DOOR_OPERATIONS = ("announcements_where", "announcements_recent")
DOOR_EDITOR_OPERATIONS = ("announcements_versions", "announcements_preview", "announcements_thread_show", "announcements_issue_show")
DOOR_STATUS_OPERATION = "announcements_account_status"   # the settings page's cycle spend, our post count and the budget suggestion (PPY-8037b8)


def with_client(client: Any, clock: Callable[[], str] = now_iso, *, guideline_files: Any = None, delivery_files: Any = None, environ: Any = None) -> dict[str, Handler]:
    """The door's handlers over the service function's own client: the caller's role was checked at the door, and nothing is written.

    ``guideline_files`` is where the writing guidelines are kept (the preview lays the channel's rule files over the words) and ``delivery_files`` where a Delivery's words are read."""
    from functools import partial

    from . import edit_handlers
    from .channel_preview import resolve_rules
    from .handlers import signed_in_handlers as announcement_handlers

    handlers = signed_in_handlers(client_factory=lambda: client, clock=clock)
    served = {name: handlers[name] for name in DOOR_OPERATIONS}
    served[DOOR_STATUS_OPERATION] = announcement_handlers(client_factory=lambda: client)[DOOR_STATUS_OPERATION]
    # The draft post of a Story (``announcements preview``): built here, where the site's SITE_ORIGIN, SITE_URLS_JSON and model key are (``environ``), for the command line and the hosted tools.
    served["announcements_dry_run"] = announcement_handlers(client_factory=lambda: client, environ=environ, files=delivery_files)["announcements_dry_run"]
    reads = {"announcements_versions": edit_handlers.versions_show, "announcements_thread_show": edit_handlers.thread_show,
             "announcements_preview": partial(edit_handlers.preview, rules=lambda built, section, language, channel: resolve_rules(built, section, language, channel, guideline_files))}
    from . import issue_ops

    reads["announcements_issue_show"] = issue_ops.handlers(lambda built: (lambda *args: None))["announcements_issue_show"]   # a read: no write is made, so the write is never asked for
    for name in DOOR_EDITOR_OPERATIONS:
        served[name] = (lambda function: lambda arguments, caller: function(client, arguments, caller, None, delivery_files))(reads[name])
    return served
