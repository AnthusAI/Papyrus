"""The announcement settings every site has: mode, pause, rules, budget and the price table.

Stored as one JSON document (the ``AnnouncementSettings`` model, id ``settings``), like the editorial check settings.
Only the ``announcements`` function writes it, so every rule below is enforced on the server. Nothing is announced until
the owner turns the mode on.

**The rules are an ordered list.** Each rule says which Stories it announces: ``storyTypes`` (at least one), ``sections`` (empty: every section) and ``minStars`` (3 to 5; the floors
in ``intake.py`` still apply on top of every rule). A Story is announced when ANY rule matches, so for one type the lowest matching bar wins. Each rule also carries
``effectiveFrom``, a UTC time the server sets (never the client): when the rule was created, or when its types, sections or bar last changed. A Story is announced under a rule
only if it was published, or reached the rule's bar, at or after that time (``eligibility.py``), so turning a rule on announces no backlog. No rule and no setting checks a Story's
sources: the Story checklist (fact check, reference review, the publish rule) is the one place that does, and an Announcement is only made for a published Story. The old
``requireReviewedSource`` setting is gone (``RETIRED_SETTINGS``): a stored document that still has it is refused by the pipeline in words, and the next save through ``AnnouncementSettings``
rewrites the document without it.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from . import edit_windows, pacing
from .x_account import CONNECTED, AnnouncementError, utc_iso

MODES = ("off", "dry_run", "on")
STORY_TYPES = ("article", "post")
PAUSE_REASONS = ("budget", "disconnected", "manual")
#: What a pause keeps after it is lifted: the pause that was lifted and who lifted it, so the record can say who paused and who resumed last.
HISTORY_KEYS = ("lastPause", "lastResume")
# The site's quality floor: nothing below three stars is public or announced (the 3-star decision, PPY-0e8d66).
QUALITY_FLOOR_STARS = 3
MAX_STARS = 5
# X's price list as read from docs.x.com/x-api/getting-started/pricing on the date below. The owner edits it when X changes it.
DEFAULT_PRICES = {"createPost": 0.015, "createPostWithUrl": 0.2, "deletePost": 0.01, "readPost": 0.005, "asOf": "2026-11-12"}
#: What counting a hashtag's recent posts costs, per request (docs.x.com pricing, "Counts: Recent", copied on the date). The price of a settings document that has no ``countRecent``.
DEFAULT_COUNT_PRICE = (0.005, "2026-12-04")

DEFAULT_SETTINGS: dict[str, Any] = {
    "mode": "off",
    "pause": {"paused": False, "reason": None, "detail": None, "by": None, "at": None},
    # No rule announces nothing: the owner adds the rules (``validate`` asks for one before Dry run or On).
    "rules": [],
    # Optional opt-in. When enabled, single-Story X deliveries must carry a verified cover.
    "requireNativeImage": False,
    "budget": None,
    # The day of the month the owner's X billing cycle starts (1 to 31): the budget is per cycle, so the spend counter needs to know where a cycle begins.
    "billingCycleDay": None,
    "prices": DEFAULT_PRICES,
    "labelConfirmed": False,
    # How long a Delivery stays a draft that people edit, and how long before its release it locks, for each kind of Announcement and channel (edit_windows.py). Empty: no window.
    "editWindows": [],
    # Post spacing, in minutes, by channel account (``<channel>#<account id>``, as ``records.account_key`` writes it). Empty: no account has spacing, so nothing is held.
    "spacing": {},
    "opportunities": {"enabled": False, "budget": None, "postPrice": None, "userPrice": None},
}


def decode_document(value: Any) -> tuple[dict[str, Any], int]:
    """The settings document from the form it is stored or answered in, and how many times it was JSON-encoded (0 for a document already parsed). The document is a JSON string in its
    ``settings`` field (an AWSJSON value); the data API can hand it back with one more level of encoding on it, so a string is parsed until it is the object it holds. Anything else is
    refused in words, never read as an empty document. This is the one place that knows the stored form: the reader (``stores.DynamoSettings.get``) and the rules migration both call it."""
    depth = 0
    while isinstance(value, (str, bytes)) and depth < 4:
        try:
            value = json.loads(value)
        except ValueError as error:
            raise ValueError(f"The announcement settings are not JSON: {error}") from error
        depth += 1
    if not isinstance(value, dict):
        raise ValueError(f"The announcement settings are not a JSON object (found {type(value).__name__} after {depth} decodings).")
    return value, depth


def with_defaults(stored: dict[str, Any] | None) -> dict[str, Any]:
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    for key, value in (stored or {}).items():
        settings[key] = value
    return settings


def without_retired(document: dict[str, Any]) -> dict[str, Any]:
    """The document without the settings that no longer exist: what every write through ``AnnouncementSettings`` stores."""
    return {key: value for key, value in document.items() if key not in RETIRED_SETTINGS}


def _fail(code: str, message: str) -> AnnouncementError:
    return AnnouncementError(code, message)


#: Settings that no longer exist, with the words a person is told. Never read, never kept: ``without_retired`` takes them out of a stored document and ``rules.view`` refuses a document that still has one.
RETIRED_SETTINGS = {"requireReviewedSource": "Reviewed only is gone: the Story checklist (fact check, reference review, the publish rule) is the one place a Story's sources are checked, and a published Story has passed it."}

RULE_KEYS = ("storyTypes", "sections", "minStars", "effectiveFrom")


def validate_rules(value: Any) -> list[dict[str, Any]]:
    """The rule list checked, each rule in its stored shape but without ``effectiveFrom`` (the server stamps that: ``AnnouncementSettings.save``). Rules are numbered from 1 in every message,
    the way ``papyrus announcements settings show`` and the console number them. An empty list is allowed (nothing is announced); ``validate`` asks for a rule before Dry run or On."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise _fail("rules_invalid", "Rules are a list: each rule has Story types and a star minimum.")
    checked: list[dict[str, Any]] = []
    for number, rule in enumerate(value, 1):
        checked.append(_rule(number, rule))
    for number, rule in enumerate(checked, 1):
        for earlier, other in enumerate(checked[: number - 1], 1):
            if rule_key(rule) == rule_key(other):
                raise _fail("rule_repeated", f"Rule {number} repeats rule {earlier}.")
    return checked


