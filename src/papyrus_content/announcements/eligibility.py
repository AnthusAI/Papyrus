"""Is this Story announced? Only the site's own rules decide, and only a human rating counts.

The site's rules are a list (``settings.py``). A Story is eligible when it is published and not retired, and ANY rule matches it: the rule names its type (and its section, when the
rule limits them), its effective human rating (``item_stars.effective_rating``, the one reader of quality) is at or above the rule's bar, and it came **after the rule took effect**.
Unrated is 0 and never qualifies; a model's prediction is not a rating and never qualifies. References are not Stories and are never announced. A Story that is not eligible leaves
no trace: it is not listed as waiting. When several rules match, the one with the lowest bar is the one reported.

**The trigger is the later of two events, first publication and the rating reaching the bar.** A rule announces a Story only when that later moment is at or after the rule's
``effectiveFrom``: the rule that is switched on announces what is published, or rated up to its bar, from then on, and never a backlog. Both events end in the same call, so this module
only asks "is it eligible now"; the announcement id (``<accountId>#<lineageId>``) is what keeps a second event, a new version or a republish from posting again. The two moments are
facts the Story already has: ``first_published_at`` (the earliest publish its versions recorded: server time, never the front-matter date) and ``rated_at`` (``starRatedAt``, the time
the current rating was given; a new version carries it). The rating has no history, so a Story whose rating went down and up again counts from the time of the last rating: that can
only be later than the true crossing, never earlier, so it never announces something the rule's own start should have held back.

The floors under every rule (nothing under three stars, a five only from a person) are not here: ``intake.py`` applies them to every policy.
"""
from __future__ import annotations


import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from papyrus_content.content_item_lifecycle import RETIRED_INTO_KEY, RETIRED_STAGE, is_story_item_type
from papyrus_content.item_stars import effective_rating
from papyrus_content.item_front_matter import front_matter as _front_matter
from papyrus_content.story_address import NO_SETTINGS, SiteAddresses
from papyrus_content.story_published_dates import recorded_publishes
from papyrus_content.story_public_id import PublicIdError, story_public_id
from papyrus_content.story_reporting import current_story_version, published_story_version, story_versions

from .rules import OFF


@dataclass(frozen=True)
class Verdict:
    eligible: bool
    # A short code: eligible, off, not_a_story, retired, not_published, no_rules, type_not_announced, section_not_announced, below_bar, before_rule, time_unknown.
    reason: str
    rule: int | None = None   # when eligible: the number (from 1) of the rule that matched, or the lowest-barred one when several did
    words: str = ""           # the sentence that says it in plain words, naming the rule when one decided
    recorded: str = ""        # when eligible: the line kept with the Delivery and shown in the Announcements list; it names no number, because a rule's number can change


@dataclass(frozen=True)
class StoryFacts:
    """What announcing needs from a Story: nothing else is read."""

    lineage_id: str
    item_id: str
    version_number: int
    story_type: str
    section: str | None
    published: bool
    retired: bool
    stars: int
    title: str
    dek: str
    summary: str
    body: str
    path: str   # the public path of the Story's page from the site's URL settings (``story_address``), "" when it is not known; never rebuilt from the slug
    slug: str = ""
    no_path: str = ""   # when ``path`` is "": why the address is not known, in words
    public_id: str = ""   # the Story's public id (``story_public_id``): what finds its page on a site that addresses Stories by id, whatever the slug is now
    rated_by: str = ""   # who gave the rating (the Story's starRatedBy); a five is counted only from a person (review_policy.floor_refusal)
    rated_at: str = ""   # when the current rating was given (the Story's starRatedAt)
    first_published_at: str = ""   # the earliest time one of the Story's versions went live (server time; ``story_published_dates.recorded_publishes``)
    cover: str = ""   # the Story's own picture (front matter ``image``, the page's og:image), its Night counterpart and its alt text (``imageAlt``): one of the illustrations a thread may carry
    cover_dark: str = ""
    cover_alt: str = ""
    doubts: tuple = ()   # what is recorded against this version's text (``agent_gate.floors.Doubt``): an unresolved error-level finding, a cited claim with no passing check. Doubt stops automatic review


