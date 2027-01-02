"""The announcement operations on the signed-in lane: each call opens the person's own authoring client, so the backend applies their rights. The settings and the X
connection are read and changed through the site's ``announcements`` function (``Functions``), which applies every rule and checks the role (editors read, admins
change). The same handlers serve the CLI, the MCP tools and the console door.

What the signed-in lane cannot do is read Caducus's delivery log or hand it an event: those need the site's own stack. It writes Deliveries' own records (a pause lifted puts the
Deliveries it held back to ready) and leaves the sending to the deliver side (``x_runner.XRunner``). The Announcements themselves are read by ``where``, ``recent`` and ``explain``
(``list_handlers.py``).
"""
from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any, Callable, Mapping

from papyrus_content import console_links
from papyrus_content.editorial_context import hosted_publication
from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome

from . import operations
from .deliveries import Deliveries
from .hashtags import story_hashtags
from .remote_broadcaster import site_activity
from .operations import Services
from .spend import FunctionLedger
from .x_account import AnnouncementError
from .x_runner import SpendControl
from papyrus_content import story_address

if TYPE_CHECKING:   # the X part imports the review policy, which imports the operation table that imports this module
    from .x_announce import XServices

ORIGIN_ENV = "SITE_ORIGIN"


class Functions:
    """The settings document and the X connection as the site's ``announcements`` function serves them (PPY-2deb63, PPY-ae9d06): the signed-in person's own client calls its
    GraphQL operations, so the function applies every rule and the person's role is checked there (editors read, admins change). It has the reader and writer methods of
    ``settings.AnnouncementSettings`` and the status of ``x_account.XAccounts``, so the announcement code reads either in the same way."""

    def __init__(self, client: Any):
        self.client = client

    def _call(self, field: str, payload: dict, *, mutation: bool = False) -> dict:
        kind = "mutation" if mutation else "query"
        text = f"{kind} {field[0].upper() + field[1:]}($input: AWSJSON) {{ {field}(input: $input) }}"
        answer = json.loads(self.client.graphql(text, {"input": json.dumps(payload)})[field])
        if not answer.get("ok"):
            raise AnnouncementError(answer.get("error") or "refused", answer.get("message") or "The site refused the request.")
        return answer

    def read(self) -> dict:
        return self._call("announcementsSettings", {})["settings"]

    def save(self, proposed: dict, connection_status: str) -> dict:
        return self._call("announcementsSaveSettings", {"settings": proposed}, mutation=True)["settings"]

    def checked(self, proposed: dict, connection_status: str) -> dict:
        """What ``save`` would store, every rule checked and each rule's ``effectiveFrom`` set, nothing written: the same checks, run over the settings as read (``settings.Snapshot``)."""
        import time

        from .settings import AnnouncementSettings, Snapshot

        return AnnouncementSettings(Snapshot(self.read()), time.time).checked(proposed, connection_status)

    def manual_pause(self, paused: bool, by: str, reason: str | None = None) -> dict:
        return self._call("announcementsPause", {"paused": paused, **({"reason": reason} if reason else {})}, mutation=True)["settings"]

    def status(self) -> dict:
        return self._call("announcementsXStatus", {})["status"]

    def spent(self, account_id: str, start: Any) -> str | None:
        """What the account spent on X in the cycle that starts on ``start``: the function reads it from the spend ledger, which a person's own client cannot."""
        return self._call("announcementsXSpend", {"accountId": account_id, "cycleStart": start.isoformat()})["spent"]

    def search_opportunities(self, payload: dict) -> dict:
        """One search for any query through the site's ``opportunitiesXSearch``, the same as the console: the function checks the role, the optional Reference and the request id, and keeps the receipt."""
        return self._call("opportunitiesXSearch", payload, mutation=True)

    def save_app(self, client_id: str, client_secret: str) -> dict:
        return self._call("announcementsXSaveApp", {"clientId": client_id, "clientSecret": client_secret}, mutation=True)["status"]

    def linkedin_status(self) -> dict:
        return self._call("announcementsLinkedInStatus", {})["status"]

    def linkedin_save_app(self, client_id: str, client_secret: str) -> dict:
        return self._call("announcementsLinkedInSaveApp", {"clientId": client_id, "clientSecret": client_secret}, mutation=True)["status"]

    def linkedin_set_author(self, author_type: str, author_id: str | None) -> dict:
        return self._call("announcementsLinkedInSetAuthor", {"authorType": author_type, **({"authorId": author_id} if author_id else {})}, mutation=True)["status"]

    def linkedin_set_mode(self, mode: str) -> dict:
        return self._call("announcementsLinkedInSetMode", {"mode": mode}, mutation=True)["status"]

    def linkedin_begin(self, redirect_uri: str) -> dict:
        answer = self._call("announcementsLinkedInBegin", {"redirectUri": redirect_uri}, mutation=True)
        return {"authorizeUrl": answer["authorizeUrl"], "state": answer["state"]}

    def linkedin_complete(self, code: str, state: str, redirect_uri: str) -> dict:
        return self._call("announcementsLinkedInComplete", {"code": code, "state": state, "redirectUri": redirect_uri}, mutation=True)["status"]

    def linkedin_disconnect(self) -> dict:
        return self._call("announcementsLinkedInDisconnect", {}, mutation=True)["status"]


