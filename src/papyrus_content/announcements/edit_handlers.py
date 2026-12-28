"""The editing-window operations on the signed-in lane (PPY-e8ec54): save a Delivery's words as the next version, keep and choose candidates, change or unpin a pinned block, read
the versions, and unlock.

They are rows of the one operation table (``announcements_draft``, ``announcements_candidate_choose``, ``announcements_pinned_change``, ``announcements_versions``,
``announcements_unlock``), so the newsroom, the command line and the MCP tools call them the same way, and the one gate decides what an agent may do: drafting from the ``draft`` rung,
and a person only for unlocking and for a pinned block. A person's save is the person's (owner ``human``, pinned); an agent's is a redraft laid over the pinned blocks.

These handlers write Delivery rows and read words files, so they need no X settings and no site origin, and the module is imported by the call, not by the operation table. Behind the
announcements write door they hold the site's follow-up timers (``timers``, ``delivery_timers.DeliveryTimers``): an unlock names new lock and release times, and the Delivery's timer
follows them, so the scheduled send goes at the new time (PPY-e2829f).
"""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, Callable

from papyrus_content.editorial_context import hosted_publication
from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome
from papyrus_content import story_address
from .corrections import CannotCheck
from .recheck_budget import BudgetStopped

if TYPE_CHECKING:
    from papyrus_content.agent_policy import AgentPolicyStore


def _publication(client: Any) -> str:
    try:
        return hosted_publication(client)["key"]
    except ValueError as error:
        raise ImageOperationError("service_unavailable", str(error)) from error


def _by(caller: Caller) -> str:
    return caller.subject or "papyrus-cli"


def _acting(caller: Caller, arguments: dict, refusal: str) -> str:
    """Who an X thread's start or schedule is recorded as: the signed-in person, and for an agent acting for them ``{person} via cli ({agent})``, the way ``stories set-rating --agent`` records
    a rating. Refused (``not_authorized``) when nobody is signed in."""
    if not caller.subject:
        raise ImageOperationError("not_authorized", refusal)
    if caller.kind != "agent":
        return caller.subject
    return f"{caller.subject} via cli ({str(arguments.get('agent') or '').strip() or 'an agent'})"


def _owner(caller: Caller) -> str:
    from .delivery_text import HUMAN, MACHINE

    return HUMAN if caller.kind == "person" else MACHINE


def _refused(error: Exception) -> ImageOperationError:
    """A refusal of the records in the operation table's words: the code a caller can act on, the plain sentence, and what it needs to read again."""
    from .delivery_versions import Locked, NoSuchBlock, NoSuchCandidate, StaleVersion
    from .thread import ThreadRefused

    if isinstance(error, StaleVersion):
        return ImageOperationError("stale_version", str(error), details={"head": error.head, "replacedBy": error.replaced_by})
    if isinstance(error, Locked):
        return ImageOperationError("locked", str(error))
    if isinstance(error, ThreadRefused):
        return ImageOperationError("constraint_conflict", str(error), details={"problems": list(error.problems)})   # each problem on its own, so a console can show it beside its post
    if isinstance(error, (NoSuchBlock, NoSuchCandidate)):
        return ImageOperationError("not_found", str(error))
    return ImageOperationError("constraint_conflict", str(error))


def _delivery(deliveries: Any, arguments: dict) -> dict[str, Any]:
    row = deliveries.get(arguments["delivery"])
    if row is None:
        raise ImageOperationError("not_found", f"No Delivery {arguments['delivery']!r} on this site.")
    return row


def _result(row: dict[str, Any], status: str, entry: dict[str, Any] | None = None, reason: str | None = None, candidate: str | None = None) -> dict[str, Any]:
    """The Delivery after a save, in the table's words: the newest version, what it replaced, the approved, locked and preferred versions, and each block's owner and pin."""
    from . import delivery_text as dt

    shown = entry or dt.head_entry(row)
    return {"id": row["id"], "status": status, "version": int(row["version"]), "replaces": entry.get("replaces") if entry else None,
            "approvedVersion": row.get("approvedVersion"), "lockedVersion": row.get("lockedVersion"), "preferredVersion": row.get("preferredVersion"),
            **({"reason": reason} if reason else {}), **({"candidate": candidate} if candidate else {}),
            "blocks": [{"owner": block["owner"], "pinned": bool(block["pinned"])} for block in dt.json_list(shown.get("blocks"))] if shown else []}


