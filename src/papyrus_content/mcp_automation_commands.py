"""The handlers of the automation and distribution commands (PPY-50ce3b): ``procedures``, ``monitors``, ``assignments create`` and every command that runs a row of the
operation table (``announcements``, the agent controls under ``procedures``).

They are methods of ``StaffAutomationCommands``, a base of ``StaffReads``, so the papyrus command line and the hosted ``papyrus`` and ``papyrus_write`` tools reach the same
code. Public methods are exactly the registered handlers; helpers start with an underscore. Error classes are imported inside the methods from ``.command_runner``, which imports this
module.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
from typing import Any


def _tools():
    from . import command_runner

    return command_runner


def _refusal(code: str, message: str):
    """A ``ToolError`` that carries an operation's error code, so the command line and the hosted tools say what the operation said (``stale_version`` is ``stale_revision``)."""
    class Refused(_tools().ToolError):
        pass

    error = Refused(message)
    error.code = "stale_revision" if code == "stale_version" else code
    return error


def _on_iam_lane(principal) -> bool:
    """The operator's AWS lane: the process named ``--auth iam`` and the caller is the command line's operator, never a hosted tool's principal."""
    from .user_auth_mode import iam_requested

    return iam_requested() and (principal.is_operator or principal.subject == "operator")


def _actor_label(principal) -> str:
    return os.environ.get("PAPYRUS_ACTOR_LABEL") or "papyrus-cli"


