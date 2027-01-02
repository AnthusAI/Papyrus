"""The announcement review operations on the signed-in lane (PPY-97c0f2): show and set the ``announce`` rung and its overrides, and change one Delivery's review.

Setting the policy goes through ``AgentPolicyStore`` (admins who are people; an agent is blocked), so the document, its versions and its refusals are the ones
``papyrus procedures set-rung`` uses. These handlers need no X settings and no site origin, so they do not build the announcement ``Services``.
"""
from __future__ import annotations

import os
from functools import partial
from typing import TYPE_CHECKING, Any, Callable, Mapping

from papyrus_content.editorial_context import hosted_publication
from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome
from papyrus_content import story_address

if TYPE_CHECKING:   # the policy package imports the operation table, which imports this module's handlers: the real imports are made inside the calls
    from papyrus_content.agent_policy import AgentPolicyStore


def _publication(client: Any) -> str:
    try:
        return hosted_publication(client)["key"]
    except ValueError as error:
        raise ImageOperationError("service_unavailable", str(error)) from error


def _tenant(client: Any) -> str:
    tenant = getattr(client, "tenant_id", None)
    if not tenant:
        raise ImageOperationError("service_unavailable", "The site's tenant is not known: sign in to the site so the policy of one site is read.")
    return str(tenant)


def _scope(arguments: dict) -> dict[str, str]:
    return {name: arguments[name] for name in ("list", "kind", "channel") if arguments.get(name)}


def review_show(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore) -> Outcome:
    return Outcome(show_review(policy, _tenant(client), arguments), _publication(client))