def draft(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, timers: Any = None, rechecker: Any = None) -> Outcome:
    from .deliveries import Deliveries
    from .delivery_text import KEEP
    from .delivery_versions import Versions
    from .records import RecordError

    deliveries = Deliveries(client, files, timers)
    row = _delivery(deliveries, arguments)
    versions, owner, by = Versions(deliveries), _owner(caller), _by(caller)
    text, image = arguments.get("text"), arguments.get("imageKey")
    try:
        if arguments.get("candidate"):
            written, candidate = versions.add_candidate(row["id"], text=text, image_key=image, by=by, owner=owner, now=now)
            return Outcome(_result(written, "candidate", candidate=candidate["id"]), _publication(client))
        if arguments.get("replaces") is None:
            raise ImageOperationError("invalid_input", "A save names the version it replaces (replaces): read the versions first.", details={"path": "replaces"})
        if text is None and (image is None or owner == "machine"):
            raise ImageOperationError("invalid_input", "Give the words to save (text)." if owner == "machine" else "Give the words (text) or the picture (imageKey) to save.", details={"path": "text"})
        if owner == "machine":
            saved = versions.redraft(row["id"], replaces=int(arguments["replaces"]), text=text, by=by, now=now)
        else:
            saved = versions.save(row["id"], replaces=int(arguments["replaces"]), text=text, image_key=image if image is not None else KEEP, by=by, owner=owner, now=now)
    except RecordError as refused:
        raise _refused(refused) from refused
    result = _result(saved.row, saved.status, saved.entry, saved.reason)
    if rechecker is not None and owner != "machine" and saved.status == "saved" and text is not None and saved.row.get("channel") == "x":
        try:
            checked = rechecker(saved.row, versions.text(saved.row) or text, by=by)
        except (BudgetStopped, CannotCheck, RecordError) as stopped:
            result.update({"checks": {"version": int(saved.row["version"]), "passed": None, "stopped": str(stopped)}})
            return Outcome(result, _publication(client))
        except Exception as error:   # the words are already saved: a check that could not run must not make the save look failed, or a retry would save them twice
            result.update({"checks": {"version": int(saved.row["version"]), "passed": None, "stopped": f"The check could not run ({type(error).__name__}: {error}). The words are saved; run announcements recheck to check them."}})
            return Outcome(result, _publication(client))
        result.update({"checks": {"version": checked.version, "passed": not checked.problems, "problems": checked.problems, "unblocked": checked.unblocked}})
    return Outcome(result, _publication(client))


def candidate_choose(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, timers: Any = None) -> Outcome:
    from .deliveries import Deliveries
    from .delivery_versions import Versions
    from .records import RecordError

    deliveries = Deliveries(client, files, timers)
    row = _delivery(deliveries, arguments)
    try:
        saved = Versions(deliveries).choose_candidate(row["id"], arguments["candidate"], replaces=int(arguments["replaces"]), by=_by(caller), owner=_owner(caller), now=now)
    except RecordError as refused:
        raise _refused(refused) from refused
    return Outcome(_result(saved.row, saved.status, saved.entry, saved.reason), _publication(client))


def pinned_change(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, timers: Any = None) -> Outcome:
    from .deliveries import Deliveries
    from .delivery_versions import Versions
    from .records import RecordError

    deliveries = Deliveries(client, files, timers)
    row = _delivery(deliveries, arguments)
    try:
        saved = Versions(deliveries).change_pinned(row["id"], replaces=int(arguments["replaces"]), block=int(arguments["block"]), by=_by(caller), text=arguments.get("text"),
                                                   unpin=bool(arguments.get("unpin")), now=now)
    except RecordError as refused:
        raise _refused(refused) from refused
    return Outcome(_result(saved.row, saved.status, saved.entry, saved.reason), _publication(client))


def versions_show(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None) -> Outcome:
    from . import thread
    from .deliveries import Deliveries
    from .delivery_versions import Versions
    from .records import RecordError

    deliveries = Deliveries(client, files)
    row = _delivery(deliveries, arguments)
    versions = Versions(deliveries)
    listing = versions.listing(row)
    listing.update(channel=row.get("channel"), state=row.get("state"), releaseAt=row.get("releaseAt"), lockAt=row.get("lockAt"),
                   thread=row.get("channel") == "x" and thread.is_thread(row))   # what the editor needs to choose its form and its schedule control (PPY-151d6e)
    try:
        if arguments.get("version") is not None:
            listing["text"] = versions.text_of_version(row, int(arguments["version"]))
        elif arguments.get("candidate"):
            text = versions.text_of_candidate(row, arguments["candidate"])
            if text is not None:
                listing["text"] = text
    except RecordError as refused:
        raise _refused(refused) from refused
    return Outcome(listing, _publication(client))