def _rule(number: int, rule: Any) -> dict[str, Any]:
    if not isinstance(rule, dict):
        raise _fail("rules_invalid", f"Rule {number} is not a rule: give its Story types and a star minimum.")
    for key in rule:
        if key not in RULE_KEYS:
            raise _fail("rule_field_unknown", f"Rule {number} has a setting this site does not know: {key!r}. A rule has storyTypes, sections and minStars.")
    types = rule.get("storyTypes")
    if not isinstance(types, list) or not types:
        raise _fail("types_invalid", f"Rule {number} has no Story types. Choose Articles, Posts or both.")
    for kind in types:
        if kind not in STORY_TYPES:
            raise _fail("types_invalid", f"Rule {number} names {kind!r}, which is not a Story type that is announced. Choose Articles or Posts; References are never announced.")
    stars = rule.get("minStars")
    if not isinstance(stars, int) or isinstance(stars, bool):
        raise _fail("stars_invalid", f"Rule {number} needs a minimum star rating from {QUALITY_FLOOR_STARS} to {MAX_STARS}.")
    if stars < QUALITY_FLOOR_STARS:
        raise _fail("below_quality_floor", f"Rule {number} can't go below your quality floor of {QUALITY_FLOOR_STARS} stars.")
    if stars > MAX_STARS:
        raise _fail("stars_invalid", f"Star ratings stop at {MAX_STARS} (rule {number}).")
    sections = rule.get("sections", [])
    if not isinstance(sections, list) or any(not isinstance(item, str) or not item for item in sections):
        raise _fail("sections_invalid", f"Rule {number}: sections must be a list of section names.")
    return {"storyTypes": [kind for kind in STORY_TYPES if kind in types], "sections": list(dict.fromkeys(sections)), "minStars": stars}


def rule_key(rule: dict[str, Any]) -> tuple[frozenset[str], frozenset[str], int]:
    """What a rule means: the types and sections as sets, and the bar. Two rules with the same key announce the same Stories."""
    return frozenset(rule.get("storyTypes") or []), frozenset(rule.get("sections") or []), int(rule.get("minStars") or 0)


def stamp_effective_from(checked: list[dict[str, Any]], stored: Any, now: str) -> list[dict[str, Any]]:
    """Each checked rule with its ``effectiveFrom``: the stored time of the rule it still is (same types, sections and bar), or ``now`` for a new rule or one whose meaning changed.
    Order and removals never change a time; a client's own ``effectiveFrom`` is never read."""
    kept = {rule_key(rule): rule["effectiveFrom"] for rule in stored if isinstance(rule, dict) and rule.get("effectiveFrom")} if isinstance(stored, list) else {}
    return [{**rule, "effectiveFrom": kept.get(rule_key(rule), now)} for rule in checked]


