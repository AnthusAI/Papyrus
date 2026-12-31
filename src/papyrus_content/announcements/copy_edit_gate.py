"""The copy edit of an announcement's words: the same Humanus check a Story's copy edit gets, run on every post before anything is drafted as passing or handed to a channel.

The words are checked with the publication's editorial policies and the policies kept under the ``announcements`` scope, which are the site's own rules for posts (data, saved with
``papyrus guidelines add-policies``; nothing here names a rule). Every violation, from the rules lane and the judgment lane alike, is a problem. A check that cannot run is a problem too:
an announcement is held, never sent unchecked.

Two places call it. ``draft_announcement`` gets it as its ``rules`` check, so a draft that breaks a rule is written again once and then held. The send step calls it on the words that are
about to be handed over (each post of a thread, hand-written words, words saved or edited after drafting), so nothing that was never checked, or was changed after it was, can go.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Mapping, Sequence

from papyrus_newsroom.off_the_loop import off_the_loop

from .post import LINK

LOGGER = logging.getLogger(__name__)
ANNOUNCEMENT_SCOPE = "announcements"
VIOLATION = "violation"
CHECK_TRIES = 3
SECONDS_BETWEEN_TRIES = 2.0
COPY_EDIT_BLOCKED_CODE = "copy edit found problems"
COPY_EDIT_RELEASED = "released over its copy edit by"
CHECK_COULD_NOT_RUN = "The copy edit could not run, so the words were not checked and nothing was sent"

PostChecker = Callable[[Sequence[str], str | None, str | None], list[str]]


def held_by_copy_edit(row: Mapping[str, Any]) -> bool:
    return row.get("state") == "blocked" and str(row.get("blockedReason") or "").startswith(COPY_EDIT_BLOCKED_CODE)


def released_over_copy_edit(row: Mapping[str, Any]) -> bool:
    """A person read the words the copy edit held and let this version go: only that version, so any edit afterwards is checked again."""
    return str(row.get("approvalPolicy") or "").startswith(COPY_EDIT_RELEASED) and row.get("approvedVersion") == row.get("version")


def words_without_links(text: str) -> str:
    return " ".join(LINK.sub("", text).split())


LANE_DID_NOT_COMPLETE = ("unavailable", "failed", "partial", "skipped")


class NoAnnouncementRules(RuntimeError):
    """The site has no enabled policy under the announcements scope: either its rules were never added, or they were read for the wrong site. Nothing may be passed on the publication's rules alone."""


class CheckDidNotComplete(RuntimeError):
    """A lane the check was asked to run did not finish (no model key, the model refused, the site has no mission for its judgments): the words were not fully checked."""


def lanes_that_did_not_complete(result: Mapping[str, Any]) -> list[str]:
    lanes = result.get("lanes") or {}
    return [f"{name} lane {status.get('status')}" + (f" ({status['reason']})" if status.get("reason") else "")
            for name, status in lanes.items() if isinstance(status, Mapping) and status.get("status") in LANE_DID_NOT_COMPLETE]


def problems_of(result: Mapping[str, Any], *, post_number: int | None = None) -> list[str]:
    prefix = f"Post {post_number}: " if post_number is not None else ""
    found = []
    for finding in result.get("findings") or []:
        if finding.get("status") != VIOLATION:
            continue
        quoted = f" (\"{finding['excerpt']}\")" if finding.get("excerpt") else ""
        found.append(f"{prefix}{finding.get('message') or finding.get('policyId') or 'a writing rule is broken'}{quoted}")
    return found


def ensure_decision_model_key() -> None:
    """The judgment lane's model key (TYPESAFE_API_KEY) in the environment Humanus reads: the process's own, else the shared SecureString the runner may read. A key that cannot be read raises, so the words are held."""
    import os

    from ..section_on_accept import decision_model_key

    os.environ["TYPESAFE_API_KEY"] = decision_model_key(os.environ)