def preview(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, rules: Any = None, *,
            settings: Callable | None = None, stories: Callable | None = None, environ: Any = None) -> Outcome:
    """A Delivery's words (or words not yet saved) as the channel shows them, with the checks that apply. Reads only: nothing is saved, sent or spent.

    ``rules(client, section, language, channel)`` reads the writing guidelines resolved for the channel; the site's own guideline store when None. A thread is shown post by post
    (``thread``: each numbered N/M with its weight, picture and checks, then the checks of the whole and what it would cost at the site's current prices, PPY-6e1170). ``posts`` previews a
    thread the console is still editing, its pictures and order as given (PPY-151d6e); ``text`` keeps the structure of the saved version."""
    from . import channel_preview, link_reads, thread
    from .delivery_text import versions_of
    from .deliveries import Deliveries
    from .delivery_versions import Versions
    from .records import RecordError

    deliveries = Deliveries(client, files)
    row = _delivery(deliveries, arguments)
    text = arguments.get("text")
    if arguments.get("posts") is not None:
        if text is not None:
            raise ImageOperationError("invalid_input", "Give the words (text) or the posts of an unsaved thread (posts), not both.", details={"path": "posts"})
        try:
            text = thread.join_posts([post.text for post in thread.posts_as_given(arguments["posts"])])
        except RecordError as refused:
            raise _refused(refused) from refused
    try:
        if text is None and arguments.get("version") is None and not versions_of(row):
            text = ""   # a draft with no words yet: there is nothing to show, and it is said below
        elif text is None:
            text = Versions(deliveries).text_of_version(row, int(arguments["version"] if arguments.get("version") is not None else row["version"]))
    except RecordError as refused:
        raise _refused(refused) from refused
    if not text or not str(text).strip():
        raise ImageOperationError("invalid_input", "There are no words to show yet: give the words (text) or name a version that has some.", details={"path": "text"})
    section = None
    for link in link_reads.stories_of_announcement(client, row["announcementId"]):
        item = client.get_record("Item", link["objectId"]) if link.get("objectId") else None
        section = (item or {}).get("section") or None
        break   # a Delivery is about one Story, or about the several of an issue, whose publication-level rules are the same
    resolved = (rules or channel_preview.resolve_rules)(client, section, arguments.get("language"), row["channel"])
    answer = channel_preview.preview(row["channel"], str(text), resolved["document"], language=arguments.get("language"))
    if row["channel"] == "x" and thread.is_thread(row):
        shown = _thread_preview(client, row, Versions(deliveries), arguments, int(arguments["version"]) if arguments.get("version") is not None else int(row["version"]), settings, stories,
                                environ)
        if shown is not None:
            answer["thread"] = shown
            answer["passed"] = bool(answer["passed"] and shown["passed"])
    if row["channel"] == "email":
        issue = _issue_preview(client, row, str(text), arguments.get("emailSettings"))
        if issue is not None:
            answer["rendering"] = {**answer["rendering"], **issue, "words": f"Subject: {issue['subject']}. Preview: {issue['preview']}"}
    answer.update(id=row["id"], version=int(arguments["version"]) if arguments.get("version") is not None else int(row["version"]), saved=arguments.get("text") is None and arguments.get("posts") is None,
                  guidelines=[{key: layer.get(key) for key in ("scope", "itemId", "versionNumber", "contentHash")} for layer in resolved["layers"]])
    return Outcome(answer, _publication(client))


PLACEHOLDER_POSTAL_ADDRESS = "The postal address is added from the site's settings when the issue is sent."


def _issue_preview(client: Any, row: dict[str, Any], words: str, given: Any) -> dict[str, Any] | None:
    """The whole message of an issue of a roundup list, as the site would send it (PPY-2f14ef): the subject, the intro, the entries, the HTML and the plain text. None for any
    other email. The site's own look (its name, address and email theme) is not held by the site's data function, so the caller gives it as ``emailSettings``; an issue is refused without it
    rather than shown in a look it would not have. The reader's manage and unsubscribe links are placeholders: each reader's own are made when the issue is sent."""
    from papyrus_content.agent_definitions.cli import list_settings_store_for_site
    from papyrus_content.email_render import theme_from_config
    from papyrus_content.list_cadence import roundup_email

    tenant = getattr(client, "tenant_id", None)
    if not tenant:
        return None
    lists = list_settings_store_for_site(client).read(str(tenant)).document["lists"]
    if not roundup_email.roundup_lists(lists, row.get("audience") or ()):
        return None
    if not isinstance(given, dict) or not str(given.get("siteName") or "").strip() or not str(given.get("siteUrl") or "").strip() or not isinstance(given.get("theme"), dict):
        raise ImageOperationError("invalid_input", "This Delivery is an issue of a roundup list: its subject, theme and footer come from the site's email look. Give emailSettings with siteName, siteUrl, "
                                  "theme (accent, text and background, as the notifications settings hold them) and, optionally, postalAddress.", details={"path": "emailSettings"})
    site_name, site_url = " ".join(str(given["siteName"]).split()), str(given["siteUrl"]).strip().rstrip("/") + "/"
    try:
        facts = roundup_email.roundup_facts(row, words, lists, site_name, site_url)
        theme = theme_from_config(given["theme"], site_name)
        mail = roundup_email.render(facts, theme=theme, site_name=site_name, site_url=site_url, manage_url="#manage-your-subscription", unsubscribe_url="#unsubscribe",
                                    postal_address=str(given.get("postalAddress") or "").strip() or PLACEHOLDER_POSTAL_ADDRESS)
    except (roundup_email.RoundupError, ValueError) as refused:
        raise ImageOperationError("invalid_input", str(refused)) from refused
    shown = facts["roundup"]
    return {"subject": mail.subject, "preview": shown["intro"], "intro": shown["intro"], "entries": shown["entries"], "html": mail.html, "plainText": mail.text, "listName": shown["listName"]}


# --- a thread as posts (PPY-6e1170) -------------------------------------------------------------------------------------------------------------


def _story_of(client: Any, row: dict[str, Any], stories: Callable[[Any, str], Any] | None = None, environ: Any = None) -> Any:
    """The one Story a Delivery is about, as the live site shows it: its published illustrations are what a thread's pictures are chosen from. Its address is named from the
    site's URL settings in ``environ`` (this function's environment when None)."""
    import os

    from . import link_reads

    lineages = sorted({str(link["objectLineageId"]) for link in link_reads.stories_of_announcement(client, row["announcementId"]) if link.get("objectLineageId")})
    if len(lineages) != 1:
        raise ImageOperationError("constraint_conflict", f"{row['id']} is about {len(lineages)} Stories; a thread is about one, so its pictures cannot be chosen.")
    if stories is not None:
        return stories(client, lineages[0])
    from .eligibility import live_address_from, load_story

    environment = os.environ if environ is None else environ
    return load_story(client, lineages[0], addresses=story_address.from_environment(environment), live_address=live_address_from(environment))


