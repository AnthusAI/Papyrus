"""Drafting the post and checking it, with no one asked to approve it (Ryan, 2026-11-12).

The model (the policy default, GPT-6 Luna) gets the Story's title, dek and summary and nothing else, under the site's writing guidelines and announcement rules.
The draft is then checked automatically, and a draft that fails any check is not posted:

* ``length``: the whole post (draft, blank line, tagged link) weighs at most what X allows (``post.py``);
* ``markup``: no mention, hashtag or cashtag the Story does not already contain (X would make them live), and no link of its own (the link is added);
* ``hashtags``: the draft proposes hashtags and X's recent counts choose among them (``hashtags.py``): at most ``MAX_HASHTAGS``, each with real activity, and none when none has any. This check never fails;
  it records the candidates, their counts and the choice;
* ``rules``: the editorial rule lane (``papyrus guidelines checks run``), when the site has it wired;
* ``facts``: the layered fact check (``fact_check.check_claims``) with the Story's own text as the only source. Every sentence of the draft must be verified.

Nothing here trims or rewrites a draft. One thing is retried: a draft whose only failed check is ``length`` is drafted once more, with the model told its own text and by how
much it ran over (the model cannot count X's weight exactly). Any other failure, and a second failure, is recorded with its reason and the editors are told.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from papyrus_content import fact_check
from papyrus_content.model_defaults import DEFAULT_LLM_MODEL

from . import previous_said
from .eligibility import StoryFacts
from .hashtags import MAX_CANDIDATES, MAX_TAG_LENGTH, Activity, candidates_from, choose_by_activity, hashtag_check
from .post import LINK_WEIGHT, MAXIMUM_WEIGHT, SEPARATOR, compose, live_markup
from .post_shape import X_SHAPE, PostShape

Llm = Callable[[str, str, dict], dict]
#: ``text -> [plain-words problem]``: the editorial rule lane over the draft. None when the site has not wired the lane.
RuleLane = Callable[[str], list[str]]

#: What the draft itself may weigh: X's limit less the link and the blank line before it. Derived from X's rule, not chosen.
DRAFT_WEIGHT = MAXIMUM_WEIGHT - LINK_WEIGHT - len(SEPARATOR)

SYSTEM = (
    "You write one short post for a publication's {display_name} account announcing a Story that was just published. Use only what the title, dek and summary below say: add no fact, "
    "number, name, quotation or claim that is not in them, and make no claim of firstness, proof or certainty they do not make. Do not include a link, a mention, a hashtag "
    "or a cashtag in your text; the link is added after your text. Keep every qualifier and attribution the Story uses (many, some, most, may, officials say): leaving one out "
    "changes the claim, and a shorter post is better than an overstated one. The post must {limit_sentence}. "
    "Write it in the publication's voice, following the guidelines.\n\n{guidelines}"
)
HASHTAGS_PROPOSED = (
    "\n\nHashtags matter (Ryan, 2026-11-20: a good hashtag is worth more than a few words of the text), but only a hashtag people actually use on X reaches anyone. Put up to {candidates} candidates "
    "in `hashtags`: short hashtags (one word or a short CamelCase phrase, at most {length} characters, no spaces) that a reader would search for to find a Story like this, "
    "grounded in what the Story says. Prefer the terms people use for the topic, a product, a field or an event over the Story's own coined phrases; the Story's concepts, when given, are context for that, "
    "not a list to copy. Their activity on X is checked afterwards and the best are kept, so offer a range from broad to specific. The text limit above already leaves room for a hashtag, so keep `text` "
    "within it. Never write a hashtag in `text`."
)
HASHTAGS_NONE = "\n\nReturn an empty `hashtags` list."
#: How far under the limit the draft is told to stay when hashtags are proposed: the model cannot count X's weight exactly, and a post over the limit is blocked.
COUNTING_MARGIN = 20
SCHEMA = {
    "type": "json_schema", "name": "announcement_draft", "strict": True,
    "schema": {"type": "object", "additionalProperties": False, "required": ["hashtags", "text"],
               "properties": {"hashtags": {"type": "array", "items": {"type": "string"}}, "text": {"type": "string"}}},
}


class DraftRefused(RuntimeError):
    """A draft cannot even be tried (for example the publication has no writing guidelines). Nothing was drafted."""


@dataclass
class Draft:
    text: str   # the words as posted: the drafted text, then the chosen hashtags
    link: str
    model: str
    checks: list[dict[str, Any]] = field(default_factory=list)
    hashtags: list[str] = field(default_factory=list)
    redrafts: int = 0   # 1 when the first draft ran over the limit and this is the second try
    shape: PostShape = X_SHAPE

    @property
    def post(self) -> str:
        return compose(self.text, self.link)

    @property
    def weight(self) -> int:
        return self.shape.weigh(self.post)

    @property
    def passed(self) -> bool:
        return all(check["passed"] for check in self.checks)

    @property
    def failures(self) -> list[str]:
        return [message for check in self.checks if not check["passed"] for message in check["problems"]]


def story_source(story: StoryFacts) -> str:
    """The Story's own text: the only source the fact check has."""
    return "\n\n".join(part for part in (story.title, story.dek, story.summary, story.body) if part)