def validate(proposed: dict[str, Any], connection_status: str) -> dict[str, Any]:
    """The owner's choices checked against the rules; returns the settings to store, or raises with a plain sentence."""
    mode = proposed.get("mode")
    if mode not in MODES:
        raise _fail("mode_invalid", "Choose Off, Dry run or On.")
    rules = validate_rules(proposed.get("rules"))
    for name in RETIRED_SETTINGS:
        if name in proposed:
            raise _fail("setting_removed", RETIRED_SETTINGS[name])
    require_native_image = proposed.get("requireNativeImage", False)
    if not isinstance(require_native_image, bool):
        raise _fail("native_image_setting_invalid", "Require a native cover image is on or off.")
    spacing = _spacing(proposed.get("spacing"))
    from .opportunity_search import validated_settings

    opportunities = validated_settings(proposed.get("opportunities"))
    budget = proposed.get("budget")
    if budget is not None and (isinstance(budget, bool) or not isinstance(budget, (int, float)) or budget < 0):
        raise _fail("budget_invalid", "The budget is an amount of money, zero or more, per X billing cycle.")
    cycle_day = proposed.get("billingCycleDay")
    if cycle_day is not None and (isinstance(cycle_day, bool) or not isinstance(cycle_day, int) or not 1 <= cycle_day <= 31):
        raise _fail("billing_cycle_day_invalid", "The billing cycle day is the day of the month (1 to 31) your X billing cycle starts.")
    prices = proposed.get("prices") or {}
    for name in ("createPost", "createPostWithUrl", "deletePost", "readPost"):
        price = prices.get(name)
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price < 0:
            raise _fail("price_invalid", "Each price is an amount of money, zero or more.")
    count_price = prices.get("countRecent")
    if count_price is not None and (isinstance(count_price, bool) or not isinstance(count_price, (int, float)) or count_price < 0):
        raise _fail("price_invalid", "Each price is an amount of money, zero or more.")
    media_upload_price = prices.get("mediaUpload")
    if media_upload_price is not None and (isinstance(media_upload_price, bool) or not isinstance(media_upload_price, (int, float)) or media_upload_price < 0):
        raise _fail("price_invalid", "Each price is an amount of money, zero or more.")
    if require_native_image and media_upload_price is None:
        raise _fail("native_image_price_needed", "Set a checked media-upload price before requiring native cover images.")
    if not isinstance(prices.get("asOf"), str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", prices["asOf"]):
        raise _fail("price_date_invalid", "Give the date you copied the prices from X, as year-month-day.")
    label = bool(proposed.get("labelConfirmed"))
    windows = edit_windows.validate(proposed.get(edit_windows.KEY))
    if opportunities["enabled"] and (cycle_day is None or connection_status != CONNECTED):
        raise _fail("search_not_configured", "A connected X account and billing cycle day are required to enable opportunity searches.")
    if mode in ("dry_run", "on") and not rules:
        raise _fail("rules_needed", "Add at least one rule before choosing Dry run or On.")
    if mode in ("dry_run", "on") and connection_status != CONNECTED:
        raise _fail("account_needed", "Connect an X account before choosing Dry run or On.")
    if mode == "on":
        if not label:
            raise _fail("label_unconfirmed", "Confirm that the account shows X's Automated label before turning announcements on.")
        if not budget:
            raise _fail("budget_needed", "Enter a budget per X billing cycle before turning announcements on.")
    return {
        "mode": mode,
        "rules": rules,
        "requireNativeImage": require_native_image,
        "budget": budget,
        "billingCycleDay": cycle_day,
        "prices": {name: prices[name] for name in ("createPost", "createPostWithUrl", "deletePost", "readPost", "countRecent", "mediaUpload", "asOf") if name in prices},
        "labelConfirmed": label,
        edit_windows.KEY: windows,
        "spacing": spacing,
        "opportunities": opportunities,
    }


def _spacing(value: Any) -> dict[str, int | dict]:
    """Post spacing by channel account: the minutes between one post and the next on that account. An account with no entry has none; an empty setting means no
    account has any."""
    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        raise _fail("spacing_invalid", "Post spacing is a number of minutes for each channel account.")
    for account, minutes in value.items():
        if not isinstance(account, str) or account.count("#") != 1 or not all(account.split("#")):
            raise _fail("spacing_invalid", f"Name the account as <channel>#<account>, such as x#handle; not {account!r}.")
        if isinstance(minutes, dict):
            try:
                pacing.validate(minutes)
            except ValueError as error:
                raise _fail("spacing_invalid", f"Pacing for {account}: {error}") from error
            continue
        if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 1:
            raise _fail("spacing_invalid", f"Post spacing for {account} is a whole number of minutes, 1 or more; leave the account out for no spacing.")
    return dict(value)


def spacing_minutes(document: dict[str, Any], channel: str, account_id: str) -> int | None:
    """The minutes of spacing the owner set for one channel account, or None when there is none."""
    setting = (document.get("spacing") or {}).get(f"{channel}#{account_id}")
    return setting["minMinutes"] if isinstance(setting, dict) else setting


class Snapshot:
    """A settings document already read, as a store that cannot be written: what a check of a change (a dry run) is run over, so it saves nothing by construction."""

    def __init__(self, document: dict[str, Any]) -> None:
        self.document = document

    def get(self) -> dict[str, Any]:
        return copy.deepcopy(self.document)

    def put(self, settings: dict[str, Any]) -> None:
        raise RuntimeError("A snapshot of the settings is read-only.")


class AnnouncementSettings:
    """The settings document plus the pause switch. ``store`` has ``get()`` and ``put(dict)``."""

    def __init__(self, store: Any, clock: Any) -> None:
        self.store = store
        self.clock = clock

    def read(self) -> dict[str, Any]:
        document = with_defaults(self.store.get())
        if not isinstance(document["rules"], list):
            # The one release that made rules a list also migrates the stored document (``rules_migration.py``, run by the deploy). Until it has, nothing reads the old shape.
            raise _fail("settings_not_migrated", "The announcement rules are being moved to the new list shape by this site's deploy. Try again when the deploy has finished.")
        return document

    def checked(self, proposed: dict[str, Any], connection_status: str) -> dict[str, Any]:
        """What ``save`` would store, with every rule checked and each rule's ``effectiveFrom`` set; nothing is written (a dry run reads this)."""
        current = without_retired(self.read())   # whatever is saved is saved without a retired setting
        checked = validate({**current, **proposed}, connection_status)
        checked["rules"] = stamp_effective_from(checked["rules"], current["rules"], utc_iso(self.clock()))
        return {**current, **checked}

    def save(self, proposed: dict[str, Any], connection_status: str, *, search_grant_subject: str | None = None) -> dict[str, Any]:
        """Check and store the settings. ``search_grant_subject`` is the signed-in admin making the change in the newsroom: turning command-line search access on names that admin as
        the one session it admits (``opportunityCliGrantSubject``), and turning it off, or turning X search off, removes the grant. Anyone else's change leaves the grant as it was."""
        from .opportunity_search import GRANT_SUBJECT

        current = self.read()
        updated = self.checked(proposed, connection_status)
        wanted = updated["opportunities"]
        if wanted.get("allowCliSearch") and not (current.get("opportunities") or {}).get("allowCliSearch") and search_grant_subject is None:
            raise _fail("person_only", "Only a newsroom admin signed in to the newsroom can grant access to their own command line.")
        grant = (current.get(GRANT_SUBJECT) or search_grant_subject) if wanted.get("allowCliSearch") else None
        if grant:
            updated[GRANT_SUBJECT] = grant
        else:
            updated.pop(GRANT_SUBJECT, None)
        self.store.put(updated)
        return updated

    def pause(self, reason: str, detail: str, by: str, at: str) -> None:
        """Pause for ``reason`` (budget, disconnected or manual). The pause keeps the last resume (``lastResume``) so the record still says who resumed and when; the pause itself
        is also kept as ``lastPause`` after a resume wipes ``paused``, ``by`` and ``at``."""
        if reason not in PAUSE_REASONS:
            raise _fail("pause_reason_invalid", "A pause has a reason: budget, disconnected or manual.")
        current = self.read()
        kept = {key: current["pause"][key] for key in HISTORY_KEYS if current["pause"].get(key)}
        self.store.put({**without_retired(current), "pause": {"paused": True, "reason": reason, "detail": detail, "by": by, "at": at, **kept}})

    def resume(self, by: str = "system", at: str | None = None, detail: str | None = None) -> None:
        """Lift the pause. The pause's own fields go back to their defaults, but the record keeps the pause that was lifted (``lastPause``) and who resumed it, when and why
        (``lastResume``), so the settings can always answer who paused and who resumed last. Resuming what is not paused changes nothing."""
        current = self.read()
        was = current["pause"]
        if not was.get("paused"):
            return
        kept = {key: was[key] for key in HISTORY_KEYS if was.get(key)}
        kept["lastPause"] = {key: was.get(key) for key in ("reason", "detail", "by", "at")}
        kept["lastResume"] = {"by": by, "at": at or utc_iso(self.clock()), "detail": detail}
        self.store.put({**without_retired(current), "pause": {**copy.deepcopy(DEFAULT_SETTINGS["pause"]), **kept}})

    def resume_if(self, reason: str) -> None:
        if self.read()["pause"].get("reason") == reason:
            self.resume()

    def manual_pause(self, paused: bool, by: str, reason: str | None = None) -> dict[str, Any]:
        """A person pauses or resumes announcements. ``reason`` is what they say it is for; it is kept as the pause's detail and shown beside it."""
        said = (reason or "").strip()
        if paused:
            self.pause("manual", said or "Paused by hand.", by, utc_iso(self.clock()))
        else:
            self.resume(by, utc_iso(self.clock()), said or None)
        return self.read()