def _story_link(story: Any, origin: str) -> str:
    """The link a thread carries: the Story's public address with the announcement's tags. The address is the one the projector gives the Story's page, worked out from the
    site's URL settings (``StoryFacts.path``, PPY-8086a8), the same before and after the Story publishes, and the address the send-time link guard checks against the sitemap
    (``link_guard.verify_delivery``). When the address is not known nothing is saved; it is never rebuilt from the section and the slug."""
    from .post import tagged_link

    if not story.path:
        raise ImageOperationError("service_unavailable", f"The thread's link cannot be made for {story.lineage_id}: {story.no_path}. Nothing was saved.")
    return tagged_link(origin + story.path)


def _site_origin(environment: Any, carried: str | None = None) -> str:
    """The site's public origin: this function's ``SITE_ORIGIN`` where it is set (the write door), else the origin of the link the thread already carries (a read on the command line,
    which knows the newsroom, not the public site). Empty when neither is known."""
    from urllib.parse import urlsplit

    origin = str((environment or {}).get("SITE_ORIGIN") or "").strip().rstrip("/")
    if origin:
        return origin
    parts = urlsplit(carried or "")
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme in ("http", "https") and parts.netloc else ""


def _thread_link(story: Any, carried: str | None, environ: Any = None) -> str | None:
    """The link a saved, shown or previewed thread must carry: the Story's own (``_story_link``) on the site's origin; the link it carries when the origin or the Story's address is
    not known where this runs (a read on the command line, which has neither the site's origin nor its URL settings). The send-time link guard checks it before anything goes."""
    import os

    origin = _site_origin(os.environ if environ is None else environ, carried)
    return _story_link(story, origin) if origin and story.path else carried


def _settings_of(client: Any, settings: Callable[[Any], dict[str, Any]] | None = None) -> dict[str, Any]:
    """The site's announcement settings (prices, post spacing), read through the site's announcements function as every announcement operation reads them."""
    if settings is not None:
        return settings(client)
    from .handlers import Functions

    return Functions(client).read()


def thread_show(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, *, stories: Callable | None = None,
                environ: Any = None) -> Outcome:
    """A thread Delivery's posts as a document to edit: each post's words, kind and picture, the Story's link (its published canonical URL, which the last post must carry, whatever
    an older version carries) and the illustrations a post may carry (its cover and its figures). Reads only."""
    from . import thread
    from .deliveries import Deliveries
    from .delivery_versions import Versions
    from .records import RecordError

    deliveries = Deliveries(client, files)
    row = _delivery(deliveries, arguments)
    number = int(arguments["version"]) if arguments.get("version") is not None else int(row["version"])
    try:
        posts = Versions(deliveries).thread_posts(row, number)
    except RecordError as refused:
        raise _refused(refused) from refused
    story = _story_of(client, row, stories, environ)
    available = thread.story_illustrations(story)
    document = thread.document_of(row["id"], number, posts, available, link=_thread_link(story, thread.canonical_link(posts), environ))
    return Outcome({"id": row["id"], "version": number, "headVersion": int(row["version"]), "link": document["link"], "posts": document["posts"],
                    "illustrations": document["illustrations"], "yaml": thread.document_yaml(document)}, _publication(client))


#: What a thread of a published Story that is not ready says (PPY-e05b8a).
WAITS_FOR_SAVE = "It waits for its first complete save: two or more posts that pass every check"


def _publication_policy(client: Any, environ: Any = None) -> Any:
    """The site's agent policy, read the way the announce agent's run reads it (``PolicyGate.for_site``): the site store in this function's ``PAPYRUS_SITE_BUCKET`` for its
    ``PAPYRUS_TENANT_ID``, found through the site's own API. Raises ``ImageOperationError`` when this function was not told where the policy is."""
    import os

    environment = os.environ if environ is None else environ
    bucket, tenant = str(environment.get("PAPYRUS_SITE_BUCKET") or "").strip(), str(environment.get("PAPYRUS_TENANT_ID") or "").strip()
    if not bucket or not tenant:
        raise ImageOperationError("service_unavailable", "The publication's review cannot be read here (this function has no PAPYRUS_SITE_BUCKET or PAPYRUS_TENANT_ID)")
    import boto3

    from papyrus_content.agent_policy import AgentPolicyStore as Store
    from papyrus_content.agent_policy.run_gate import SiteCatalogue
    from papyrus_content.site_store import SiteStore

    return Store(SiteStore(boto3.client("s3"), bucket, SiteCatalogue(client))).read(tenant)


def _release_published_thread(client: Any, deliveries: Any, row: dict[str, Any], story: Any, *, by: str, now: str | None,
                              policy_of: Callable[[Any], Any] | None, environ: Any) -> tuple[dict[str, Any], str | None]:
    """A person's thread of a Story that is already published goes out when it is complete, as publish makes a thread written before it ready (``story_thread.release``):
    ready under the publication's review, read from the site's policy now, at the time ``schedule`` gave it (PPY-e05b8a). A thread that is not complete stays a draft and
    says why. Returns the Delivery and, when it is not made ready, why in words."""
    from . import story_thread
    from .review_policy import choose

    if not (story.published and story_thread.is_hand_written(row) and row.get("state") == "drafted"):
        return row, None
    try:
        state = policy_of(client) if policy_of is not None else _publication_policy(client, environ)
    except ImageOperationError as unreadable:
        return row, f"{unreadable.message}, so it was saved as a draft and is not ready yet"
    ready, why = story_thread.release(deliveries, row, choice=choose(state, channel=story_thread.CHANNEL, kind=story_thread.STORY_PUBLISHED), text=deliveries.text(row) or "", by=by, now=now)
    return ready, (f"{WAITS_FOR_SAVE} ({why})" if why else None)


