"""Why was this Story not announced? A question, not a row (design section 13.3, change M).

``papyrus announcements explain --story X`` reads the rules that decide whether a Story is announced and says which one applies to each channel. It writes nothing: no row is
made for a thing that did not happen. The rules are the ones the announce path runs, in the order it runs them, and each answer names its rule by a short code:

1. ``announced``: the Story already has a live Delivery on the channel (the answer says its state and which Announcement).
2. The channel's own rules (``CHANNEL_RULES``): for X, ``eligibility.verdict`` over the site's announcement rules, a list (off, not a Story, retired, not published, no rules, type or
   section in no rule, below the bar of the rule that is for it, or came before that rule took effect). When a rule matches, the answer names it (``matchedRule``, its number, and ``ruleWords``); an announced Story's answer repeats the rule that announced it, as recorded with its Delivery.
3. The floors under every policy (``intake.floor_refusal``): nothing under three stars, and a five only from a person.
4. The source rule (``requireReviewedSource``): a person must have reviewed the Story on its current version.
5. The review policy of the channel (``review_policy.choose``): a rung below ``prepare`` prepares no Delivery.
6. ``would_announce``: nothing stops it; it is announced when the announce agent next runs.

A channel with its own rules (an email list's section rule) adds its entry to ``CHANNEL_RULES`` when it is built; the explanation then lists it with the others.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from papyrus_content.agent_policy.resolve import PolicyState

from .eligibility import StoryFacts, refusal, verdict
from .intake import NOT_REVIEWED, ReviewStamps, floor_refusal, with_review_time
from .lines import STATE_SHOWN
from .review_policy import choose

STORY_PUBLISHED = "story_published"
X = "x"

ANNOUNCED, WOULD_ANNOUNCE = "announced", "would_announce"

def _x_rule(story: StoryFacts, settings: Mapping[str, Any]) -> tuple[str, str] | None:
    """The channel's own rules for X: the code and the words of the first one that keeps the Story out, or None."""
    return refusal(story, settings)


#: Each channel's own rules, by channel: (story, settings) to the code and words of the rule that keeps the Story out, or None.
CHANNEL_RULES: dict[str, Callable[[StoryFacts, Mapping[str, Any]], tuple[str, str] | None]] = {X: _x_rule}


def explain(story: StoryFacts, settings: Mapping[str, Any], policy: PolicyState, stamps: ReviewStamps, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """The answer for each channel. ``entries`` are the Story's Announcements as ``lines.story_entries`` reads them."""
    live: dict[str, dict[str, Any]] = {}
    for entry in entries:
        for line in entry["deliveries"]:
            live.setdefault(line["channel"], {**line, "announcement": entry["id"]})
    channels = []
    for channel in sorted({*CHANNEL_RULES, *live}):
        channels.append({"channel": channel, **_answer(channel, story, settings, policy, stamps, live.get(channel))})
    return {"story": story.lineage_id, "title": story.title, "stars": story.stars, "channels": channels}


def _answer(channel: str, story: StoryFacts, settings: Mapping[str, Any], policy: PolicyState, stamps: ReviewStamps, delivery: Mapping[str, Any] | None) -> dict[str, Any]:
    if delivery is not None:
        _, state = STATE_SHOWN.get(delivery["state"], ("", delivery["state"]))
        answer = {"announced": True, "rule": ANNOUNCED, "words": f"Announced on {channel}: {state.lower()} (Announcement {delivery['announcement']}).", "delivery": delivery["id"]}
        if delivery.get("rule"):
            answer.update({"ruleWords": delivery["rule"], "words": f"{answer['words']} {delivery['rule']}"})
        return answer
    if settings.get("requireReviewedSource"):
        story = with_review_time(story, stamps)   # on a site that announces reviewed Stories only, the person's review is part of when the Story became announceable (PPY-ddbda4)
    rule = CHANNEL_RULES.get(channel)
    stopped = rule(story, settings) if rule else None
    if stopped:
        return {"announced": False, "rule": stopped[0], "words": stopped[1]}
    floor = floor_refusal(story)
    if floor:
        return {"announced": False, "rule": floor.code, "words": floor.reason}
    if settings.get("requireReviewedSource") and not stamps.reviewed(story.lineage_id, story.version_number):
        return {"announced": False, "rule": NOT_REVIEWED,
                "words": f"{story.lineage_id} version {story.version_number} has not been reviewed by a person, and this publication announces only reviewed Stories."}
    choice = choose(policy, channel=channel, kind=STORY_PUBLISHED, doubts=story.doubts)
    if not choice.prepares:
        return {"announced": False, "rule": "no_delivery", "words": str(choice.reason)}
    matched = verdict(story, settings) if channel == X else None
    answer = {"announced": False, "rule": WOULD_ANNOUNCE, "words": f"Nothing stops it: it is announced on {channel} when the announce agent next runs ({choice.approval} review)."}
    if matched is not None and matched.eligible:
        answer.update({"matchedRule": matched.rule, "ruleWords": matched.words, "words": f"{matched.words} {answer['words']}"})
    return answer


def explain_delivery(row: Mapping[str, Any], examples: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Why a draft reads the way it does: what it was written under, as the Delivery recorded it. The Story's version, the model, every guideline layer it read (scope, item, version and
    hash) and every example it read (the Delivery of each, with whether it is still on). A Delivery drafted before this was recorded says so instead of guessing. Reads nothing else."""
    from .records import json_list
    from .x_announce import recorded_inputs

    inputs = recorded_inputs(row)
    hashtags = next((check for check in json_list(row.get("checks")) if check.get("name") == "hashtags"), None)
    if inputs is None:
        return {"delivery": row["id"], "recorded": False, "words": f"{row['id']} was written before drafts recorded what they read, so there is nothing to list.",
                "guidelineLayers": [], "examples": [], "hashtags": hashtags}
    by_id = {example["id"]: example for example in examples}
    read = [{"delivery": found, "state": by_id.get(found, {}).get("exampleState") or "gone", "scope": by_id.get(found, {}).get("exampleScope")} for found in inputs.get("examples") or []]
    layers = list(inputs.get("guidelineLayers") or [])
    return {"delivery": row["id"], "recorded": True, "storyVersion": inputs.get("storyVersion"), "model": inputs.get("model"), "guidelineLayers": layers, "examples": read,
            "hashtags": hashtags,
            "words": f"{row['id']} was drafted from version {inputs.get('storyVersion')} of the Story under {len(layers)} guideline layer{'s' if len(layers) != 1 else ''} and {len(read)} example{'s' if len(read) != 1 else ''}."
                     + (" " + hashtag_words(hashtags) if hashtags else "")}


def hashtag_words(record: Mapping[str, Any]) -> str:
    """What the Delivery recorded about its hashtags (``hashtags.hashtag_check``), in a sentence: the candidates with their posts in the last 7 days, the bar and what was chosen."""
    counted = ", ".join(f"{found['tag']} ({'not counted' if found.get('posts') is None else found['posts']})" for found in record.get("candidates") or [])
    chosen = ", ".join(record.get("chosen") or []) or "none"
    stopped = f" Counting stopped: {record['lookupError']}." if record.get("lookupError") else ""
    return f"Hashtag candidates and their posts in the last 7 days: {counted}. A hashtag needs at least {record.get('threshold')}; chosen: {chosen}.{stopped}"