class StaffAutomationCommands:
    """Commands of the automation and distribution groups. ``self.client`` is the site's GraphQL client."""

    # --- operations of the table ---------------------------------------------------------------------------------------------------------------

    def run_operation(self, principal, name: str, arguments: dict) -> dict:
        """Run one row of the operation table as the caller, through the same ``execute`` the console door and the old command line used."""
        from .actor_identity import actor_kind
        from .images.handlers import Caller, execute
        from .command_runner import caller_from_principal

        tools = _tools()
        arguments = dict(arguments)
        if "changes" in arguments:
            import yaml

            try:
                document = yaml.safe_load(arguments.pop("changes"))
            except yaml.YAMLError:
                raise tools.InvalidArgument("changes must be a YAML or JSON document.", field="changes") from None
            if not isinstance(document, dict):
                raise tools.InvalidArgument("changes must be a YAML or JSON object of settings.", field="changes")
            arguments = {**document, **arguments}
        if isinstance(arguments.get("emailSettings"), str):   # the site's email look, given as a YAML or JSON document
            import yaml

            try:
                look = yaml.safe_load(arguments["emailSettings"])
            except yaml.YAMLError:
                raise tools.InvalidArgument("emailSettings must be a YAML or JSON document.", field="emailSettings") from None
            if not isinstance(look, dict):
                raise tools.InvalidArgument("emailSettings must be a YAML or JSON object: siteName, siteUrl, theme and postalAddress.", field="emailSettings")
            arguments["emailSettings"] = look
        if isinstance(arguments.get("entry"), str):   # one list's settings, given as a YAML or JSON document (a list's entry is an object, not a flag)
            import yaml

            try:
                entry = yaml.safe_load(arguments["entry"])
            except yaml.YAMLError:
                raise tools.InvalidArgument("entry must be a YAML or JSON document.", field="entry") from None
            if not isinstance(entry, dict):
                raise tools.InvalidArgument("entry must be a YAML or JSON object: one list's settings.", field="entry")
            arguments["entry"] = entry
        # A hosted tool is an agent (is_agent). On the command line the actor is whoever is at the terminal, as it always was: a process with no terminal is an agent.
        caller = caller_from_principal(principal) if principal.is_agent else Caller(kind=actor_kind(), subject=principal.subject or "")
        envelope = execute(name, arguments, caller, self._operation_handlers())
        if not envelope["ok"]:
            error = envelope["error"]
            raise _refusal(str(error["code"]), str(error["message"]))
        return envelope["result"]

    def _operation_handlers(self) -> dict:
        from . import agent_poke_in_handlers, handoff_handlers, rating_handlers
        from .announcements import edit_handlers, handlers, learned_rule_handlers, list_handlers, list_settings_handlers, review_handlers

        def factory():
            return self.client

        merged: dict = {}
        door = review_handlers.PERSON_SESSION if getattr(self.client, "person_session", False) else True
        for module in (agent_poke_in_handlers, handlers, list_handlers, list_settings_handlers, edit_handlers, review_handlers, learned_rule_handlers, handoff_handlers, rating_handlers):
            # The person's session client may not write Delivery records (PPY-e7a232): the announcements modules send those writes through the write door, as the plain command line does.
            merged.update(module.signed_in_handlers(factory, **({"door": door} if module in (handlers, edit_handlers, review_handlers) else {})))
        return merged

    # --- newsletter issues (PPY-e490d0) --------------------------------------------------------------------------------------------------------

    def _newsletter(self, principal, query: str, field: str, arguments: dict, noun: str) -> dict:
        """One of the site's newsletter operations, asked as the signed-in person; a refusal is worded as a tool error. The AWS lane has no person to act for, so it is refused."""
        from .newsletter.signed_in import refusal_words

        tools = _tools()
        if _on_iam_lane(principal):
            raise tools.Unavailable(f"{noun} runs on your papyrus login session: run this without --auth iam.")
        answer = self._fetch(query, field, {"input": json.dumps(arguments)}, noun, keep_refusals=True)
        if isinstance(answer, dict) and answer.get("ok") is False:
            kind, words = refusal_words(answer, noun)
            raise {"forbidden": tools.ToolForbidden, "not_found": tools.NotFound, "unavailable": tools.Unavailable}.get(kind, tools.InvalidArgument)(words)
        return answer

    @staticmethod
    def _console_base() -> str | None:
        from .console_links import ConsoleLinkError, resolve_console_url

        try:
            return resolve_console_url()
        except ConsoleLinkError:
            return None

    def newsletter_issues_list(self, principal, *, listId: str | None = None, status: str | None = None, limit: int | None = None) -> dict:
        """The roundup issues, read from the announcement records: the same on every site, whichever plugin sends its mail."""
        from .announcements import roundup_issues
        from .newsletter.signed_in import DEFAULT_LIMIT, NO_CONSOLE, issue_row

        issues = self._issue_read(lambda: roundup_issues.listing(self.client, list_id=listId, status=status, limit=limit or DEFAULT_LIMIT))
        base = self._console_base()
        return {"issues": [issue_row(issue, base) for issue in issues], **({} if base else {"note": NO_CONSOLE})}

    def newsletter_issue_show(self, principal, *, delivery: str) -> dict:
        from .announcements import roundup_issues
        from .newsletter.signed_in import NO_CONSOLE, issue_row

        issue = self._issue_read(lambda: roundup_issues.show(self.client, delivery))
        base = self._console_base()
        row = issue_row(issue, base)
        row.update({name: issue[name] for name in ("entries", "intro") if name in issue})
        return {"issue": row, **({} if base else {"note": NO_CONSOLE})}

    @staticmethod
    def _issue_read(read):
        from .announcements.roundup_issues import IssueRefused

        tools = _tools()
        try:
            return read()
        except IssueRefused as refused:
            raise (tools.NotFound if refused.kind == "not_found" else tools.InvalidArgument)(str(refused)) from None

    def newsletter_test_send(self, principal, *, delivery: str, dryRun: bool = False, to: str | None = None) -> dict:
        """One test copy of the issue to the address of the account signed in here. The recipient is never an argument: the site's mailer reads it from the caller's verified token claims.
        It asks ``notificationsTestSend`` (the notifications plugin) and, where the schema has only the older newsletter plugin, ``newsletterTestSend``. With ``dryRun`` the site checks
        everything and renders the copy and mails nothing."""
        from .announcements import roundup_issues
        from .newsletter.signed_in import NEWSLETTER_TEST_SEND_MUTATION, TEST_SEND_MUTATION

        tools = _tools()
        if _on_iam_lane(principal):
            raise tools.Unavailable("Test send runs on your papyrus login session: run this without --auth iam.")
        request = self._issue_read(lambda: roundup_issues.trial_input(self.client, delivery))
        if dryRun:
            request["dryRun"] = True
        if to:
            request["to"] = to
        try:
            answer = self._newsletter(principal, TEST_SEND_MUTATION, "notificationsTestSend", request, "Test send")
        except tools.Unavailable as unavailable:
            if "notificationsTestSend" not in str(unavailable) or "undefined" not in str(unavailable):
                raise
            if dryRun:
                raise tools.Unavailable("This site sends through the older newsletter plugin, which has no dry run: run the test send itself.") from None
            answer = self._newsletter(principal, NEWSLETTER_TEST_SEND_MUTATION, "newsletterTestSend", {"issueId": delivery}, "Test send")
        recipient_address = answer.get("to") if isinstance(answer, dict) and isinstance(answer.get("to"), str) else "the account you are signed in as"
        done = {"delivery": delivery, "sent": None if dryRun else "test", "to": recipient_address, "approved": False, "scheduled": False, "readersReached": 0}
        if isinstance(answer, dict) and answer.get("subject"):
            done["subject"] = answer["subject"]
        for kept in ("messageId", "htmlBytes"):
            if isinstance(answer, dict) and answer.get(kept):
                done[kept] = answer[kept]
        return {**done, "dryRun": True, "note": "Dry run: the copy was checked and rendered, and nothing was sent."} if dryRun else done

    def newsletter_email_show(self, principal, *, delivery: str) -> dict:
        """The exact HTML and text of the issue's email as the site would send it, with its subject and size. Nothing is mailed, recorded or approved: the site renders it as a test send does and answers with it. The request always carries ``dryRun`` too, so a site too old to know ``showEmail`` only checks the issue and the answer, having no HTML, is refused."""
        from .announcements import roundup_issues
        from .newsletter.signed_in import TEST_SEND_MUTATION

        tools = _tools()
        if _on_iam_lane(principal):
            raise tools.Unavailable("Showing the email runs on your papyrus login session: run this without --auth iam.")
        request = self._issue_read(lambda: roundup_issues.trial_input(self.client, delivery))
        request["showEmail"] = True
        request["dryRun"] = True
        answer = self._newsletter(principal, TEST_SEND_MUTATION, "notificationsTestSend", request, "Email render")
        if not isinstance(answer, dict) or not isinstance(answer.get("html"), str) or not answer["html"]:
            raise tools.Unavailable("This site's version cannot show an issue's email yet (it checked the issue and mailed nothing): update the site to a release that has deliveries render.")
        shown = {"delivery": delivery, "sent": None, "approved": False, "scheduled": False, "readersReached": 0}
        for kept in ("subject", "htmlBytes", "entries", "html", "text"):
            if isinstance(answer, dict) and answer.get(kept) is not None:
                shown[kept] = answer[kept]
        return shown

    def _test_operation(self, principal, request: dict, noun: str) -> dict:
        """One of the site's test-copy operations (what a test copy did, who may be sent one), asked as the signed-in person through the same operation as the test send."""
        from .newsletter.signed_in import TEST_SEND_MUTATION

        return self._newsletter(principal, TEST_SEND_MUTATION, "notificationsTestSend", request, noun)

    def newsletter_test_status(self, principal, *, message: str) -> dict:
        """What the mail provider reported for one test copy, by the message id its test send answered with: delivered, delayed, bounced, complained, rejected, or not confirmed."""
        answer = self._test_operation(principal, {"op": "status", "messageId": message}, "Test status")
        return {key: answer[key] for key in ("messageId", "state", "sentAt", "secondsSinceSent", "events") if key in answer}

    def newsletter_testers_list(self, principal) -> dict:
        return {"testers": self._test_operation(principal, {"op": "testers", "action": "list"}, "Testers").get("testers", [])}

    def newsletter_testers_add(self, principal, *, address: str) -> dict:
        return {"testers": self._test_operation(principal, {"op": "testers", "action": "add", "address": address}, "Testers").get("testers", [])}

    def newsletter_testers_remove(self, principal, *, address: str) -> dict:
        return {"testers": self._test_operation(principal, {"op": "testers", "action": "remove", "address": address}, "Testers").get("testers", [])}

    # --- procedures ----------------------------------------------------------------------------------------------------------------------------

    def _fetch(self, query: str, field: str, variables: dict, noun: str, *, keep_refusals: bool = False) -> Any:
        """One query or mutation whose result is a JSON field, with its refusals worded as tool errors. A caller that words the site's own refusal (its message and
        every problem) passes ``keep_refusals``."""
        from .signed_in_lane import Refusal, fetch

        tools = _tools()
        try:
            return fetch(self.client, query, field, variables, noun=noun, forbidden=lambda: Refusal("forbidden"), keep_refusals=keep_refusals)
        except Refusal as refusal:
            if str(refusal) == "forbidden":
                raise tools.ToolForbidden(f"{noun} is for editors and admins.") from None
            raise tools.Unavailable(str(refusal)) from None

    def _overview(self, principal, automation_id: str | None, limit: int | None = None) -> dict:
        from . import automations
        from .automations_signed_in import OVERVIEW_QUERY

        tools = _tools()
        if _on_iam_lane(principal):
            overview = automations.automation_overview(self.client, reader=automations.monitoring_reader_from_environment(),
                                                       limit=limit or automations.DEFAULT_RUN_LIMIT, automation_id=automation_id)
        else:
            overview = self._fetch(OVERVIEW_QUERY, "automationOverview", {"automationId": automation_id}, "Procedures")
        if overview.get("state") not in ("ready", "empty"):
            raise tools.Unavailable("Procedures are unavailable for this site right now.")
        return overview

    def _summary(self, principal, automation_id: str | None) -> list[dict]:
        """Each procedure with its last run and no history: one batched read, whatever the number of procedures (PPY-52a02a)."""
        from . import automations
        from .automations_signed_in import SUMMARY_QUERY

        if _on_iam_lane(principal):
            summary = automations.automation_summary(self.client, automation_id=automation_id)
        else:
            summary = self._fetch(SUMMARY_QUERY, "automationOverview", {"automationId": automation_id}, "Procedures")
        if summary.get("state") not in ("ready", "empty"):
            raise _tools().Unavailable("Procedures are unavailable for this site right now.")
        return summary.get("automations") or []

    @staticmethod
    def _only(found: list[dict], automation_id: str) -> dict:
        if not found:
            raise _tools().NotFound(f"Procedure {_tools()._shown(automation_id)} was not found.")
        return found[0]

    @staticmethod
    def _last_run(automation: dict) -> dict | None:
        last = automation.get("lastRun")
        return {key: last.get(key) for key in ("runId", "status", "outcome", "startedAt")} if last else None

    def procedures_list(self, principal) -> dict:
        rows = [{"id": item["id"], "title": item.get("title"), "procedureKey": item.get("procedureKey"), "responsibility": item.get("responsibility"),
                 "trigger": (item.get("trigger") or {}).get("kind"), "enabled": item.get("enabled"), "lastRun": self._last_run(item)}
                for item in self._summary(principal, None)]
        return {"procedures": rows}

    def procedure_get(self, principal, *, id: str) -> dict:
        item = self._only(self._overview(principal, id, 1).get("automations") or [], id)
        return {"procedure": {**{key: value for key, value in item.items() if key not in ("runs", "outsideRuns", "outsideNotice", "lastRun")}, "lastRun": self._last_run(item)}}

    def procedure_runs(self, principal, *, id: str, limit: int | None = None) -> dict:
        from .automations import DEFAULT_RUN_LIMIT
        from .job_kinds import is_job_key

        if is_job_key(id):
            return {"runs": self._runs_of_a_job_kind(id, limit or DEFAULT_RUN_LIMIT), "outsideRuns": [], "outsideNotice": None}
        overview = self._overview(principal, id, limit)
        if overview.get("monitoring") not in (None, "ready"):
            raise _tools().Unavailable(f"The run history needs the monitoring table: {overview.get('monitoring')}.")
        item = self._only(overview.get("automations") or [], id)
        return {"runs": (item.get("runs") or [])[:limit or DEFAULT_RUN_LIMIT], "outsideRuns": item.get("outsideRuns") or [], "outsideNotice": item.get("outsideNotice")}

    def _runs_of_a_job_kind(self, key: str, limit: int) -> list[dict]:
        """The newest runs of ``job:<kind>``. A job has no automation and no trigger row, so the caller's own token reads its run records by index."""
        from .automations import run_entry
        from .job_kinds import discovered_kinds, records

        kinds = {kind.procedure_key: kind for kind in discovered_kinds().values()}
        kind = kinds.get(key)
        if kind is None:
            raise _tools().NotFound(f"There is no job kind {_tools()._shown(key)}. The kinds are: {', '.join(sorted(kinds))}.")
        rows = records.newest_runs(self.client, kind, getattr(self.client, "tenant_id", None), limit)
        return [{**run_entry({"runId": row["id"], "startedAt": row.get("startedAt") or row.get("requestedAt"), "requestedBy": row.get("requestedBy")}, row),
                 "origin": "manual", "reason": row.get("resultSummary")} for row in rows]

    def procedure_run_get(self, principal, *, run: str) -> dict:
        from . import agent_poke_in, agent_run_conduct, agent_run_undo, automations
        from .agent_run_writes import says
        from .tenancy import rows_for_tenant

        tools = _tools()
        row = automations.read_run(self.client, run)
        if row is None or not rows_for_tenant("ProcedureRun", getattr(self.client, "tenant_id", None), [row]):
            raise tools.NotFound(f"Run {tools._shown(run)} was not found.")
        entry = automations.run_entry({"runId": run, "startedAt": row.get("startedAt"), "requestedBy": row.get("requestedBy")}, row)
        conduct = agent_run_conduct.of_run(row)   # what it asked, what the gate answered, what it wrote and would have written: the proof of conduct (PPY-e0c85a)
        try:
            written = [{"kind": write["kind"], "id": write["id"], "operation": write["operation"], "says": says(write)} for write in agent_run_undo.recorded_writes(row)]
            return {"run": {**entry, "writes": written, "writesNote": None, "conduct": conduct}}
        except agent_poke_in.PokeInError as error:
            return {"run": {**entry, "writes": None, "writesNote": error.message, "conduct": conduct}}

    def procedure_start(self, principal, *, id: str, input: dict | None = None, dryRun: bool = False) -> dict:
        from . import agent_wakes, automations
        from .automations_signed_in import RUN_MUTATION

        tools = _tools()
        if dryRun and not _on_iam_lane(principal):
            raise tools.InvalidArgument("Invalid argument: dryRun. A dry run is for the operator's AWS lane (papyrus --auth iam procedures run --dry-run).", field="dryRun")
        if _on_iam_lane(principal):
            row = self.client.get_record("Automation", id)
            if not row:
                raise tools.NotFound(f"Procedure {tools._shown(id)} was not found.")
            table = automations.monitoring_table_from_environment()
            try:
                return automations.run_now(automations.read_record(row), reader=automations.MonitoringReader(table) if table is not None else None, invoke=agent_wakes.wake_sender(),
                                           actor=_actor_label(principal), supplied_input=input, dry_run=dryRun)
            except automations.AutomationError as error:
                raise tools.InvalidArgument(str(error)) from None
        result = self._fetch(RUN_MUTATION, "runAutomation", {"automationId": id, "input": None if input is None else json.dumps(input)}, "Run now")
        if result.get("state") == "refused":
            raise tools.InvalidArgument(f"Run now refused: {result.get('reason') or 'no reason given'}")
        if result.get("state") != "started":
            raise tools.Unavailable("Run now is unavailable: the site could not start the run.")
        return result

    def _admin_caller(self, principal):
        """The caller of a change only the site's admin makes, a person or an agent in that admin's session: an admin by the verified token, or on the AWS lane by the credentials."""
        from dataclasses import replace

        caller = self._caller(principal)
        return replace(caller, is_admin=True, subject="operator credentials") if _on_iam_lane(principal) else caller

    def procedure_adopt(self, principal, *, id: str, responsibility: str, movingFrom: str | None = None, onInstructionOf: str | None = None, quote: str | None = None,
                        agent: str | None = None, dryRun: bool = False) -> dict:
        from .automation_adoption import adopt
        from .automations import AutomationError
        from .story_provenance import agent_name_of, current_provenance

        try:
            return adopt(self.client, self._admin_caller(principal), id, responsibility, apply=not dryRun, on_instruction_of=onInstructionOf or "", quote=quote or "",
                         agent=agent or agent_name_of(current_provenance()) or "", moving_from=movingFrom or "")
        except AutomationError as error:
            raise _tools().InvalidArgument(str(error)) from None

    def _agent_definitions(self) -> list:
        """The agents a rung is checked against: on the command line the definition files (``--dir`` and ``--core``, as ``apply-definitions`` reads them), on the hosted tools the
        copies the site's deploy registered, which are what the site runs."""
        if self.through != "cli":
            from .agent_policy.console_rungs import registered_definitions
            from .graphql_authoring import AUTOMATION_FIELDS

            return registered_definitions(self.client.list_tenant_rows("Automation", AUTOMATION_FIELDS))
        from pathlib import Path

        from .agent_definitions import definition, release

        given = self.local_inputs.get("dir")
        folder = Path(given or release.SITE_FOLDER)
        if given and not folder.is_dir():
            raise _tools().InvalidArgument(f"The folder of definitions {folder} is not there.", field="dir")
        try:
            return release.load(folder if folder.is_dir() else None, Path(self.local_inputs.get("core") or definition.CORE_DIRECTORY))
        except release.ReleaseError as error:
            raise _tools().InvalidArgument(str(error)) from None

    def procedure_set_rung(self, principal, *, id: str, rung: str, reason: str, scope: list[str] | None = None, apply: bool = False) -> dict:
        """Preview a rung, or with ``apply`` save it. Signed in, the site's agent-policy function makes the change and checks the caller's own token again."""
        from .agent_definitions import cli as definitions_cli
        from .agent_policy import PolicyError, set_rung

        tools = _tools()
        named: dict[str, str] = {}
        for item in scope or ():
            dimension, _, value = item.partition("=")
            if not dimension or not value:
                raise tools.InvalidArgument("--scope takes DIMENSION=VALUE, for example --scope channel=linkedin.", field="scope")
            named[dimension] = value
        from .site_tenancy import policy_owner_of_client

        tenant_id = policy_owner_of_client(self.client)
        if not tenant_id:
            raise tools.InvalidArgument("The site's tenant is not known, and the site's runtime record names no policy owner for it, so the policy of one site cannot be named. "
                                        "On the command line, pass --site or sign in to the site; a site with no tenant needs its deploy to have written its record.")
        try:
            policy = definitions_cli._policy_store_for_site(self.client)
        except ValueError as error:   # the command line does not know the site's bucket: the message says how to sign in
            raise tools.InvalidArgument(str(error)) from None
        try:
            change = (set_rung.apply if apply else set_rung.plan)(policy, tenant_id, self._admin_caller(principal), self._agent_definitions(),
                                                                  id, rung, reason=reason, scope=named or None)
        except PolicyError as error:
            raise _refusal(error.code, error.message) from None
        return {"action": "apply" if apply else "dry-run", **change.as_dict(), **({} if change.changed else {"note": f"{change.responsibility} is already as asked; nothing was written."})}

    # --- monitors ------------------------------------------------------------------------------------------------------------------------------

    _MONITOR_LISTS = {"runs": "runs", "router-runs": "routerRuns", "items": "items", "email-submissions": "emailSubmissions", "classifier-status": "cyclotronStatus", "feedback-waiting": "feedbackWaiting"}

    def _monitoring(self, principal, section: str, cursor: str | None, held: bool, scope: str) -> dict:
        from .monitoring_view_cli import FEEDS_SUMMARY_QUERY, PAGE_QUERY
        tools = _tools()
        if _on_iam_lane(principal):
            raise tools.Unavailable("Monitors read through your papyrus login session: run this without --auth iam.")
        if held and section != "email-submissions":
            raise tools.InvalidArgument("Invalid argument: held. It applies only to --section email-submissions.", field="held")
        if cursor and section == "feeds":
            raise tools.InvalidArgument("Invalid argument: cursor. It continues a page of one list, not the feeds.", field="cursor")
        who = "the whole pipeline (--scope all) is for admins, and monitoring is for editors and admins" if scope == "all" else "monitoring is for editors and admins"
        query, field, variables = ((FEEDS_SUMMARY_QUERY, "monitoringOverview", {"scope": scope, "summary": True}) if section == "feeds" else
                                   (PAGE_QUERY, "monitoringPage", {"list": self._MONITOR_LISTS[section], "cursor": cursor, "filter": "held" if held else None, "scope": scope}))
        try:
            return self._fetch(query, field, variables, "Monitoring")
        except tools.ToolForbidden:
            raise tools.ToolForbidden(f"Refused: {who}.") from None

    def monitors_list(self, principal, *, section: str = "feeds", cursor: str | None = None, held: bool = False, scope: str = "publication") -> dict:
        data = self._monitoring(principal, section, cursor, held, scope)
        if section == "feeds":
            return {key: data.get(key) for key in ("state", "asOf", "scope", "notice", "router", "usage", "autoAccept", "feeds") if key in data}
        return data

    def monitor_get(self, principal, *, id: str) -> dict:
        data = self._monitoring(principal, "feeds", None, False, "publication")
        found = next((feed for feed in data.get("feeds") or [] if feed.get("id") == id), None)
        if found is None:
            raise _tools().NotFound(f"Monitor {_tools()._shown(id)} was not found.")
        return {"monitor": found}

    # --- the data API of monitors (monitor_settings.py) ----------------------------------------------------------------------------------------

    READ_QUERY = "query MonitorsRead($op: String!, $id: String, $scope: String) { monitorsRead(op: $op, id: $id, scope: $scope) }"
    CHANGE_MUTATION = "mutation MonitorsChange($op: String!, $input: AWSJSON!, $scope: String) { monitorsChange(op: $op, input: $input, scope: $scope) }"

    def _monitor_answer(self, answer: dict) -> dict:
        tools = _tools()
        if not isinstance(answer, dict) or answer.get("state"):
            raise tools.Unavailable("Monitor settings are unavailable for this site right now.")
        if answer.get("error"):
            detail = "; ".join(answer.get("problems") or [])
            text = f"{answer.get('message')}{' ' + detail + '.' if detail else ''}"
            if answer["error"] == "forbidden":
                raise tools.ToolForbidden(text)
            if answer["error"] == "not_found":
                raise tools.NotFound(text)
            raise tools.InvalidArgument(text)
        return answer

    def _monitor_change(self, principal, op: str, scope: str | None, payload: dict) -> dict:
        if _on_iam_lane(principal):
            raise _tools().Unavailable("Monitors are changed through your papyrus login session: run this without --auth iam.")
        payload = {key: value for key, value in payload.items() if value is not None}
        return self._monitor_answer(self._fetch(self.CHANGE_MUTATION, "monitorsChange", {"op": op, "input": json.dumps(payload), "scope": scope or "publication"}, "Monitors", keep_refusals=True))

    def monitor_status(self, principal, *, id: str, scope: str = "publication") -> dict:
        if _on_iam_lane(principal):
            raise _tools().Unavailable("Monitors read through your papyrus login session: run this without --auth iam.")
        return self._monitor_answer(self._fetch(self.READ_QUERY, "monitorsRead", {"op": "show", "id": id, "scope": scope}, "Monitors", keep_refusals=True))

    def monitor_create(self, principal, *, id: str, type: str, settings: dict | None = None, routing: dict | None = None, reason: str | None = None, scope: str | None = None) -> dict:
        return self._monitor_change(principal, "create", scope, {"id": id, "sourceType": type, "settings": settings, "routing": routing, "reason": reason})

    def monitor_update(self, principal, *, id: str, settings: dict | None = None, routing: dict | None = None, reason: str | None = None, scope: str | None = None) -> dict:
        return self._monitor_change(principal, "update", scope, {"id": id, "settings": settings, "routing": routing, "reason": reason})

    def monitor_run(self, principal, *, id: str, mode: list | str | None = None, reason: str | None = None, scope: str | None = None) -> dict:
        if isinstance(mode, str):   # `--mode sections` on the command line arrives as text; the data API names a list of modes
            mode = [part.strip() for part in mode.split(",") if part.strip()]
        return self._monitor_change(principal, "run", scope, {"id": id, "modes": mode, "reason": reason})

    def monitor_enable(self, principal, *, id: str, reason: str | None = None, scope: str | None = None) -> dict:
        return self._monitor_change(principal, "enable", scope, {"id": id, "reason": reason})

    def monitor_disable(self, principal, *, id: str, reason: str | None = None, scope: str | None = None) -> dict:
        return self._monitor_change(principal, "disable", scope, {"id": id, "reason": reason})

    def monitor_prime_rubric(self, principal, *, id: str, send: bool | None = None, reason: str | None = None, body: str | None = None, replaces: str | None = None) -> dict:
        """The rubric that would prime this site's classifier, exactly as it would be sent (no Cyclotron call); with ``send`` an admin sends it. An admin's ``body`` is the exact text to send instead of a model-written one, and ``replaces`` the fingerprint it must replace."""
        return self._monitor_change(principal, "prime-rubric", None, {"id": id, "send": send, "reason": reason, "text": body, "replaces": replaces})

    def monitor_pause_site(self, principal, *, publication: str, monitor: str | None = None, dryRun: bool | None = None, reason: str | None = None, scope: str | None = None) -> dict:
        return self._monitor_change(principal, "pause-site", scope, {"publication": publication, "monitor": monitor, "dryRun": dryRun, "reason": reason})

    def monitor_resume_site(self, principal, *, publication: str, monitor: str | None = None, dryRun: bool | None = None, reason: str | None = None, scope: str | None = None) -> dict:
        return self._monitor_change(principal, "resume-site", scope, {"publication": publication, "monitor": monitor, "dryRun": dryRun, "reason": reason})

    # --- assignments ---------------------------------------------------------------------------------------------------------------------------

    def assignment_apply_research_packet(self, principal, *, assignment: str, research: str, researchMode: str | None = None, dryRun: bool | None = None) -> dict:
        """Apply a finished research packet to its Story (the site's function writes the Message and the relation; this session's editor rights decide who may ask)."""
        row = self.client.get_record("Assignment", assignment)
        if not row:
            raise _tools().NotFound(f"Assignment {assignment!r} was not found.")
        lineage = str(row.get("itemLineageId") or "").strip()
        if not lineage:
            raise _tools().InvalidArgument("That Assignment has no Story, so a packet cannot be applied to one.", field="assignment")
        return self._story_operation(principal, "apply_research_packet", {"lineageId": lineage, "assignment": assignment, "research": research, "researchMode": researchMode, "dryRun": dryRun})

    def assignment_create(self, principal, *, story: str, kind: str, title: str | None = None, direction: str | None = None, section: str | None = None,
                          type: str | None = None, priority: int | None = None, responsibility: str | None = None) -> dict:
        from . import assignments_workflow

        tools = _tools()
        if not principal.is_operator:
            self._story_current(principal, lineageId=story)
        if kind == "handoff":
            for name, value in (("responsibility", responsibility), ("direction", direction)):
                if not value:
                    raise tools.InvalidArgument(f"Missing required argument: {name}. A handoff names the responsibility to ask and the direction it is given.", field=name)
            return self.run_operation(principal, "handoffs_request", {"story": story, "responsibility": responsibility, "why": direction})
        if not title:
            raise tools.InvalidArgument("Missing required argument: title.", field="title")
        who = f"agent:{principal.subject}" if principal.is_agent else principal.subject
        options: dict[str, Any] = {"title": title, "content-item": story, "actor-label": who}
        for key, value in (("section", section), ("type", type), ("priority", None if priority is None else str(priority))):
            if value is not None:
                options[key] = value
        if direction:
            options["direction" if kind == "research" else "instructions"] = direction
        create = assignments_workflow.create_research_assignment if kind == "research" else assignments_workflow.create_reporting_assignment
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                result = create(self.client, options)
        except ValueError as error:
            raise tools.InvalidArgument(str(error)) from None
        return {"assignment": {"id": result["assignmentId"], "assignmentTypeKey": result["assignmentTypeKey"], "queueKey": result["queueKey"], "status": result["status"],
                               "title": title, "itemLineageId": result["contentItemLineageId"]}}