#: Told to the drafter when the account already said something about this subject (``previous_said``): the check that follows holds the draft to it.
PREVIOUS = ("\n\nThis account already said the following about the same subject. Do not open the way it did and do not repeat any of its sentences; say what is new in this Story:\n"
            "{previous}")


def prompt(story: StoryFacts, guidelines: str, learned: str = "", concepts: list[str] | None = None, *, propose: bool = False, previous: str = "", shape: PostShape = X_SHAPE) -> tuple[str, str]:
    """``learned`` is what people's edits taught (``learned_examples.Read.prompt``): it goes after the guidelines, so a rule in them still outranks an example.
    ``propose`` asks for hashtag candidates (only when their activity can be counted); ``concepts`` are the Story's own, given as context for them."""
    # A hashtag takes room from the words, and the model counts weight loosely: the limit it is given leaves room for the longest hashtag allowed and a margin,
    # so whichever is chosen still fits and the words need not be squeezed (squeezed words drop qualifiers, which the facts check then refuses; PPY-1dd783).
    limit = shape.draft_weight - shape.weigh(" #" + "x" * MAX_TAG_LENGTH) - COUNTING_MARGIN if propose else shape.draft_weight
    system = SYSTEM.format(display_name=shape.display_name, limit_sentence=shape.limit_sentence.format(limit=limit), guidelines=guidelines) + (f"\n\n{learned}" if learned else "") + (PREVIOUS.format(previous=previous) if previous else "")
    system += HASHTAGS_PROPOSED.format(candidates=MAX_CANDIDATES, length=MAX_TAG_LENGTH) if propose else HASHTAGS_NONE
    content: dict[str, Any] = {"title": story.title, "dek": story.dek, "summary": story.summary}
    if propose and concepts:
        content["concepts"] = list(concepts)
    return system, json.dumps(content, ensure_ascii=False)


def with_hashtags(text: str, chosen: list[str]) -> str:
    return f"{text} {' '.join(chosen)}" if chosen else text


def choose_hashtags(answer: Mapping[str, Any], activity: Activity | None, *, room: int | None = None, shape: PostShape = X_SHAPE) -> tuple[list[str], dict[str, Any] | None]:
    """``(the hashtags to post, the record of the choice)``. The draft's candidates are counted (once each), the ones with real activity are chosen (``hashtags.choose_by_activity``), and the record says what
    was counted and chosen (``hashtags.hashtag_check``); ``None`` when there was nothing to count. ``room`` is the weight left after the drafted words: a hashtag that does not fit is left off (it is
    optional, so it never fails the post)."""
    candidates = candidates_from((answer or {}).get("hashtags"))
    if activity is None or not candidates:
        return [], None
    counts = activity.counts(candidates)
    fitting: list[str] = []
    for tag in choose_by_activity(counts):
        cost = shape.weigh(f" {tag}")
        if room is None or cost <= room:
            fitting.append(tag)
            room = None if room is None else room - cost
    return fitting, hashtag_check(candidates, counts, fitting, activity.error)


def sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


ADDRESS_IN_AN_ERROR = re.compile(r"https?://\S+|www\.\S+")
SECRET_SHAPED_RUN = re.compile(r"\b(?:Bearer\s+)?[A-Za-z0-9_\-]{24,}\b")
UNCHECKED_MESSAGE_LENGTH = 90