#: The front matter fields of a Story's own picture, its Night counterpart and its description, in the order the projector reads them (``projection/standard/entries.py``).
COVER_FIELDS = ("image", "cover", "ogImage", "thumbnail")
COVER_DARK_FIELDS = ("imageDark", "coverDark", "thumbnailDark")
COVER_ALT_FIELD = "imageAlt"


def _first(front: Mapping[str, Any], names: tuple[str, ...]) -> str:
    return next((str(front[name]).strip() for name in names if isinstance(front.get(name), str) and str(front[name]).strip()), "")


def _line(value: Any) -> str:
    return " ".join(str(value or "").split())


def live_address_from(environment: Mapping[str, str]) -> Callable[[str, str], str | None]:
    """``(public id, slug) -> the path the site's sitemap gives that published Story``, on the origin the function runs under (``SITE_ORIGIN``); nothing when it has none."""
    from . import public_paths

    origin = (environment.get("SITE_ORIGIN") or "").strip().rstrip("/")
    return lambda public_id, slug: public_paths.live_path_by_id(origin, public_id, slug) if origin else None


def load_story(client: Any, lineage_id: str, *, addresses: SiteAddresses | None, live_address: Callable[[str, str], str | None] | None = None, doubts: bool = True) -> StoryFacts:
    """The facts of one Story: its head (rating, retirement), its live version (text). One lineage query and one get; no table is listed.

    Its ``path`` is the address the projector gives its page, worked out from the site's URL settings (``addresses``), the same whether or not the page is
    up yet; with no settings, or no page under them, it is "" and ``no_path`` says why. It is never rebuilt from the section and the slug (PPY-8086a8).

    ``doubts`` says whether to read the Story's stored editorial check (one more get); a reader that does not use the doubts (the assembler) leaves it off and ``doubts`` is empty."""
    versions = story_versions(client, lineage_id)
    head = current_story_version(client, lineage_id, versions)
    live = published_story_version(client, lineage_id, versions)
    first_published = min(recorded_publishes(versions), default="")
    source = live or head
    public_id = _public_id(client, source)
    front = _front_matter(source)
    summary = _line(front.get("summary") or front.get("description") or "")
    retired = head.get("stage") == RETIRED_STAGE and bool(_metadata(head).get(RETIRED_INTO_KEY))
    slug = str(source.get("slug") or "")
    path, no_path = story_path(addresses, item_type=str(source.get("type") or head.get("type") or ""), section=source.get("section") or None, slug=slug, public_id=public_id)
    # A published Story is named where the live site names it (``story_public_path.path_by_id`` over the sitemap), because the URL settings a function was deployed with can lag the site's
    # (the site switched to id addresses, and every post then linked the old address, which the link guard refuses). A Story that is not live yet is named by the settings.
    if live_address is not None and live is not None and public_id and not retired:
        found = live_address(public_id, slug)
        if found:
            path, no_path = found, ""
    return StoryFacts(
        lineage_id=lineage_id,
        item_id=str(source["id"]),
        version_number=int(source.get("versionNumber") or 0),
        story_type=str(head.get("type") or ""),
        section=head.get("section") or None,
        published=live is not None and not retired,
        retired=retired,
        stars=effective_rating(head)["stars"],
        title=_line(source.get("title") or source.get("headline") or front.get("title") or source.get("slug")),
        dek=_line(source.get("deck") or front.get("dek") or front.get("deck") or ""),
        summary=summary,
        body=str(source.get("bodyMarkus") or ""),
        path=path or "",
        slug=slug,
        no_path=no_path,
        public_id=public_id,
        rated_by=str(head.get("starRatedBy") or ""),
        rated_at=str(head.get("starRatedAt") or ""),
        first_published_at=first_published,
        cover=_first(front, COVER_FIELDS),
        cover_dark=_first(front, COVER_DARK_FIELDS),
        cover_alt=_line(front.get(COVER_ALT_FIELD) or ""),
        doubts=tuple(_doubts(client, source)) if doubts else (),
    )