def show_review(policy: AgentPolicyStore, tenant: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """What ``announcements_review_show`` answers, from the policy alone: the command line's handler and the agent-policy function (the console's door) both call it."""
    from . import review_policy

    state = policy.read(tenant)
    summary = review_policy.review_summary(state)
    if arguments.get("channel") and arguments.get("kind"):
        choice = review_policy.choose(state, channel=arguments["channel"], kind=arguments["kind"], list_id=arguments.get("list"))
        summary["chosen"] = {"approval": choice.approval, "rung": choice.rung, "policy": choice.policy, "reason": choice.reason}
    return summary


def review_set(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore) -> Outcome:
    from papyrus_content.agent_policy import PolicyError

    from . import review_policy

    approval, scope, reason = arguments["approval"], _scope(arguments), arguments["reason"]
    tenant = _tenant(client)
    if caller.kind == "agent":
        # An agent on a named person's instruction, in that person's admin session (agent_policy/delegation.py): recorded as theirs, entered by the agent.
        from papyrus_content.agent_policy import PolicyError
        from papyrus_content.agent_policy.delegation import delegated_caller
        from papyrus_content.images.profile_handlers import identify

        try:
            caller, added = delegated_caller(identify(client, caller), person=arguments.get("onInstructionOf", ""), quote=arguments.get("quote", ""), agent=arguments.get("agent", ""),
                                             rung=review_policy.RUNG_OF.get(approval) or "off")
        except PolicyError as error:
            raise ImageOperationError(error.code, error.message) from error
        reason = f"{reason.strip()} {added}"
    try:
        result = set_review_by_person(policy, tenant, caller, approval, scope, reason)
    except PolicyError as error:
        raise ImageOperationError(error.code, error.message) from error
    return Outcome(result, _publication(client))


def set_review_by_person(policy: AgentPolicyStore, tenant: str, caller: Caller, approval: str, scope: Mapping[str, str], reason: str) -> dict[str, Any]:
    """The change ``announcements_review_set`` makes once who is asking is settled, and its answer. Raises ``PolicyError``. The command line's handler calls it after an agent's
    delegation; the agent-policy function (the console's door) calls it only for an admin signed in through a person-only app client."""
    from papyrus_content.agent_policy import PolicyError

    from . import review_policy

    before = policy.read(tenant)
    if approval == "inherit":
        if not scope:
            raise PolicyError("invalid_input", "inherit takes an override away: name the channel, kind or list it was for.")
        after = review_policy.remove_override(policy, tenant, caller, scope, reason=reason)
    else:
        after = review_policy.set_review(policy, tenant, caller, approval, reason=reason, scope=scope or None)
    rung = review_policy.RUNG_OF.get(approval)
    return {"policyVersion": after.version, "approval": None if approval == "inherit" else approval, "rung": rung or "inherit", "scope": dict(scope) if scope else None,
            "changed": after.version != before.version}


from .copy_edit_gate import held_by_copy_edit  # noqa: E402


def _on_a_persons_instruction(client: Any, caller: Caller, arguments: dict) -> tuple[Caller, str]:
    """An agent on a named admin's instruction, in that person's own session (agent_policy/delegation.py): the person chose this one Delivery's review, the agent entered it."""
    if caller.kind != "agent":
        return caller, ""
    from papyrus_content.agent_policy import PolicyError
    from papyrus_content.agent_policy.delegation import on_instruction_of
    from papyrus_content.images.profile_handlers import identify

    # Behind the announcements write door the caller is already who the verified identity says; only a local command line reads its own login (identify).
    known = caller if caller.subject else identify(client, caller)
    try:
        return on_instruction_of(known, person=arguments.get("onInstructionOf", ""), quote=arguments.get("quote", ""), agent=arguments.get("agent", ""))
    except PolicyError as error:
        raise ImageOperationError(error.code, error.message) from error


def delivery_review_set(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, timers: Any = None) -> Outcome:
    from .deliveries import Deliveries   # the records read the relation types (yaml); the image service function imports this module with the standard library only
    from .records import RecordError

    caller, instruction = _on_a_persons_instruction(client, caller, arguments)
    deliveries = Deliveries(client, timers=timers)
    row = deliveries.get(arguments["delivery"])
    if row is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
    try:
        changed = deliveries.change_approval(row, arguments["approval"], by=f"{caller.subject} {instruction}".strip() if instruction else (caller.subject or "an editor"))
    except RecordError as error:
        raise ImageOperationError("constraint_conflict", str(error)) from error
    return Outcome({"id": changed["id"], "approval": changed["approval"], "approvalPolicy": changed["approvalPolicy"], "approvedBy": changed.get("approvedBy")}, _publication(client))


def record_manual(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None) -> Outcome:
    """A person posted a manual Delivery's words by hand: record the address. The attempt names the signed-in person (never a machine)."""
    from .attempts import Attempts
    from .deliveries import Deliveries
    from .records import RecordError, attempt_log

    if not caller.subject:
        raise ImageOperationError("not_authorized", "Nobody is signed in, so the manual post cannot record who posted it.")
    deliveries = Deliveries(client, files)
    if deliveries.get(arguments["delivery"]) is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
    try:
        written = Attempts(deliveries).record_manual(arguments["delivery"], arguments["url"], by=caller.subject)
    except RecordError as error:
        raise ImageOperationError("constraint_conflict", str(error)) from error
    return Outcome({"id": written["id"], "state": written["state"], "resultUrl": written["resultUrl"], "attempt": attempt_log(written)[-1]}, _publication(client))


def correct(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, judge: Any = None, story: Any = None, environ: Mapping[str, str] | None = None,
            removers: Callable[[Mapping[str, Any]], Any] | None = None, budget: Any = None) -> Outcome:
    """Correct a Delivery that went: the words are checked as a new Delivery's are, then the next generation is written (``Deliveries.supersede``). Writes nothing when the
    words fail or the Delivery may not be corrected, and says why in plain words. Sends nothing: the new Delivery goes through the worker under its own review.

    Where the channel can remove the old one (X) the old post is deleted as part of the correction, and the deletion cost is written on the old Delivery. The signed-in command line
    holds no rights on Caducus, so it has no ``removers`` and writes the correction only: the deliver side deletes the old post before it sends the new one (``x_runner.XRunner``)."""
    from . import corrections
    from .decisions import Announcements
    from .deliveries import Deliveries
    from .records import RecordError
    from .withdrawals import Withdrawals

    environment = os.environ if environ is None else environ
    deliveries = Deliveries(client, files)
    old = deliveries.get(arguments["delivery"])
    if old is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")

    def origin() -> str:
        value = (environment.get("SITE_ORIGIN") or "").strip()
        if not value:
            raise ImageOperationError("service_unavailable", "Set SITE_ORIGIN to the site's public address (for example https://news.example) so the post's link can be checked.")
        return value

    def made_judge() -> Any:
        if judge is not None:
            return judge
        from papyrus_content import fact_check
        from papyrus_content.model_defaults import DEFAULT_LLM_MODEL
        from papyrus_content.multi_search_research import openai_llm

        return fact_check.llm_judge(openai_llm(model=DEFAULT_LLM_MODEL), model=DEFAULT_LLM_MODEL)

    from .recheck_budget import BudgetStopped, CountedJudge, budget_from_environment, run_id_of

    counted = budget or (None if judge is not None else budget_from_environment(client, environment))   # a judge given by the caller is a stand-in that makes no paid call
    counting_judge = made_judge if counted is None else CountedJudge(counted, run_id_of(str(old["id"]), int(old["version"]), counted.clock()), made_judge)
    try:
        facts = story or (lambda: corrections.story_of(client, old["announcementId"], addresses=story_address.from_environment(environment)))
        try:
            checks = corrections.check_words(old, arguments["text"], story=facts, site_origin=origin, judge=counting_judge)
        finally:
            if counted is not None:
                counting_judge.settle()
        by = caller.subject or "papyrus-cli"
        words = corrections.words(old, arguments["text"], story=facts, site_origin=origin)
        written = corrections.correct(deliveries, old, words, checks, by=by, drafted_by=by if caller.kind == "person" else "machine")
        if removers is not None:
            Withdrawals(deliveries, Announcements(client, deliveries), removers).delete_superseded(old, by=by)
    except corrections.ChecksFailed as failed:
        raise ImageOperationError("checks_failed", str(failed), details={"checks": failed.checks}) from failed
    except (RecordError, BudgetStopped) as refused:
        raise ImageOperationError("constraint_conflict", str(refused)) from refused
    return Outcome({"id": written["id"], "generation": int(written["generation"]), "supersedes": written["supersedes"], "state": written["state"], "approval": written["approval"],
                    "checks": [{"name": check["name"], "passed": check["passed"]} for check in checks]}, _publication(client))

def rechecker_for(client: Any, deliveries: Any, *, environ: Mapping[str, str] | None = None, judge: Any = None, story: Any = None, budget: Any = None) -> Callable[..., Any]:
    """What runs the facts check on the newest words of one X Delivery (``recheck.recheck``), where the function's own model key and ``SITE_ORIGIN`` are. The Story, the origin and the judge are made only when
    a check needs them, so a Delivery on another channel never asks for a model key."""
    from . import corrections, recheck, recheck_budget

    environment = os.environ if environ is None else environ

    def origin() -> str:
        value = (environment.get("SITE_ORIGIN") or "").strip()
        if not value:
            raise ImageOperationError("service_unavailable", "Set SITE_ORIGIN to the site's public address (for example https://news.example) so the post's link can be checked.")
        return value

    def made_judge() -> Any:
        if judge is not None:
            return judge
        from papyrus_content import fact_check
        from papyrus_content.model_defaults import DEFAULT_LLM_MODEL
        from papyrus_content.multi_search_research import openai_llm

        return fact_check.llm_judge(openai_llm(model=DEFAULT_LLM_MODEL), model=DEFAULT_LLM_MODEL)

    def run(row: Mapping[str, Any], text: str, *, by: str, now: str | None = None) -> Any:
        facts = story or (lambda: corrections.story_of(client, row["announcementId"], addresses=story_address.from_environment(environment)))
        counted = budget or recheck_budget.budget_from_environment(client, environment)
        return recheck.recheck(deliveries, row, text, story=facts, site_origin=origin, judge=made_judge, budget=counted, by=by, now=now)

    return run


def recheck_delivery(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None, files: Any = None, judge: Any = None, story: Any = None,
                     environ: Mapping[str, str] | None = None, timers: Any = None, budget: Any = None) -> Outcome:
    """Run the facts check on the newest words of an X Delivery. A pass takes a Delivery that a failed check blocked back to ready under the review it has; a failure says which sentence of this
    version the Story does not support. It makes the one model call a draft's check makes, and sends nothing."""
    from . import corrections
    from .delivery_versions import Versions
    from .deliveries import Deliveries
    from .recheck_budget import BudgetStopped
    from .records import RecordError

    deliveries = Deliveries(client, files, timers)
    row = deliveries.get(arguments["delivery"])
    if row is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
    try:
        text = Versions(deliveries).text(row)
        if not text:
            raise ImageOperationError("constraint_conflict", f"{row['id']} has no words to check.")
        done = rechecker_for(client, deliveries, environ=environ, judge=judge, story=story, budget=budget)(row, text, by=caller.subject or "papyrus-cli")
    except (corrections.CannotCheck, BudgetStopped) as refused:
        raise ImageOperationError("constraint_conflict", str(refused)) from refused
    except RecordError as refused:
        raise ImageOperationError("constraint_conflict", str(refused)) from refused
    return Outcome({"id": done.row["id"], "version": done.version, "state": done.row["state"], "passed": not done.problems, "unblocked": done.unblocked, "problems": done.problems,
                    "checks": [{"name": check["name"], "passed": check["passed"]} for check in done.checks if check["name"] in ("length", "markup", "rules", "facts", "repeats")]}, _publication(client))


def who_withdraws(caller: Caller) -> str:
    """Who a withdrawal is recorded as: the signed-in person, and for an agent acting in that person's session the person with the words that say an agent did it.
    The record never shows an agent's act as the person's own."""
    signed_in = caller.subject or "papyrus-cli"
    return f"{signed_in} via an agent" if caller.kind == "agent" else signed_in


def withdraw(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, removers: Callable[[Mapping[str, Any]], Any] | None = None,
             environ: Mapping[str, str] | None = None, timers: Any = None) -> Outcome:
    """Withdraw a Delivery and record who. An agent in a signed-in session may, as the person may. What has not gone is stopped; a post on X is deleted through the site's own X channel (``removers``), which this lane may not hold."""
    from .decisions import Announcements
    from .deliveries import Deliveries
    from .records import RecordError
    from .withdrawals import ChannelUnavailable, Withdrawals

    deliveries = Deliveries(client, files, timers)
    announcements = Announcements(client, deliveries)
    row = deliveries.get(arguments["delivery"])
    if row is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
    by = who_withdraws(caller)
    if removers is None and row.get("state") == "sent" and row.get("channel") == "x":
        return _withdraw_by_the_runner(client, deliveries, row, by, environ)
    try:
        written = Withdrawals(deliveries, announcements, removers or (lambda row: None)).withdraw(row["id"], by=by)
    except ChannelUnavailable as unavailable:
        raise ImageOperationError("service_unavailable", str(unavailable)) from unavailable
    except RecordError as refused:
        raise ImageOperationError("constraint_conflict", str(refused)) from refused
    state = (announcements.get(row["announcementId"]) or {}).get("state")
    return Outcome({"id": written["id"], "state": written["state"], "withdrawnBy": by, "cost": written.get("cost"), "announcementState": state}, _publication(client))


def _withdraw_by_the_runner(client: Any, deliveries: Any, row: Mapping[str, Any], by: str, environ: Mapping[str, str] | None) -> Outcome:
    """A post that went on X is deleted by the site's runner, which holds the X channel; this lane records the request and says where it stands. Asked again, it reads the answer."""
    from . import withdraw_wake
    from .decisions import Announcements
    from .withdrawals import sent_event

    if sent_event(row) is None:
        raise ImageOperationError("constraint_conflict", f"{row['id']} was posted by a person by hand, so it is deleted by hand where it was posted; it stays sent.")
    environment = os.environ if environ is None else environ
    problem = withdraw_wake.wiring_problem(environment)
    if problem:
        raise ImageOperationError("service_unavailable", f"{row['id']} is a post on x; deleting it needs the site's runner, which holds the X channel, and {problem}.")
    earlier_failure = withdraw_wake.reason_of_last_failure(row) if withdraw_wake.status_of(row) == withdraw_wake.FAILED else ""
    requested = withdraw_wake.request_withdrawal(deliveries, row, by=by, environ=environment)
    if withdraw_wake.status_of(requested) == withdraw_wake.FAILED:
        raise ImageOperationError("service_unavailable", withdraw_wake.reason_of_last_failure(requested))
    waiting = withdraw_wake.status_of(row) == withdraw_wake.PENDING
    note = ("The request is still waiting for the site's runner; ask again to read how it ended." if waiting else
            "The site's runner deletes the post and records who asked. Ask again to read how it ended; a refusal by X is written on the Delivery and flagged for a person.")
    if earlier_failure:
        note = f"The last request failed ({earlier_failure}); this one was sent again. " + note
    state = (Announcements(client, deliveries).get(row["announcementId"]) or {}).get("state")
    return Outcome({"id": row["id"], "state": "withdrawal_requested", "withdrawnBy": by, "cost": None, "announcementState": state, "note": note}, _publication(client))


def release(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, timers: Any = None) -> Outcome:
    """Release a Delivery (PPY-65d8b6): approve the version that would go, as the caller. The approval is a change the announce agent wakes for (PPY-1de948), and that run
    sends what is due, so a released Delivery goes now, through its channel's own attempt. Releasing one that is already approved changes nothing, except that one whose earlier send was refused and that waits for nothing becomes due at once."""
    from .deliveries import Deliveries
    from .records import NONE, RecordError, now_iso

    deliveries = Deliveries(client, timers=timers)
    row = deliveries.get(arguments["delivery"])
    if row is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
    instruction = ""
    held = held_by_copy_edit(row)
    if deliveries.is_approved(row) and not held:
        deliveries.due_after_a_persons_answer(row, at=now_iso(), by=caller.subject or "an editor")
        return Outcome({"id": row["id"]}, _publication(client))
    if held:
        caller, instruction = _on_a_persons_instruction(client, caller, arguments)
    try:
        changed = deliveries.change_approval(row, NONE, by=f"{caller.subject} {instruction}".strip() if instruction else (caller.subject or "an editor"))
    except RecordError as error:
        raise ImageOperationError("constraint_conflict", str(error)) from error
    return Outcome({"id": changed["id"]}, _publication(client))


def lists_assemble(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None = None, files: Any = None, timers: Any = None,
                   environ: Mapping[str, str] | None = None, lists: Callable[[Any], tuple[str, Any]] | None = None, settings: Callable[[Any], dict] | None = None, now: str | None = None) -> Outcome:
    """Make or refill the coming issue of one list now (PPY-dc5d9e): the assembler's own run (``list_cadence.assembler.assemble_now``) at the rung draft, so the Announcement and a draft email
    Delivery are written and nothing is approved or sent. A person asks for it, so the site's agent policy does not decide whether it runs; the list's own rung can still narrow it.
    The run reads the Stories and the lists as the site's function does (its ``SITE_ORIGIN`` and ``SITE_URLS_JSON`` name the Story pages), so it goes through the write door on the signed-in lane."""
    from papyrus_content.agent_definitions.cli import list_settings_store_for_site
    from papyrus_content.list_cadence import assembler

    from .deliveries import Deliveries
    from .records import RecordError

    environment = os.environ if environ is None else environ
    if lists is not None:   # a spec's stand-in for the site's lists store
        tenant, store = lists(client)
    else:
        tenant = (environment.get("PAPYRUS_TENANT_ID") or "").strip() or getattr(client, "tenant_id", None)   # the function's own tenant, or the signed-in site's
        if not tenant:
            raise ImageOperationError("service_unavailable", "The site's tenant is not known: sign in to the site so the lists of one site are read.")
        store = list_settings_store_for_site(client)
    try:
        services = assembler.services_for(client, environment, settings=store, tenant=str(tenant), deliveries=Deliveries(client, files, timers),
                                          edit_settings=(lambda: settings(client)) if settings is not None else None)
        run = assembler.assemble_now(services, arguments["list"], now=now, dry_run=bool(arguments.get("dryRun")))
    except assembler.AssemblerError as refused:
        raise ImageOperationError("invalid_input", str(refused)) from refused
    except RecordError as refused:
        raise ImageOperationError("constraint_conflict", str(refused)) from refused
    answer = run.as_dict()
    answer.setdefault("entries", [])
    answer["leftOut"] = answer.pop("left_out", {})
    answer["wouldAdd"] = answer.pop("would_add", None)
    answer["wouldTrim"] = answer.pop("would_trim", None)
    answer["wouldKeep"] = answer.pop("would_keep", None)
    answer["sent"] = False
    return Outcome({key: value for key, value in answer.items() if value is not None}, _publication(client))


REVIEW_HANDLERS: dict[str, Callable[..., Outcome]] = {"announcements_release": release, "announcements_review_show": review_show, "announcements_review_set": review_set, "announcements_delivery_review_set": delivery_review_set,
                                                 "announcements_record_manual": record_manual, "announcements_correct": correct, "announcements_recheck": recheck_delivery, "announcements_withdraw": withdraw,
                                                 "announcements_lists_assemble": lists_assemble}


def signed_in_handlers(client_factory: Callable[[], Any] | None = None, policy_factory: Callable[[Any], AgentPolicyStore] | None = None, files: Any = None, *, judge: Any = None, story: Any = None,
                       environ: Mapping[str, str] | None = None, removers: Callable[[Mapping[str, Any]], Any] | None = None, door: bool | None = None) -> dict[str, Handler]:
    """Each call opens the signed-in person's own client and the site's policy store. ``files`` is where a Delivery's words are read (the Delivery's own attachments when None). ``judge``, ``story`` and ``environ`` are for the check of a correction's words (the model's judge, the
    Story's facts, ``SITE_ORIGIN``); a spec passes fakes. ``removers`` answers the channel that deletes a post (Caducus's ``x``), which this lane does not hold. ``door`` says whether a person's Delivery write goes through the announcements write door
    (``uses_write_door``): left out, it does when the lane opens its own client; the unified command and tool pass the person's session client and say ``door=True``."""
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

    def wrap(function, name=None):
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = factory()
            if uses_write_door(name, client_factory, door):
                return through_write_door(name, arguments, caller, client)
            return function(client, arguments, caller, store(client))
        return handler

    extras = {record_manual: {"files": files}, correct: {"files": files, "judge": judge, "story": story, "environ": environ, "removers": removers},
              recheck_delivery: {"files": files, "judge": judge, "story": story, "environ": environ},
              withdraw: {"files": files, "removers": removers, "environ": environ}, lists_assemble: {"files": files, "environ": environ}}
    return {name: wrap(partial(function, **extras[function]) if function in extras else function, name) for name, function in REVIEW_HANDLERS.items()}


#: What the announcements write door (``announcementsWrite``) serves: a person's decision about one Delivery, and the edits of its words (PPY-e7a232). The person's own credential may not write Delivery records,
#: so the door checks who is asking and the image service function writes with its own role.
DOOR_WRITE_OPERATIONS = ("announcements_delivery_review_set", "announcements_release", "announcements_draft", "announcements_candidate_choose", "announcements_pinned_change", "announcements_unlock", "announcements_thread_start", "announcements_thread_save", "announcements_schedule",
                         "announcements_withdraw", "announcements_retry", "announcements_recheck", "announcements_record_manual", "announcements_correct", "announcements_lists_assemble",
                         "announcements_resume_deliveries", "announcements_issue_remove", "announcements_issue_restore", "announcements_issue_rewrite", "announcements_issue_approve")
WRITE_DOOR = "announcementsWrite"
PERSON_SESSION = "person-session"   # ``door`` value: the caller's client holds a person's own token, whatever lane the host runs in
WRITE_DOOR_MUTATION = ("mutation AnnouncementsWrite($op: String!, $input: AWSJSON, $requestId: ID!, $actorKind: String) "
                       "{ announcementsWrite(op: $op, input: $input, requestId: $requestId, actorKind: $actorKind) }")


def uses_write_door(name: str, client_factory: Callable[[], Any] | None, door: bool | None) -> bool:
    """Whether a person's call of ``name`` goes through the write door instead of writing with their own credential. A lane that opens the person's client itself (no ``client_factory``) does;
    a spec that hands in a fake client does not; the unified command and tool hand in the person's session client and pass ``door=True``. Never on the AWS lane (``--auth iam``), which writes with its own role."""
    if door == PERSON_SESSION:   # the client carries a person's own token (the hosted tools): the function's AWS lane setting says nothing about who signed this call
        return name in DOOR_WRITE_OPERATIONS
    return name in DOOR_WRITE_OPERATIONS and (client_factory is None if door is None else door) and signed_in_lane()


def retry_delivery(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore | None = None, files: Any = None, timers: Any = None) -> Outcome:
    """A person decided a failed Delivery should be tried again: it goes back to ready (``Deliveries.retry``). The door's own form of ``handlers.retry``, which needs the spend services the door does not hold."""
    from .deliveries import Deliveries
    from .records import RecordError

    deliveries = Deliveries(client, files, timers)
    row = deliveries.get(arguments["delivery"])
    if row is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
    try:
        written = deliveries.retry(row, by=caller.subject or "an editor")
    except RecordError as refused:
        raise ImageOperationError("constraint_conflict", str(refused)) from refused
    return Outcome({"id": written["id"], "state": written["state"]}, _publication(client))


def resume_deliveries(client: Any, arguments: dict, caller: Caller, policy: Any = None, files: Any = None, timers: Any = None) -> Outcome:
    """A person's resume or bigger budget lifted the guard: each Delivery named that is still blocked on a pause or the budget goes back to ready and due now (``x_runner.resume_one``).
    The door's own form of the release step, because a person's token may not write a Delivery; it names Deliveries the person's side read, and re-checks each one here."""
    from .deliveries import Deliveries
    from .x_runner import GUARD_CODES, resume_one
    from .records import BLOCKED

    deliveries = Deliveries(client, files, timers)
    now = arguments.get("now")
    resumed = []
    for delivery_id in arguments.get("deliveries") or []:
        row = deliveries.get(delivery_id)
        if row is not None and row.get("state") == BLOCKED and row.get("blockedReason") in GUARD_CODES:
            resumed.append(resume_one(deliveries, row, by=caller.subject or "an editor", now=now))
    return Outcome({"resumed": resumed}, _publication(client))


def door_write_handlers(client: Any, files: Any = None, timers: Any = None, environ: Mapping[str, str] | None = None, settings: Callable[[Any], dict] | None = None,
                        account: Callable[[Any], str | None] | None = None, issue_persist: Callable[..., None] | None = None,
                        lists: Callable[[Any], tuple[str, Any]] | None = None, check_budget: Any = None) -> dict[str, Handler]:
    """The door's handlers over the service function's own client. None of them reads the agent policy, so no policy store is opened; a Delivery's words are its own
    attachments (``deliveries.AttachmentFiles``), uploaded through presigned slots. ``timers`` are the site's follow-up timers for its Deliveries
    (``delivery_timers.DeliveryTimers``): a review change, a release, an edit or an unlock that moves a Delivery's due time moves its timer, so it is sent at its time."""
    from .deliveries import Deliveries
    from .edit_handlers import DOOR_EDIT_OPERATIONS, EDIT_HANDLERS

    handlers: dict[str, Handler] = {name: (lambda function: lambda arguments, caller: function(client, arguments, caller, None, timers=timers))(REVIEW_HANDLERS[name])
                                    for name in ("announcements_delivery_review_set", "announcements_release")}
    # A person stops a Delivery that has not gone (Today's "going out unless you stop it"). The door holds no X channel, so a post that went is refused in words, never half done.
    handlers["announcements_withdraw"] = lambda arguments, caller: withdraw(client, arguments, caller, None, files, timers=timers, environ=environ)
    handlers["announcements_record_manual"] = lambda arguments, caller: record_manual(client, arguments, caller, None, files)
    # A correction's words are checked here, where the function's own model key and ``SITE_ORIGIN`` are (``environ``); the old post is not deleted (the door holds no X channel): the deliver side does it before it sends the new one.
    handlers["announcements_correct"] = lambda arguments, caller: correct(client, arguments, caller, None, files, environ=environ, budget=check_budget)
    handlers["announcements_retry"] = lambda arguments, caller: retry_delivery(client, arguments, caller, None, files, timers)
    handlers["announcements_recheck"] = lambda arguments, caller: recheck_delivery(client, arguments, caller, None, files, environ=environ, timers=timers, budget=check_budget)
    handlers["announcements_resume_deliveries"] = lambda arguments, caller: resume_deliveries(client, arguments, caller, None, files, timers)
    # The assembler's run for one list, on demand: it reads the Stories and writes the draft issue with this function's own role, on this function's SITE_ORIGIN and SITE_URLS_JSON.
    handlers["announcements_lists_assemble"] = lambda arguments, caller: lists_assemble(client, arguments, caller, None, files, timers, environ, lists, settings)
    # A newsletter issue, an issue Story or a Delivery (PPY-2c29e5, PPY-849bf1): the same operations as a person's and an agent's, over the function's own client; its write is the one atomic write of the Story's next version.
    from . import issue_ops, issue_story_door

    issue = issue_ops.handlers(lambda built: issue_persist or issue_story_door.through_graphql(built), files)   # one write path: the site's ``issueStorySave`` mutation (``issue_persist`` is a spec's in-memory stand-in for it)
    for name in ("announcements_issue_remove", "announcements_issue_restore", "announcements_issue_rewrite", "announcements_issue_approve"):
        handlers[name] = (lambda function: lambda arguments, caller: function(client, arguments, caller, None, files, timers_=timers))(issue[name])
    for name in DOOR_EDIT_OPERATIONS:
        function = partial(EDIT_HANDLERS[name], settings=settings) if name == "announcements_schedule" else EDIT_HANDLERS[name]   # the post spacing a schedule reads is the site's settings
        if name == "announcements_thread_start":
            function = partial(EDIT_HANDLERS[name], environ=environ, account=account)   # the Story's link is made on this function's own SITE_ORIGIN and SITE_URLS_JSON
        elif name == "announcements_draft":
            function = partial(EDIT_HANDLERS[name], rechecker=rechecker_for(client, Deliveries(client, files, timers), environ=environ, budget=check_budget))   # the facts check runs on the words a person or an agent saves
        elif name == "announcements_thread_save":
            function = partial(EDIT_HANDLERS[name], environ=environ)   # the link a saved thread must carry is the Story's address on the same origin
        handlers[name] = (lambda function: lambda arguments, caller: function(client, arguments, caller, None, files, timers=timers))(function)
    return handlers


READ_DOOR_QUERY = "query AnnouncementsRead($op: String!, $input: AWSJSON, $actorKind: String) { announcementsRead(op: $op, input: $input, actorKind: $actorKind) }"
#: What the announcements read door runs for the command line and the hosted tools, beyond the console's reads: the draft post of a Story. It needs the site's public address and URL settings
#: (``SITE_ORIGIN``, ``SITE_URLS_JSON``) and a model key, which only the site's functions hold.
DOOR_READ_OPERATIONS = ("announcements_dry_run",)


def uses_read_door(name: str, client_factory: Callable[[], Any] | None, door: bool | None) -> bool:
    """Whether ``name`` is answered by the site's ``announcementsRead`` door (the same rule as ``uses_write_door``, so the hosted tools, whose function runs on the AWS lane but whose client holds a person's own token, use it too)."""
    if door == PERSON_SESSION:
        return name in DOOR_READ_OPERATIONS
    return name in DOOR_READ_OPERATIONS and (client_factory is None if door is None else door) and signed_in_lane()


def through_read_door(name: str, arguments: dict, caller: Caller, client: Any) -> Outcome:
    """On the signed-in lane: ask the site's ``announcementsRead`` door, declaring an agent as one, and read its envelope back as the local handler's answer."""
    import json

    raw = client.graphql(READ_DOOR_QUERY, {"op": name, "input": json.dumps(arguments), "actorKind": "agent" if caller.kind == "agent" else None})["announcementsRead"]
    envelope = json.loads(raw) if isinstance(raw, str) else raw
    if not envelope.get("ok"):
        error = envelope.get("error") or {}
        raise ImageOperationError(str(error.get("code") or "service_unavailable"), str(error.get("message") or "The announcements door refused the request."))
    return Outcome(envelope.get("result"), str(envelope.get("publication") or _publication(client)))


def through_write_door(name: str, arguments: dict, caller: Caller, client: Any) -> Outcome:
    """On the signed-in lane: hand the call to the site's ``announcementsWrite`` door, declaring an agent as one, and read its envelope back as the local handler's answer."""
    import json
    import uuid

    variables = {"op": name, "input": json.dumps(arguments), "requestId": caller.request_id or str(uuid.uuid4()), "actorKind": "agent" if caller.kind == "agent" else None}
    raw = client.graphql(WRITE_DOOR_MUTATION, variables)[WRITE_DOOR]
    envelope = json.loads(raw) if isinstance(raw, str) else raw
    if not envelope.get("ok"):
        error = envelope.get("error") or {}
        raise ImageOperationError(str(error.get("code") or "service_unavailable"), str(error.get("message") or "The announcements door refused the request."))
    return Outcome(envelope.get("result"), str(envelope.get("publication") or _publication(client)))


def signed_in_lane() -> bool:
    return (os.environ.get("PAPYRUS_GRAPHQL_AUTH") or "").strip().lower() != "iam"