def why_unchecked(claim_row: Mapping[str, Any]) -> str:
    """The kind of error that left a claim unchecked and a short message, for editors to read: no addresses, nothing shaped like a key, and none of the prompt."""
    reasons = [str(reason) for reason in claim_row.get("reasons") or []]
    if fact_check.NO_JUDGE in reasons:
        return "no model judge was available"
    failure = next((reason for reason in reasons if reason.startswith(f"{fact_check.JUDGE_FAILED}:")), "")
    detail = failure[len(fact_check.JUDGE_FAILED) + 1:].strip()
    kind, _, message = detail.partition(":")
    message = SECRET_SHAPED_RUN.sub("[removed]", ADDRESS_IN_AN_ERROR.sub("[address]", message)).strip()
    shortened = message[:UNCHECKED_MESSAGE_LENGTH].rstrip() + ("..." if len(message) > UNCHECKED_MESSAGE_LENGTH else "")
    return f"the judge failed with {kind.strip()}" + (f": {shortened}" if shortened else "") if kind.strip() else "the judge could not answer"


def check_draft(text: str, link: str, story: StoryFacts, *, judge: fact_check.Judge, rule_lane: RuleLane | None = None, hashtags: list[str] | None = None,
                hashtag_record: dict[str, Any] | None = None, previous: previous_said.Said | None = None, shape: PostShape = X_SHAPE) -> list[dict[str, Any]]:
    """Every check's result: ``{"name", "passed", "problems": [plain words]}``. All checks run, so an editor sees every problem at once.
    ``text`` is the drafted words; the chosen ``hashtags`` count toward the length and are not claims; ``hashtag_record`` is the record of how they were chosen.
    ``previous`` is the account's previous sent Delivery about the same subject: when there is one, ``repeats`` fails a draft that opens the way it did or repeats a sentence of it."""
    checks: list[dict[str, Any]] = []
    over = shape.too_long_by(compose(with_hashtags(text, hashtags or []), link))
    checks.append({"name": "length", "passed": over == 0, "problems": [f"Too long for {shape.display_name} by {over} characters"] if over else []})
    markup = [f"A post may not invent {found}: it is not in the Story"for found in live_markup(text, story_source(story))]
    if re.search(r"https?://|www\.", text):
        markup.append("The draft has its own link; the announcement adds the Story's link")
    checks.append({"name": "markup", "passed": not markup, "problems": markup})
    if hashtag_record is not None:
        checks.append(hashtag_record)
    if previous is not None:
        said = previous_said.problems(text, previous)
        checks.append({"name": "repeats", "passed": not said, "problems": said})
    if rule_lane is not None:
        problems = rule_lane(text)
        checks.append({"name": "rules", "passed": not problems, "problems": problems})
    claims = [{"claim": sentence, "sources": ["story"]} for sentence in sentences(text)]
    if claims:
        report = fact_check.check_claims(claims, {"story": story_source(story)}, judge=judge, titles={"story": story.title}, prose=True)
        held = [row for row in report["claims"] if row["verdict"] != fact_check.VERIFIED]
        problems = [f"This claim is not in the Story: {row['claim']}" if row["verdict"] != fact_check.UNCHECKED else f"This claim could not be checked ({why_unchecked(row)}): {row['claim']}" for row in held]
    else:
        problems = ["The draft is empty"]
    checks.append({"name": "facts", "passed": not problems, "problems": problems})
    return checks