class CopyEdit:
    """The copy edit over one site's editorial store. ``services`` and ``store`` are the editorial check's own (``editorial_checks.Services``); a spec passes fakes."""

    def __init__(self, store: Any, services: Any = None, check: Callable[..., dict[str, Any]] | None = None, *, tries: int = CHECK_TRIES,
                 seconds_between_tries: float = SECONDS_BETWEEN_TRIES, sleep: Callable[[float], None] = time.sleep, prepare: Callable[[], None] | None = None):
        self.prepare = prepare
        self.last_applied: dict[str, Any] = {}
        self.tries, self.seconds_between_tries, self.sleep = tries, seconds_between_tries, sleep
        from ..editorial_checks import Services, check_editorial

        self.store = store
        self.services = services or Services(store=store)
        self.check = check or check_editorial

    def _pack_and_context(self, section: str | None, language: str | None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        from ..editorial_checks import running_settings, site_language
        from ..editorial_model_context import editing_pack_and_context

        settings = running_settings(self.store)
        wanted = site_language(language, settings) if language else site_language(settings["languages"]["primary"], settings)
        pack, context = editing_pack_and_context(self.store, section, settings, wanted, also_scopes=(ANNOUNCEMENT_SCOPE,))
        return settings, pack, context

    def problems(self, posts: Sequence[str], section: str | None = None, language: str | None = None) -> list[str]:
        """Every problem the words have, post by post, in plain words. Raises when the check cannot run."""
        if self.prepare is not None:
            self.prepare()
        prepared = self._pack_and_context(section, language)
        rules = [record for record in self.store.list_policies() if record.get("scope") == ANNOUNCEMENT_SCOPE and record.get("enabled", True)]
        site = getattr(self.store, "_tenant_id", None) or "this site"
        if not rules:
            raise NoAnnouncementRules(f"no announcement rules were found for {site}: add the site's announcement policies (papyrus guidelines add-policies --scope announcements) before announcements can go")
        self.last_applied = {"rulesApplied": len(rules), "rulesFromSite": site, "posts": len(posts)}
        found: list[str] = []
        for number, text in enumerate(posts, 1):
            words = words_without_links(text)
            if not words:
                continue
            result = self.check({"body": words, "format": "markus", "section": section, "language": prepared[1]["language"]}, self.services, prepared=prepared)
            incomplete = lanes_that_did_not_complete(result)
            if incomplete:
                raise CheckDidNotComplete("; ".join(incomplete))
            found += problems_of(result, post_number=number if len(posts) > 1 else None)
        return found

    def problems_or_held(self, posts: Sequence[str], section: str | None = None, language: str | None = None) -> list[str]:
        """The problems, or one problem saying the check could not run. A model or a store that is briefly down is tried again after a pause before the announcement is held; nothing is ever passed unchecked."""
        error: Exception | None = None
        for attempt in range(self.tries):
            if attempt:
                self.sleep(self.seconds_between_tries * attempt)
            try:
                problems = off_the_loop(self.problems, posts, section, language)
                LOGGER.info("announcement copy edit", extra={"event": "announcement_copy_edit", **self.last_applied, "problems": len(problems)})
                return problems
            except NoAnnouncementRules as failure:
                error = failure
                break
            except Exception as failure:
                error = failure
        return [f"{CHECK_COULD_NOT_RUN} ({type(error).__name__}: {error})"]


def section_and_language_of_delivery(client: Any, row: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """The section and the language of the Story a Delivery announces (the first one, for an issue of several), read from its saved version."""
    from . import link_reads
    from ..editorial_languages import canonical
    from ..item_language import item_language

    for link in link_reads.stories_of_announcement(client, row["announcementId"]):
        item = client.get_record("Item", link["objectId"]) if link.get("objectId") else None
        if item:
            try:
                language = canonical(item_language(item))
            except Exception:
                language = None
            return item.get("section") or None, language
    return None, None


def copy_edit_for(client: Any) -> Callable[[Mapping[str, Any], list[str]], list[str]]:
    """The send step's copy edit over a site's own client: ``(delivery row, the posts' words) -> the problems``. A check that cannot run is a problem, so the Delivery is held."""
    from ..editorial_checks import GraphQLEditorialStore

    edit = CopyEdit(GraphQLEditorialStore(tenant_id=getattr(client, "tenant_id", None)), prepare=ensure_decision_model_key)

    def check(row: Mapping[str, Any], posts: list[str]) -> list[str]:
        try:
            section, language = section_and_language_of_delivery(client, row)
        except Exception as error:
            return [f"{CHECK_COULD_NOT_RUN} ({type(error).__name__}: {error})"]
        return edit.problems_or_held(posts, section, language)

    return check