def _lazy_model() -> tuple[Callable[..., dict], Callable[..., dict]]:
    """The model and its judge, made when a draft first needs them: a site with X off, or a Story X does not carry, never builds either."""
    made: dict[str, Any] = {}

    def build() -> None:
        if made:
            return
        from papyrus_content import fact_check
        from papyrus_content.model_defaults import DEFAULT_LLM_MODEL
        from papyrus_content.multi_search_research import openai_llm

        made["llm"] = openai_llm(model=DEFAULT_LLM_MODEL)
        made["judge"] = fact_check.llm_judge(made["llm"], model=DEFAULT_LLM_MODEL)

    def llm(*arguments: Any, **keywords: Any) -> dict:
        build()
        return made["llm"](*arguments, **keywords)

    def judge(*arguments: Any, **keywords: Any) -> dict:
        build()
        return made["judge"](*arguments, **keywords)

    return llm, judge


def x_services(client: Any, environ: Mapping[str, str] | None = None, *, model: bool = False, llm: Any = None, judge: Any = None, guidelines_text: str | None = None,
               functions: Any = None, channel: str = "x") -> "XServices":
    """What the X part of the announcement code reaches outside itself for, over one signed-in client. ``model`` says the model may be called (its client is made when a draft first
    needs it); a spec passes ``llm`` and ``judge``."""
    environment = os.environ if environ is None else environ

    def origin() -> str:
        value = (environment.get(ORIGIN_ENV) or "").strip()
        if not value:
            raise ImageOperationError("service_unavailable", f"Set {ORIGIN_ENV} to the site's public address (for example https://news.example) so announcements can build the Story's link.")
        return value

    from papyrus_content.guidelines import GuidelineStore, resolve_guidelines
    from papyrus_content.guidelines.agent_text import writing_text
    from papyrus_content.guidelines.announcement import announcement_rules, announcement_text
    from papyrus_content.model_defaults import DEFAULT_LLM_MODEL

    from .eligibility import live_address_from, load_story
    from .x_announce import XServices

    guidelines = GuidelineStore(client)

    def guidelines_for(story) -> str:
        if guidelines_text is not None:
            return guidelines_text
        writing = resolve_guidelines(guidelines, "writing", story.section, channel=channel)
        parts = [writing_text(writing["document"])] if writing["found"] else []
        parts.append(announcement_text(announcement_rules(client, guidelines)["document"]))
        return "\n\n".join(part for part in parts if part)

    def guideline_layers(story) -> list[dict]:
        if guidelines_text is not None:
            return []
        writing = resolve_guidelines(guidelines, "writing", story.section)
        return [{key: layer.get(key) for key in ("scope", "itemId", "versionNumber", "contentHash")} for layer in writing["layers"]]

    def learned():
        from . import learned_examples
        from .deliveries import Deliveries
        from .post import LINK

        return learned_examples.load(Deliveries(client), channel=channel, kind="story_published", words_of=lambda text: LINK.sub("", text).strip())

    def said(story):
        from . import previous_said
        settings = functions.read() if channel == "x" else {"accountId": functions.linkedin_status().get("authorUrn")}
        account = str(settings.get("accountId") or "")
        if not account:
            return None
        def concepts_of(lineage):
            return story_hashtags(client, lineage)

        about = {story.lineage_id, *concepts_of(story.lineage_id)}
        return previous_said.read_previous(Deliveries(client), channel=channel, account_id=account, about=about, subject_of=previous_said.subject_reader(client, concepts_of))

    if model and llm is None:
        llm, judge = _lazy_model()
    functions = functions or Functions(client)
    addresses = story_address.from_environment(environment)
    rule_lane_for = None
    if model and llm is None:
        from .copy_edit_gate import CopyEdit, ensure_decision_model_key
        from papyrus_content.editorial_checks import GraphQLEditorialStore

        copy_edit = CopyEdit(GraphQLEditorialStore(tenant_id=getattr(client, "tenant_id", None)), prepare=ensure_decision_model_key)
        rule_lane_for = lambda story: (lambda text: copy_edit.problems_or_held([text], story.section))
    return XServices(settings=functions.read, connection=functions.status, story=lambda lineage: load_story(client, lineage, addresses=addresses, live_address=live_address_from(environment)), site_origin=origin,
                     guidelines_for=guidelines_for, llm=llm, judge=judge, rule_lane_for=rule_lane_for, model=DEFAULT_LLM_MODEL, learned=learned, guideline_layers=guideline_layers,
                     hashtags=lambda lineage: story_hashtags(client, lineage), activity=site_activity(environment, functions.status), said=said)