def draft_announcement(story: StoryFacts, link: str, *, guidelines: str, llm: Llm, judge: fact_check.Judge, rule_lane: RuleLane | None = None,
                       model: str = DEFAULT_LLM_MODEL, learned: str = "", hashtags: list[str] | None = None,
                       activity: Callable[[str], int] | None = None, previous: previous_said.Said | None = None, shape: PostShape = X_SHAPE) -> Draft:
    """One model call, then every check. Returns the draft with its checks; it is posted only when ``passed``. ``hashtags`` are the Story's own concepts
    (``hashtags.story_hashtags``), context for the hashtags the draft proposes. ``activity`` counts a hashtag's posts on X over the last seven days (it raises when it cannot); without it
    no hashtag is asked for or posted. ``previous`` is the account's previous sent Delivery about the same subject (``previous_said``): the draft is told it and checked against it."""
    if not guidelines.strip():
        raise DraftRefused("This publication has no writing guidelines, so there is no voice to draft in. Save them with papyrus guidelines save-revision --kind writing.")
    system, user = prompt(story, guidelines, learned, hashtags, propose=activity is not None, previous=previous.text if previous else "", shape=shape)
    counter = Activity(activity) if activity is not None else None   # one per draft: the retry never counts a hashtag again
    draft = _draft_once(story, link, system, user, llm=llm, judge=judge, rule_lane=rule_lane, model=model, activity=counter, previous=previous, shape=shape)
    over = _only_too_long(draft)
    unsupported = _only_unsupported(draft)
    repeated = _only_repeated(draft)
    broken_rules = _only_broken_rules(draft)
    if not over and not unsupported and not repeated and not broken_rules:
        return draft
    # The one retry: the same Story and rules, plus the model's own text and what was wrong with it (how far over it ran, or the sentences the Story does not support).
    feedback: dict[str, Any] = {"previousText": draft.text}
    if over:
        feedback.update(tooLongBy=over, instruction=f"Your previous text was {over} too long for {draft.shape.display_name}. Write it again, shorter, from the same Story.")
    if unsupported:
        feedback.update(unsupported=unsupported, instruction=(feedback.get("instruction", "") + " " if over else "") +
                        "These sentences of your previous text say more than the Story does. Write it again from the same Story, keeping its qualifiers and attributions.")
    if broken_rules:
        feedback.update(brokenRules=broken_rules, instruction=(feedback.get("instruction", "") + " " if "instruction" in feedback else "") +
                        "Your previous text breaks the publication's writing rules listed in brokenRules. Write it again from the same Story so that none is broken, and keep every claim in the Story.")
    if repeated:
        feedback.update(repeated=repeated, instruction=(feedback.get("instruction", "") + " " if "instruction" in feedback else "") +
                        "Your previous text repeats the account's earlier post. Write it again from the same Story, opening differently and with new sentences.")
    again = json.dumps({**json.loads(user), **feedback}, ensure_ascii=False)
    second = _draft_once(story, link, system, again, llm=llm, judge=judge, rule_lane=rule_lane, model=model, activity=counter, previous=previous, shape=shape)
    second.redrafts = 1
    return second


def _draft_once(story: StoryFacts, link: str, system: str, user: str, *, llm: Llm, judge: fact_check.Judge, rule_lane: RuleLane | None, model: str,
                activity: Activity | None, previous: previous_said.Said | None = None, shape: PostShape = X_SHAPE) -> Draft:
    answer = llm(system, user, SCHEMA)
    text = str((answer or {}).get("text") or "").strip()
    chosen, record = choose_hashtags(answer or {}, activity, room=shape.draft_weight - shape.weigh(text), shape=shape)
    return Draft(text=with_hashtags(text, chosen), link=link, model=model, hashtags=chosen, shape=shape,
                 checks=check_draft(text, link, story, judge=judge, rule_lane=rule_lane, hashtags=chosen, hashtag_record=record, previous=previous, shape=shape))


def _only_unsupported(draft: Draft) -> list[str]:
    """The facts check's problems when it, and at most the length check, failed; empty otherwise. Any other failure (markup, a rule) is a person's to see."""
    failed = {check["name"] for check in draft.checks if not check["passed"]}
    if "facts" not in failed or not failed <= {"facts", "length"}:
        return []
    return [problem for check in draft.checks if check["name"] == "facts" for problem in check["problems"]]


def _only_repeated(draft: Draft) -> list[str]:
    """The repeats check's problems when it alone failed (a draft that is also too long or unsupported has more to fix than its opening); empty otherwise."""
    failed = {check["name"] for check in draft.checks if not check["passed"]}
    return [problem for check in draft.checks if check["name"] == "repeats" for problem in check["problems"]] if failed == {"repeats"} else []


def _only_broken_rules(draft: Draft) -> list[str]:
    """The copy edit's problems when it, and at most the length check, failed; empty otherwise (a draft with other failures goes to a person as it is)."""
    failed = {check["name"] for check in draft.checks if not check["passed"]}
    if "rules" not in failed or not failed <= {"rules", "length"}:
        return []
    return [problem for check in draft.checks if check["name"] == "rules" for problem in check["problems"]]


def _only_too_long(draft: Draft) -> int:
    """How far over the limit the draft runs when ``length`` failed and nothing but the facts check failed with it; 0 otherwise."""
    failed = {check["name"] for check in draft.checks if not check["passed"]}
    return draft.shape.too_long_by(draft.post) if "length" in failed and failed <= {"length", "facts"} else 0