def thread_save(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, timers: Any = None, *,
                stories: Callable | None = None, environ: Any = None, policy_of: Callable[[Any], Any] | None = None) -> Outcome:
    """Save the whole thread as the next version: the posts as given, refused with every problem in words (and nothing saved) when the thread that would be saved breaks a rule. The link
    the last post must carry is the Story's published canonical URL (``_story_link``), so a thread started with a wrong one is corrected by saving the right one. A person's save is
    theirs and pinned; an agent's (recorded as ``{person} via cli (NAME)``) replaces what it or threads create wrote and keeps what a person pinned. A thread draft whose Story is already
    published is ready once it meets every rule, under the publication's review read from the site's policy (``policy_of`` for a spec), at the time it was scheduled for, so
    nothing waits for the Story to publish again (PPY-e05b8a)."""
    from dataclasses import replace

    from . import delivery_text as dt
    from . import story_thread, thread
    from .deliveries import Deliveries
    from .delivery_versions import Versions
    from .records import RecordError

    deliveries = Deliveries(client, files, timers)
    row = _delivery(deliveries, arguments)
    if arguments.get("replaces") is None:
        raise ImageOperationError("invalid_input", "A save names the version it replaces (replaces): read the thread first (threads show).", details={"path": "replaces"})
    by = _acting(caller, arguments, "A thread is saved for a signed-in person: nobody is signed in, so nothing was saved.") if caller.kind == "agent" else _by(caller)
    story = _story_of(client, row, stories, environ)
    available = thread.story_illustrations(story)
    versions = Versions(deliveries)
    try:
        carried = thread.canonical_link(versions.thread_posts(row))
        saved = versions.save_thread(row["id"], replaces=int(arguments["replaces"]), posts=arguments.get("posts"), available=available, by=by, owner=_owner(caller), now=now,
                                     link=_thread_link(story, carried, environ))
        waits = None
        if saved.saved:
            ready, waits = _release_published_thread(client, deliveries, saved.row, story, by=by, now=now, policy_of=policy_of, environ=environ)
            saved = replace(saved, row=ready)
    except RecordError as refused:
        raise _refused(refused) from refused
    result = _result(saved.row, saved.status, saved.entry, saved.reason)
    result["state"] = saved.row.get("state")
    if waits:
        result["waits"] = waits
    head = dt.head_entry(saved.row)
    result["posts"] = len((head or {}).get(thread.POSTS) or [])
    return Outcome(result, _publication(client))


def _account_of(client: Any, account: Callable[[Any], str | None] | None = None) -> str | None:
    """The connected X account's id, as the site's announcements function reports its connection."""
    if account is not None:
        return account(client)
    from .handlers import Functions

    return (Functions(client).status() or {}).get("accountId")