def linkedin_services(client: Any, environ: Mapping[str, str] | None = None, *, model: bool = False, llm: Any = None, judge: Any = None, guidelines_text: str | None = None,
                      functions: Any = None) -> "XServices":
    """The LinkedIn part of the announce agent: the X part's code under LinkedIn's own mode, connection, pause, post shape and guideline scope. LinkedIn has no budget and no
    hashtag counts, and the site's announcement rules decide which Stories qualify, the same as on X."""
    from dataclasses import replace

    from .linkedin_settings import connection_of, settings_of
    from .post_shape import LINKEDIN_SHAPE

    functions = functions or Functions(client)
    base = x_services(client, environ, model=model, llm=llm, judge=judge, guidelines_text=guidelines_text, functions=functions, channel=LINKEDIN_SHAPE.channel)

    def settings() -> dict:
        return settings_of(functions.read(), functions.linkedin_status())

    def connection() -> dict:
        return connection_of(functions.linkedin_status())

    return replace(base, settings=settings, connection=connection, shape=LINKEDIN_SHAPE, activity=None, hashtags=None)


def build_services(client: Any, environ: Mapping[str, str] | None = None, *, model: bool = False, llm: Any = None, judge: Any = None, guidelines_text: str | None = None,
                   files: Any = None, functions: Any = None, now: Callable[[], Any] | None = None) -> Services:
    functions = functions or Functions(client)
    x = x_services(client, environ, model=model, llm=llm, judge=judge, guidelines_text=guidelines_text, functions=functions)
    return Services(client=client, x=x, control=SpendControl(settings=functions, connection=functions.status, ledger=FunctionLedger(functions), **({"now": now} if now else {})), deliveries=Deliveries(client, files))


def _publication(client: Any) -> str:
    try:
        return hosted_publication(client)["key"]
    except ValueError as error:
        raise ImageOperationError("service_unavailable", str(error)) from error


def _caller_name(caller: Caller) -> str:
    return caller.subject or "papyrus-cli"


from .recheck_budget import BudgetStopped