def _doubts(client: Any, version: Mapping[str, Any]) -> list[Any]:
    """The doubts recorded against one version's text (the hard floor of ``agent_gate/floors.py``): its stored editorial check's error-level violations. Read by key: one get of the
    stored check, no scan. A version never checked has none. A contradicted claim and a legal-screen hit have no recorded source on a Story yet (see ``agent_policy/floors.py``)."""
    from papyrus_content.agent_gate.floors import story_doubts

    run = client.get_record("EditorialCheckRun", str(version["id"]))
    findings = (run or {}).get("findings") or []
    if isinstance(findings, str):
        findings = json.loads(findings)
    return story_doubts(findings)


def story_path(addresses: SiteAddresses | None, *, item_type: str, section: str | None, slug: str, public_id: str) -> tuple[str | None, str]:
    """The Story's public path and, when there is none, why: ``(path, "")`` or ``(None, words)``."""
    if addresses is None:
        return None, NO_SETTINGS
    path = addresses.path(item_type=item_type, section=section, slug=slug, public_id=public_id)
    if path is None:
        where = f"the {item_type or 'untyped'} type" + (f" in the {section} section" if section else "")
        return None, f"the site's URL settings give no page to {where}" + ("" if slug else " (the Story has no slug)") + ", so the Story has no public address to link to"
    return path, ""


def _public_id(client: Any, row: Mapping[str, Any]) -> str:
    """The Story's public id, or "" when its row has no language group or lineage to work it out from."""
    try:
        return story_public_id(row, getattr(client, "tenant_id", None))
    except (PublicIdError, ValueError):
        return ""


def _metadata(row: Mapping[str, Any]) -> dict[str, Any]:
    from papyrus_content.publishing import _parse_json_object

    return _parse_json_object(row.get("metadata"))


KIND_WORDS = {"article": "articles", "post": "posts"}


def _stars(count: int | None) -> str:
    return "no stars" if not count else f"{count} star{'s' if count == 1 else 's'}"


def rule_label(rule: Mapping[str, Any]) -> str:
    """A rule in words, for the sentences below: ``the rule for posts``, ``the rule for articles and posts in Security``."""
    kinds = " and ".join(KIND_WORDS.get(kind, kind) for kind in rule.get("storyTypes") or [])
    sections = rule.get("sections") or []
    return f"the rule for {kinds}" + (f" in {', '.join(sections)}" if sections else "")


def _moment(value: Any) -> datetime | None:
    """A stored time as an aware UTC moment, or None when there is none or it cannot be read."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def trigger_moment(story: StoryFacts) -> datetime | None:
    """When the Story became announceable: the later of its first publication and its rating (the rating reaching the bar). None when the publication or the rating is unknown."""
    published, rated = _moment(story.first_published_at), _moment(story.rated_at)
    if not (published and rated):
        return None
    return max(published, rated)


def _came_after(story: StoryFacts, rule: Mapping[str, Any]) -> bool | None:
    """Whether the Story became announceable at or after the rule took effect; None when the Story's times are not on record."""
    trigger, since = trigger_moment(story), _moment(rule.get("effectiveFrom"))
    if trigger is None or since is None:
        return None
    return trigger >= since


def _when(rule: Mapping[str, Any]) -> str:
    since = _moment(rule.get("effectiveFrom"))
    return since.strftime("%-d %b %Y %H:%M UTC") if since else "an unknown time"