def thread_start(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, timers: Any = None, *,
                 stories: Callable | None = None, account: Callable[[Any], str | None] | None = None, environ: Any = None,
                 policy_of: Callable[[Any], Any] | None = None) -> Outcome:
    """A person, or an agent acting for the signed-in person, writes the Story's X thread before the Story publishes (PPY-0459bb): the Story's X Delivery as a draft, made by the person (recorded as ``{person} via cli (agent)`` for an agent), on the Story's one Announcement. With no ``posts`` it
    starts empty (the one post that carries the Story's link, for the posts to be written before it); with ``posts`` they are saved as given, refused with every problem in words. Review still decides whether it goes out.

    An automatic single post that has not gone is replaced by it, and a Story already announced on X, or whose announcement was stopped, is refused in words (``story_thread``). The link is the
    Story's published canonical URL on this site's origin (``_story_link``). The posts are recorded as the caller's: a person's are theirs and pinned, an agent's are the agent's, and the one
    post started with no posts given (the link alone) is nobody's pin, so the agent that writes the thread replaces it (PPY-002ba6)."""
    import os

    from . import story_thread, thread
    from .decisions import Announcements
    from .deliveries import Deliveries
    from .eligibility import live_address_from, load_story
    from .link_reads import StoryRef
    from .records import RecordError

    acting = _acting(caller, arguments, "A thread is started for a signed-in person: nobody is signed in, so nothing was saved.")
    lineage = str(arguments["story"])
    environment = os.environ if environ is None else environ
    try:
        story = stories(client, lineage) if stories is not None else load_story(client, lineage, addresses=story_address.from_environment(environment), live_address=live_address_from(environment))
    except (KeyError, ValueError, IndexError) as unknown:
        raise ImageOperationError("not_found", f"No Story {lineage!r} on this site.") from unknown
    if story.retired:
        raise ImageOperationError("constraint_conflict", f"{lineage} is retired, so nothing is announced about it. Nothing was saved.")
    origin = str(environment.get("SITE_ORIGIN") or "").strip().rstrip("/")
    if not origin:
        raise ImageOperationError("service_unavailable", "This site's public address is not known here, so the Story's link cannot be made. Nothing was saved.")
    account_id = _account_of(client, account)
    if not account_id:
        raise ImageOperationError("constraint_conflict", "No X account is connected to this site, so there is no account to post from. Nothing was saved.")
    link = _story_link(story, origin)
    available = thread.story_illustrations(story)
    try:
        posts = None if arguments.get("posts") is None else thread.validate(thread.parse_posts(arguments["posts"], available), link=link, available=available)
        deliveries = Deliveries(client, files, timers)
        started = story_thread.start(Announcements(client, deliveries), StoryRef(lineage, story.item_id, story.version_number), link=link, posts=posts, account_id=str(account_id),
                                     by=acting, now=now, published=story.published, owner=_owner(caller))
        row = started.row
        waits = None
        if story.published:
            # A Story already published has no publish left to release the thread: it is released when it is complete, now or at its first complete save (PPY-e05b8a).
            row, waits = (_release_published_thread(client, deliveries, row, story, by=acting, now=now, policy_of=policy_of, environ=environ) if posts is not None
                          else (row, WAITS_FOR_SAVE))
    except RecordError as refused:
        raise _refused(refused) from refused
    replaced = f"; it replaces the single post {started.replaced}, which can no longer send" if started.replaced else ""
    if row["state"] == "ready":
        when = f"It goes out at {row['releaseAt']}."
    elif story.published:
        when = (waits or WAITS_FOR_SAVE) + "."
    else:
        when = "It goes out when the Story publishes."
    return Outcome({"id": row["id"], "announcement": row["announcementId"], "version": int(row["version"]), "state": row["state"], "link": link, "replaced": started.replaced,
                    "releaseAt": row.get("releaseAt"), **({"waits": waits} if waits and row["state"] != "ready" else {}),
                    "words": f"The X thread for {lineage} is {'ready' if row['state'] == 'ready' else 'a draft'}. Delivery id: {row['id']}{replaced}. {when}"}, _publication(client))


def _thread_preview(client: Any, row: dict[str, Any], versions: Any, arguments: dict, number: int, settings: Callable | None, stories: Callable | None,
                    environ: Any = None) -> dict[str, Any] | None:
    """The thread as X will show it: each post numbered N/M with its weight, picture and checks, the checks of the whole, and what it would cost. None when the words are not a thread."""
    from . import thread
    from .post import MAXIMUM_WEIGHT, too_long_by, weighted_length
    from .records import RecordError

    try:
        if arguments.get("posts") is not None:
            posts = thread.posts_as_given(arguments["posts"])
        elif arguments.get("text") is not None:
            head = versions.thread_posts(row, int(row["version"]))
            posts = thread.with_words(thread.structure_of(head), str(arguments["text"]), row["id"])
        else:
            posts = versions.thread_posts(row, number)
    except (RecordError, thread.ThreadMismatch):
        return None
    story = _story_of(client, row, stories, environ)
    available = thread.story_illustrations(story)
    link = _thread_link(story, thread.canonical_link(versions.thread_posts(row, int(row["version"]))), environ)
    found = thread.analyze(posts, link=link, available=available)
    shown = []
    for index, post in enumerate(posts):
        problems = found["posts"][index]
        checks = [{"name": name, "passed": not problems[name], "problems": problems[name]} for name in ("length", "words", "picture")]
        shown.append({"number": index + 1, "of": len(posts), "label": f"{index + 1}/{len(posts)}", "kind": post.kind, "text": post.text, "weight": weighted_length(post.text), "limit": MAXIMUM_WEIGHT,
                      "over": too_long_by(post.text), "picture": dict(post.picture) if post.picture else None, "checks": checks, "passed": all(check["passed"] for check in checks)})
    whole = [{"name": name, "passed": not found["thread"][name], "problems": found["thread"][name]} for name in ("count", "link", "duplicates", "alt")]
    try:
        prices = _settings_of(client, settings).get("prices") or {}
        estimate = thread.estimate(posts, prices)
    except Exception as unreadable:   # a read of the settings that fails is said, never guessed at
        estimate = {"posts": len(posts), "uploads": sum(1 for post in posts if post.picture), "total": None, "missing": [], "pricesAsOf": None, "unavailable": f"the site's prices could not be read ({unreadable})"}
    return {"posts": shown, "checks": whole, "estimate": estimate, "estimateWords": thread.estimate_words(estimate), "link": link, "words": f"A thread of {len(posts)} posts, each at most {MAXIMUM_WEIGHT}",
            "passed": all(entry["passed"] for entry in shown) and all(check["passed"] for check in whole)}


def _moment(at: str, zone: str | None) -> Any:
    """The UTC instant a typed time means: a time with an offset (or Z) is that instant; a wall-clock time is read in the named zone, and with no zone it is refused (the announcement code has
    no publication zone of its own, so a local time is never read as another zone)."""
    from datetime import datetime

    from papyrus_content.story_schedule import ScheduleError, resolve_instant

    typed = (at or "").strip()
    try:
        parsed = datetime.fromisoformat(typed.replace("Z", "+00:00")) if typed else None
    except ValueError:
        parsed = None
    if parsed is not None and parsed.tzinfo is None and not zone:
        raise ImageOperationError("invalid_input", f"{typed!r} has no offset or zone, so it is not clear which hour it means: add an offset (2026-12-14T09:00-05:00) or name a zone (--zone America/New_York).", details={"path": "at"})
    try:
        return resolve_instant(typed, zone or "UTC")
    except ScheduleError as refused:
        raise ImageOperationError("invalid_input", refused.message, details={"path": "at"}) from refused