def dry_run(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    try:
        return Outcome(operations.preview(services, arguments["story"]), _publication(client))
    except ValueError as error:
        raise ImageOperationError("not_found", str(error)) from error
    except BudgetStopped as stopped:
        raise ImageOperationError("constraint_conflict", str(stopped)) from stopped


def pause(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    settings = _refusal(lambda: operations.pause_announcements(services, by=_caller_name(caller), reason=arguments.get("reason")))
    return Outcome({"paused": settings["pause"]["paused"], "pausedBy": settings["pause"]["by"], "pausedAt": settings["pause"]["at"], "pauseReason": settings["pause"]["detail"]},
                   _publication(client))


def resume(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    done = _refusal(lambda: operations.resume_announcements(services, by=_caller_name(caller), reason=arguments.get("reason")))
    return Outcome({"released": done["released"], "paused": done["settings"]["pause"]["paused"], "lastResume": done["settings"]["pause"].get("lastResume")}, _publication(client))


def settings_show(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"settings": services.control.settings.read(), "connection": services.control.connection()}, _publication(client))


def settings_set(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    done = _refusal(lambda: operations.update_settings(services, arguments, by=_caller_name(caller)))
    return Outcome({"settings": done["settings"], "released": done["released"]}, _publication(client))


def settings_check(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"settings": _refusal(lambda: operations.check_settings(services, arguments))}, _publication(client))


def _refusal(action):
    try:
        return action()
    except AnnouncementError as refused:
        raise ImageOperationError("settings_refused", refused.message, details={"code": refused.code}) from refused


def account_status(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome(operations.account_status(services), _publication(client))


def account_connect(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    try:
        base = console_links.resolve_console_url()
    except console_links.ConsoleLinkError as unknown:
        raise ImageOperationError("service_unavailable", str(unknown)) from unknown
    return Outcome(operations.account_connect_link(base), _publication(client))


def account_set_app(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    status = _refusal(lambda: services.control.settings.save_app(arguments["clientId"], arguments["clientSecret"]))
    return Outcome({"status": status, "saved": True}, _publication(client))


def linkedin_status(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"status": _refusal(services.control.settings.linkedin_status)}, _publication(client))


def linkedin_save_app(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    status = _refusal(lambda: services.control.settings.linkedin_save_app(arguments["clientId"], arguments["clientSecret"]))
    return Outcome({"status": status, "saved": True}, _publication(client))


def linkedin_set_author(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"status": _refusal(lambda: services.control.settings.linkedin_set_author(arguments["authorType"], arguments.get("authorId")))}, _publication(client))


def linkedin_set_mode(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"status": _refusal(lambda: services.control.settings.linkedin_set_mode(arguments["mode"]))}, _publication(client))


def linkedin_redirect_address(arguments: dict) -> str:
    from .linkedin_account import CALLBACK_PATH

    if arguments.get("redirectUri"):
        return str(arguments["redirectUri"])
    try:
        return console_links.resolve_console_url().rstrip("/") + CALLBACK_PATH
    except console_links.ConsoleLinkError as unknown:
        raise ImageOperationError("service_unavailable", str(unknown)) from unknown


def linkedin_connect(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    redirect = linkedin_redirect_address(arguments)
    begun = _refusal(lambda: services.control.settings.linkedin_begin(redirect))
    return Outcome({**begun, "redirectUri": redirect}, _publication(client))


def linkedin_complete(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    status = _refusal(lambda: services.control.settings.linkedin_complete(arguments["code"], arguments["state"], arguments["redirectUri"]))
    return Outcome({"status": status}, _publication(client))


def linkedin_disconnect(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"status": _refusal(services.control.settings.linkedin_disconnect)}, _publication(client))


def hashtags_of(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"lineageId": arguments["story"], "hashtags": story_hashtags(client, arguments["story"])}, _publication(client))


def opportunities_search(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    import re
    from uuid import uuid4

    functions = services.control.settings
    try:
        answer = functions.search_opportunities({"query": arguments["query"], "maxResults": 10, "requestId": arguments.get("requestId") or str(uuid4()),
                                                 **({"referenceId": arguments["reference"]} if arguments.get("reference") else {})})
    except AnnouncementError as refused:
        raise ImageOperationError("search_refused", refused.message, details={"code": refused.code}) from refused
    query = arguments["query"].strip()
    page = (answer.get("capture") or {}).get(query) or {}
    posts = [{"id": post["id"], "url": f"https://x.com/i/web/status/{post['id']}", "text": post["text"],
              **({"conversationId": post["conversation_id"]} if post.get("conversation_id") else {}), **({"createdAt": post["created_at"]} if post.get("created_at") else {}),
              "links": [link for row in (post.get("entities") or {}).get("urls", []) for link in (row.get("unwound_url") or row.get("expanded_url"),) if link]}
             for post in page.get("data", []) if re.fullmatch(r"[0-9]{1,20}", str(post.get("id"))) and isinstance(post.get("text"), str)]
    return Outcome({"runId": answer["runId"], "query": query, **({"reference": arguments["reference"]} if arguments.get("reference") else {}), "posts": posts, "moreAvailable": (page.get("meta") or {}).get("more_available") is True,
                    "receipt": {key: answer["receipt"][key] for key in ("publicPosts", "postsReturnedByX", "usersReturnedByX", "reservedUsd", "reservedThisCycleUsd", "estimatedUsd")}},
                   _publication(client))


def blocked(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    return Outcome({"blocked": operations.blocked_stories(services)}, _publication(client))


def retry(client, arguments: dict, caller: Caller, services: Services) -> Outcome:
    from .records import RecordError

    try:
        row = operations.retry_delivery(services, arguments["delivery"], by=_caller_name(caller))
    except RecordError as refused:
        raise ImageOperationError("constraint_conflict", str(refused)) from refused
    except ValueError as missing:
        raise ImageOperationError("not_found", str(missing)) from missing
    return Outcome({"id": row["id"], "state": row["state"]}, _publication(client))


#: operation name -> (function, whether it drafts with a model)
ANNOUNCEMENT_HANDLERS: dict[str, tuple[Callable[..., Outcome], bool]] = {
    "announcements_dry_run": (dry_run, True), "announcements_pause": (pause, False), "announcements_resume": (resume, False),
    "announcements_settings_show": (settings_show, False), "announcements_settings_set": (settings_set, False), "announcements_settings_check": (settings_check, False), "announcements_account_status": (account_status, False),
    "announcements_account_connect": (account_connect, False), "announcements_account_set_app": (account_set_app, False),
    "announcements_linkedin_status": (linkedin_status, False), "announcements_linkedin_save_app": (linkedin_save_app, False), "announcements_linkedin_set_author": (linkedin_set_author, False), "announcements_linkedin_set_mode": (linkedin_set_mode, False),
    "announcements_linkedin_connect": (linkedin_connect, False), "announcements_linkedin_complete": (linkedin_complete, False), "announcements_linkedin_disconnect": (linkedin_disconnect, False), "announcements_hashtags": (hashtags_of, False), "announcements_blocked": (blocked, False), "announcements_opportunities_search": (opportunities_search, False), "announcements_retry": (retry, False),
}


def signed_in_handlers(client_factory: Callable[[], Any] | None = None, environ: Mapping[str, str] | None = None, *, llm: Any = None, judge: Any = None, guidelines_text: str | None = None,
                       files: Any = None, functions: Any = None, now: Callable[[], Any] | None = None, door: bool | None = None) -> dict[str, Handler]:
    def factory():
        if client_factory is not None:
            return client_factory()
        from papyrus_content.graphql_authoring import create_authoring_client

        return create_authoring_client()[0]

    def wrap(name: str, function, drafts: bool):
        def handler(arguments: dict, caller: Caller) -> Outcome:
            from .review_handlers import through_read_door, through_write_door, uses_read_door, uses_write_door

            client = factory()
            if uses_read_door(name, client_factory, door):   # the draft post needs the site's own address, URL settings and model key: the site's function builds it
                return through_read_door(name, arguments, caller, client)
            if uses_write_door(name, client_factory, door):   # a Delivery is the pipeline's record: a person's retry is written by the announcements write door
                return through_write_door(name, arguments, caller, client)
            services = build_services(client, environ, model=drafts, llm=llm, judge=judge, guidelines_text=guidelines_text, files=files, functions=functions, now=now)
            if drafts and llm is None and judge is None:   # a stand-in model makes no paid call
                from .counted_model_calls import CountedModelCalls
                from .recheck_budget import budget_from_environment

                services = CountedModelCalls(budget_from_environment(client, environ if environ is not None else os.environ), f"announcement-draft:{name}").services(services)
            if uses_write_door("announcements_resume_deliveries", client_factory, door):   # putting Deliveries back after a pause or a bigger budget writes them: through the door
                services.resume_through = lambda ids, by, at: through_write_door("announcements_resume_deliveries", {"deliveries": ids, "now": at}, caller, client).result["resumed"]
            return function(client, arguments, caller, services)
        return handler

    return {name: wrap(name, function, drafts) for name, (function, drafts) in ANNOUNCEMENT_HANDLERS.items()}