def verdict(story: StoryFacts, settings: Mapping[str, Any]) -> Verdict:
    """The decision for one Story over the site's rule list, and the words for it. ``settings`` is the flat view (``rules.view``): ``mode`` and ``rules``."""
    if settings.get("mode", OFF) == OFF:
        return Verdict(False, "off", words=VERDICT_WORDS["off"])
    if not is_story_item_type(story.story_type):
        return Verdict(False, "not_a_story", words=VERDICT_WORDS["not_a_story"])
    if story.retired:
        return Verdict(False, "retired", words=VERDICT_WORDS["retired"])
    if not story.published:
        return Verdict(False, "not_published", words=VERDICT_WORDS["not_published"])
    rules = list(enumerate(settings.get("rules") or [], 1))
    if not rules:
        return Verdict(False, "no_rules", words=VERDICT_WORDS["no_rules"])
    of_type = [(number, rule) for number, rule in rules if story.story_type in (rule.get("storyTypes") or [])]
    if not of_type:
        return Verdict(False, "type_not_announced", words=VERDICT_WORDS["type_not_announced"])
    in_section = [(number, rule) for number, rule in of_type if not rule.get("sections") or story.section in rule["sections"]]
    if not in_section:
        return Verdict(False, "section_not_announced", words=VERDICT_WORDS["section_not_announced"])
    at_bar = [(number, rule) for number, rule in in_section if story.stars > 0 and story.stars >= rule["minStars"]]
    if not at_bar:
        number, rule = min(in_section, key=lambda item: (item[1]["minStars"], item[0]))
        return Verdict(False, "below_bar", words=f"Its rating is below the bar of {rule_label(rule)}: {_stars(story.stars)}, and the bar is {rule['minStars']}.")
    timed = [(number, rule, _came_after(story, rule)) for number, rule in at_bar]
    on_time = [(number, rule) for number, rule, after in timed if after]
    if not on_time:
        if any(after is None for _, _, after in timed):
            return Verdict(False, "time_unknown", words=VERDICT_WORDS["time_unknown"])
        number, rule = max(at_bar, key=lambda item: (str(item[1]["effectiveFrom"]), -item[0]))
        return Verdict(False, "before_rule", words=f"It was published, and rated up to the bar, before {rule_label(rule)} took effect ({_when(rule)}), so it is not announced.")
    number, rule = min(on_time, key=lambda item: (item[1]["minStars"], item[0]))
    return Verdict(True, "eligible", rule=number, words=f"Matches rule {number}, {rule_label(rule)}: {rule['minStars']} stars or more.",
                   recorded=f"Matched {rule_label(rule)}: {rule['minStars']} stars or more.")


#: The words of each reason the channel's own rules keep a Story out, as ``papyrus announcements explain`` and the Announcements list say them. ``below_bar`` and ``before_rule``
#: name the rule and are made in ``verdict``.
VERDICT_WORDS = {
    "off": "Announcements are off for this publication, so nothing is announced.",
    "not_a_story": "It is not a Story (a Reference is never announced).",
    "retired": "The Story was retired, so it is not announced.",
    "not_published": "The Story is not published yet; only a published Story is announced.",
    "no_rules": "This publication has no announcement rules, so nothing is announced.",
    "type_not_announced": "No announcement rule is for this kind of Story.",
    "section_not_announced": "No announcement rule is for this Story's section.",
    "below_bar": "Its rating is below the bar of every rule that is for it.",
    "before_rule": "It came before the rule that is for it took effect, so it is not announced.",
    "time_unknown": "Papyrus has no record of when it was published or rated, so it cannot tell whether it came after the rule that is for it took effect.",
}


def refusal(story: StoryFacts, settings: Mapping[str, Any]) -> tuple[str, str] | None:
    """The X channel's own rules: the code and the words of the first one that keeps the Story out, or None when the channel carries it."""
    decision = verdict(story, settings)
    return None if decision.eligible else (decision.reason, decision.words or VERDICT_WORDS.get(decision.reason, decision.reason))