def schedule(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, timers: Any = None, *,
             settings: Callable | None = None) -> Outcome:
    """Move a Delivery's release to a time (PPY-6e1170), for the signed-in person or an agent acting for them; whether it then goes out is the publication's review. Refused for a time that has passed and for a Delivery that has gone or is going out. The
    post spacing of the account is read and a post within it of this one is named in words (the move is still made: the owner's spacing holds the later post back when it goes). The
    lock time keeps its distance from the release (an edit window's lead) and the Delivery's timer follows (``Deliveries.move_release``). A newsletter issue blocked only for lateness is ready again, because a new time is the answer to that block; any other block stays."""
    from . import settings as announcement_settings
    from .deliveries import Deliveries
    from .delivery_versions import EDITABLE_STATES
    from .records import BLOCKED, RecordError, now_iso, open_attempt_of, utc
    from papyrus_content.list_cadence import late_issue

    acting = _acting(caller, arguments, "A Delivery is scheduled for a signed-in person: nobody is signed in, so nothing was scheduled.")
    deliveries = Deliveries(client, files, timers)
    row = _delivery(deliveries, arguments)
    moment = _moment(str(arguments.get("at") or ""), arguments.get("zone"))
    release, current = utc(moment), utc(now or now_iso())
    if release <= current:
        raise ImageOperationError("constraint_conflict", f"{release} is in the past (it is {current}); name a time that has not come.")
    state = row.get("state")
    if row.get("supersededBy") or state not in EDITABLE_STATES or open_attempt_of(row):
        raise ImageOperationError("constraint_conflict", f"{row['id']} is {'going out' if open_attempt_of(row) else state}: a Delivery that has gone, is going out or was stopped is not scheduled again.")
    try:
        document = _settings_of(client, settings)
    except Exception as unreadable:
        raise ImageOperationError("service_unavailable", f"The post spacing of this account could not be read ({unreadable}), so nothing was scheduled.") from unreadable
    minutes = announcement_settings.spacing_minutes(document, row["channel"], row["accountId"])
    conflicts = _spacing_conflicts(deliveries, row, release, minutes, current) if minutes else []
    try:
        written = deliveries.move_release(row, release, by=acting, now=current, keep_lead=True, answers_block=late_issue.BLOCKED_REASON)
    except RecordError as refused:
        raise _refused(refused) from refused
    words = f"{written['id']} will go out at {written['releaseAt']}" + (f" (it was {row['releaseAt']})" if row.get("releaseAt") else "") + "."
    if state == BLOCKED and written["state"] != BLOCKED:
        words += " It was blocked for being late; the new time answers that, so it is ready again and its review still decides whether it goes."
        try:
            late_issue.answer_flag(client, row, by=acting, new_release=written["releaseAt"])
        except Exception as error:   # the issue is already ready at its new time: a flag that could not be answered must not make the move look failed
            words += f" Its lateness flag was left open, because it could not be answered ({type(error).__name__}: {error}); acknowledge it by hand."
    if conflicts:
        words += " Post spacing: " + " ".join(conflicts)
    elif minutes:
        words += f" It is at least {minutes} minutes from every other post of the account."
    return Outcome({"id": written["id"], "releaseAt": written["releaseAt"], "lockAt": written["lockAt"], "previousReleaseAt": row.get("releaseAt"), "lockedVersion": written.get("lockedVersion"),
                    "spacing": {"minutes": minutes, "conflicts": conflicts}, "words": words}, _publication(client))


def _spacing_conflicts(deliveries: Any, row: dict[str, Any], release: str, minutes: int, now: str) -> list[str]:
    """The posts of the same account that are nearer this release than the account's spacing allows, in words: the ones still waiting to go (read from the due index up to the end of the
    window) and, when the window reaches back to now, the account's last post."""
    from datetime import datetime, timedelta

    def parse(text: str) -> datetime:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))

    middle, gap = parse(release), timedelta(minutes=minutes)
    found: list[tuple[str, str]] = []
    for other in deliveries.upcoming(now, before=(middle + gap).strftime("%Y-%m-%dT%H:%M:%SZ")):
        if other["id"] == row["id"] or (other["channel"], other["accountId"]) != (row["channel"], row["accountId"]) or not other.get("releaseAt"):
            continue
        if abs(parse(other["releaseAt"]) - middle) < gap:
            found.append((other["releaseAt"], f"{other['id']} is due at {other['releaseAt']}, {int(abs(parse(other['releaseAt']) - middle).total_seconds() // 60)} minutes from this one"))
    if middle - gap < parse(now):
        last = deliveries.latest_post_at(row["channel"], row["accountId"], besides=row["id"])
        if last and middle - parse(last) < gap:
            found.append((last, f"the account's last post was at {last}, {int((middle - parse(last)).total_seconds() // 60)} minutes before this one"))
    return [f"{text}; the account asks for {minutes} minutes between posts." for _, text in sorted(found)]


def unlock(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None, timers: Any = None) -> Outcome:
    from .deliveries import Deliveries
    from .delivery_lock import unlock as lift
    from .records import RecordError

    if not caller.subject:
        raise ImageOperationError("not_authorized", "Nobody is signed in, so the unlock cannot record who did it.")
    deliveries = Deliveries(client, files, timers)
    row = _delivery(deliveries, arguments)
    try:
        written = lift(deliveries, row["id"], by=caller.subject, lock_at=arguments.get("lockAt"), release_at=arguments.get("releaseAt"), now=now)
    except RecordError as refused:
        raise _refused(refused) from refused
    return Outcome({"id": written["id"], "lockAt": written["lockAt"], "releaseAt": written["releaseAt"], "lockedVersion": written.get("lockedVersion")}, _publication(client))


def example(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None) -> Outcome:
    from .deliveries import Deliveries
    from .delivery_examples import Examples, final_version
    from .records import RecordError

    if not caller.subject:
        raise ImageOperationError("not_authorized", "Nobody is signed in, so the example cannot record who chose it.")
    deliveries = Deliveries(client, files)
    row = _delivery(deliveries, arguments)
    examples = Examples(deliveries)
    try:
        saved = examples.record(row["id"], by=caller.subject, scope=arguments.get("scope"), reason=arguments.get("reason"), now=now)
    except RecordError as refused:
        raise _refused(refused) from refused
    written = saved.row
    result = {"id": written["id"], "recorded": saved.recorded, "exampleState": written.get("exampleState"), "exampleScope": written.get("exampleScope"),
              "machineVersion": written.get("machineVersion"), "finalVersion": final_version(written), "reason": saved.reason}
    return Outcome(result, _publication(client))


def preferred(client: Any, arguments: dict, caller: Caller, policy: AgentPolicyStore, files: Any = None, now: str | None = None) -> Outcome:
    from .deliveries import Deliveries
    from .delivery_examples import Examples
    from .delivery_versions import PREFERRED, Versions
    from .records import RecordError

    if not caller.subject:
        raise ImageOperationError("not_authorized", "Nobody is signed in, so the preferred version cannot record who wrote it.")
    deliveries = Deliveries(client, files)
    row = _delivery(deliveries, arguments)
    try:
        saved = Versions(deliveries).save(row["id"], replaces=int(arguments["replaces"]), text=arguments["text"], by=caller.subject, owner="human", now=now, preferred_only=True)
        if saved.status == PREFERRED and (arguments.get("scope") or arguments.get("reason")):
            Examples(deliveries).record(row["id"], by=caller.subject, scope=arguments.get("scope"), reason=arguments.get("reason"), now=now)
    except RecordError as refused:
        raise _refused(refused) from refused
    return Outcome(_result(deliveries.get(row["id"]) or saved.row, saved.status, saved.entry, saved.reason), _publication(client))


EDIT_HANDLERS: dict[str, Callable[..., Outcome]] = {"announcements_thread_start": thread_start, "announcements_thread_show": thread_show, "announcements_thread_save": thread_save, "announcements_schedule": schedule, "announcements_draft": draft, "announcements_candidate_choose": candidate_choose, "announcements_pinned_change": pinned_change,
                                                    "announcements_versions": versions_show, "announcements_preview": preview, "announcements_unlock": unlock, "announcements_example": example, "announcements_preferred": preferred}


def signed_in_handlers(client_factory: Callable[[], Any] | None = None, policy_factory: Callable[[Any], AgentPolicyStore] | None = None, files: Any = None,
                       clock: Callable[[], str] | None = None, rules: Callable[[Any, str | None, str | None, str], dict] | None = None, door: bool | None = None,
                       stories: Callable[[Any, str], Any] | None = None, settings: Callable[[Any], dict] | None = None) -> dict[str, Handler]:
    """Each call opens the signed-in person's own client. ``files`` is where a Delivery's words are read and written (the Delivery's own attachments when None); ``clock`` answers the time as UTC text (the real time when None); a spec passes fakes for both."""
    def factory():
        if client_factory is not None:
            return client_factory()
        from papyrus_content.graphql_authoring import create_authoring_client

        return create_authoring_client()[0]

    from .review_handlers import through_write_door, uses_write_door

    def wrap(function, name):
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = factory()
            if uses_write_door(name, client_factory, door):
                # A person's credential may not write Delivery records (PPY-e7a232): the announcements write door writes them with its own role.
                return through_write_door(name, arguments, caller, client)
            return function(client, arguments, caller, policy_factory(client) if policy_factory else None, files, clock() if clock else None)
        return handler

    handlers = {**EDIT_HANDLERS, "announcements_preview": partial(preview, rules=rules, stories=stories, settings=settings),
                "announcements_thread_show": partial(thread_show, stories=stories), "announcements_thread_save": partial(thread_save, stories=stories),
                "announcements_thread_start": partial(thread_start, stories=stories), "announcements_schedule": partial(schedule, settings=settings)}
    return {name: wrap(function, name) for name, function in handlers.items()}


#: The editing-window operations the write door serves: they write only the Delivery and its words file.
DOOR_EDIT_OPERATIONS = ("announcements_draft", "announcements_candidate_choose", "announcements_pinned_change", "announcements_unlock", "announcements_thread_start", "announcements_thread_save", "announcements_schedule")
