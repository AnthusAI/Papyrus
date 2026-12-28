"""The checks of a translation, block by block, and what each finding may make the machine do (PPY-843a7c).

Two checks per block, both Humanus:

* **faithfulness**: the translated block against its source block with the ``translation-faithfulness`` pack: the parity rules (structure,
  links, citations, directives, numbers as values, names, glossary, quotations, emphasis, hedges, attributions) and the bilingual judge
  (span-level, quoting both sides, repeated passes must agree). Findings have category ``faithfulness``; at error severity they block the agent's
  ``done`` until it has fixed them or, where the rule allows, dismissed them with a reason.
* **copy edit**: the translated block alone with the language's own policies (typography, translationese, AI-writing tells, house words).

What a finding may do (the agent loop, ``engine``; PPY-ca4f1e):

* a finding with a certain repair (a ``replacement`` from a typography rule, a fixed attribute put back) is applied by code (:func:`apply_fixes`),
  and the block is checked against the source again;
* a faithfulness finding at error severity is shown to the translator agent, which fixes the block or, unless the rule is a structural invariant
  (``engine.INVARIANT_POLICIES``), dismisses the finding with a reason; its ``done`` is not accepted while one is neither;
* any other finding blocks only when its rule has been measured right about nine times in ten on held-out examples in that
  language (Ryan, 2026-11-13; ``evidence.precision`` on the policy); below that, and while unmeasured, it is advice only.

A block a person corrected (``owner: human``) is never rewritten: its findings are advice only.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Sequence

import humanus

REWRITE_PRECISION_BAR = 0.9   # Ryan, 2026-11-13 (decision 5): a rule drives rewrites at about nine in ten correct on held-out examples, per language
FAITHFULNESS_PACK = "translation-faithfulness"
SEVERITY_ORDER = ("error", "warn", "info")
CATEGORY_BY_PACK_PREFIX = (("typography", "typography"), ("word-choice", "typography"), ("translationese", "translationese"),
                           ("ai-writing-tells", "slop"), ("initialisms", "initialisms"), ("register", "register"))


@dataclass(frozen=True)
class Finding:
    category: str            # faithfulness | typography | translationese | slop | house
    policy: str
    severity: str
    status: str              # violation | review
    message: str
    excerpt: str
    source_excerpt: str = ""
    replacement: str | None = None
    span: tuple[int, int] | None = None   # UTF-16 offsets in the block
    drives_rewrite: bool = False

    def key(self) -> tuple[str, str]:
        """What makes two findings the same problem across rewrites of a block: a faithfulness finding is about a place in the source (which a
        rewrite does not change), any other finding about its words in the translation."""
        side = self.source_excerpt if self.category == "faithfulness" else self.excerpt
        return (self.policy, re.sub(r"\s+", " ", side).strip())

    def payload(self) -> dict[str, Any]:
        out = {"category": self.category, "policy": self.policy, "severity": self.severity, "status": self.status, "message": self.message,
               "excerpt": self.excerpt}
        if self.source_excerpt:
            out["sourceExcerpt"] = self.source_excerpt
        if self.replacement is not None:
            out["replacement"] = self.replacement
        if self.drives_rewrite:
            out["drivesRewrite"] = True
        return out


# Papyrus's own rules on top of Humanus's name findings (reconsider_name_findings). A change to them re-checks stored results.
NAME_RULES_VERSION = "2"
NAME_POLICIES = frozenset({"names", "names-adapted"})

#: Initialisms that languages write their own way (TV is televisión and 电视, UN is ONU and 联合国, ID is identificación and 身份): Humanus's ``names`` check reads
#: them as names that must stay as written, which holds a correct translation. A missing one is reported as ``names-adapted`` advice instead, which the bilingual
#: judge and the glossary settle; a publication that keeps one as written puts it in the glossary as do-not-translate.
INITIALISMS_WITH_LOCAL_FORMS = frozenset({"TV", "UN", "ID", "CEO", "GDP", "DNA", "NATO", "WHO", "IMF", "HIV", "AIDS", "UFO", "ATM", "IQ", "UV"})


def reconsider_name_findings(raw_findings: Iterable[Mapping[str, Any]], *, target: str, target_language: str, glossary) -> list[dict[str, Any]]:
    """Humanus's name findings, kept only where a real name was lost (2026-11-24 production review: 80 of 111 held translations cited a name the
    translation had right). A name finding is dropped when the glossary's approved form of it is in the translation ("AIs" is "IA": the glossary
    check owns glossary terms, and the names check never contradicts it), or when the name's core is (a leading title is translated:
    "Representative Nick LaLota" is "el representante Nick LaLota"). A missing initialism that languages write their own way is the
    ``names-adapted`` advice, not an error. Every other finding passes through unchanged."""
    reader = humanus.resolve_language(target_language)
    entries = tuple(getattr(glossary, "entries", ()) or ())
    reconsidered: list[dict[str, Any]] = []
    for raw in raw_findings:
        raw = dict(raw)
        name = ((raw.get("source") or {}).get("excerpt") or "").strip()
        if raw.get("policyId") not in NAME_POLICIES or not name:
            reconsidered.append(raw)
            continue
        target_unit = raw.get("excerptText") or raw.get("excerpt") or target
        if _glossary_form_present(name, entries, target_unit, reader) or _core_name_present(name, target_unit, reader):
            continue
        if raw["policyId"] == "names" and _acronym_singular(name) in INITIALISMS_WITH_LOCAL_FORMS:
            raw.update(policyId="names-adapted", detectorId="names-adapted", severity="warn",
                       message=(f"The name “{name}” is missing from the translation as written. If {target_language} has an established form of it, that is "
                                "right; if not, the name was lost. The glossary lists the approved forms."))
        reconsidered.append(raw)
    return reconsidered


NAME_CONNECTORS = frozenset({"of", "for", "the", "and", "on", "in", "to", "de", "del", "la", "el", "y", "et", "und", "der", "van", "von", "&"})
NAME_WORD = re.compile(r"[^\W_][\w'’-]*(?:\.[^\W_][\w'’-]*)*|&")


def _name_words(text: str) -> list[tuple[str, int, int]]:
    return [(match.group(), match.start(), match.end()) for match in NAME_WORD.finditer(text)]


def _capitalised(word: str) -> bool:
    return word[:1].isupper()


def names_around(source: str, start: int, end: int) -> list[str]:
    """The proper names of the source text that contain the span ``start:end``, longest first: a run of capitalised words that may hold short connecting words
    ("Centre for the Governance of AI"), trimmed so it neither starts nor ends on a connecting word, and longer than the span itself."""
    words = _name_words(source)
    inside = [index for index, (_, word_start, word_end) in enumerate(words) if word_start < end and start < word_end]
    if not inside:
        return []
    first, last = inside[0], inside[-1]
    while first > 0 and (_capitalised(words[first - 1][0]) or words[first - 1][0] in NAME_CONNECTORS):
        first -= 1
    while last + 1 < len(words) and (_capitalised(words[last + 1][0]) or words[last + 1][0] in NAME_CONNECTORS):
        last += 1
    names: list[str] = []
    for low in range(first, inside[0] + 1):
        for high in range(last, inside[-1] - 1, -1):
            if words[low][0] in NAME_CONNECTORS or words[high][0] in NAME_CONNECTORS:
                continue
            if not (_capitalised(words[low][0]) and _capitalised(words[high][0])):
                continue
            name = source[words[low][1]:words[high][2]]
            if len(name) > end - start and name not in names:
                names.append(name)
    return sorted(names, key=len, reverse=True)


def reconsider_glossary_findings(raw_findings: Iterable[Mapping[str, Any]], *, source: str, target: str) -> list[dict[str, Any]]:
    """A glossary finding is dropped when the term it names stands inside a proper name of the source ("AI" in "Centre for the Governance of AI") and the translation
    keeps that whole name as written: a name kept in its own language is not the term, so the glossary has nothing to say about it. Every other finding passes through."""
    kept: list[dict[str, Any]] = []
    for raw in raw_findings:
        span = (raw.get("source") or {}).get("span") or {}
        if raw.get("policyId") != "glossary" or span.get("start") is None or span.get("end") is None:
            kept.append(raw)
            continue
        target_unit = raw.get("excerptText") or raw.get("excerpt") or target
        if any(name in target_unit for name in names_around(source, span["start"], span["end"])):
            continue
        kept.append(raw)
    return kept


def _contains_phrase(text: str, forms: Iterable[str], reader, case_sensitive: bool = True) -> bool:
    forms = tuple(form for form in forms if form)
    return bool(forms) and reader.phrase_pattern(forms, case_sensitive).search(text) is not None


def _acronym_singular(name: str) -> str:
    """An acronym without its plural s ("IDs" is "ID"), which is how most languages write the plural; any other name as it is."""
    if name.endswith("s") and len(name) > 2 and name[:-1].isalpha() and name[:-1].isupper():
        return name[:-1]
    return name


def _glossary_form_present(name: str, entries: Sequence[Mapping[str, Any]], target_unit: str, reader) -> bool:
    """Whether the glossary has an entry for this name (as written, without an acronym's plural s, or with the full stop a name loses before a
    hyphen: "U.S" in "U.S-based") and the translation uses one of the entry's approved forms."""
    spellings = {name, _acronym_singular(name), name + "."}
    for entry in entries:
        case_sensitive = bool(entry.get("caseSensitive"))
        term = entry.get("term") or ""
        if not (term in spellings if case_sensitive else term.lower() in {spelling.lower() for spelling in spellings}):
            continue
        approved = (term,) if entry.get("doNotTranslate") else (*(entry.get("translations") or ()), *(entry.get("variants") or ()))
        if _contains_phrase(target_unit, approved, reader, case_sensitive):
            return True
    return False


def _shaped_word(word: str) -> bool:
    """A word whose shape says it is a name (Humanus's rule): an acronym (METR), a capital inside (LaLota, OpenAI), or letters with digits (GPT-6)."""
    letters = [c for c in word if c.isalpha()]
    if len(letters) >= 2 and all(c.isupper() for c in letters):
        return True
    if any(c.isupper() for c in word[1:]) and any(c.islower() for c in word):
        return True
    return any(c.isdigit() for c in word) and bool(letters)


def _core_name_present(name: str, target_unit: str, reader) -> bool:
    """Whether a name of several words is kept without its leading words, a title or descriptor the translation may translate ("Representative",
    "Senator"): its last two words (its last word, for a two-word name) are in the translation as written. A leading word shaped like a name
    ("OpenAI Codex") is part of the name, never a title."""
    words = name.split()
    if len(words) < 2:
        return False
    core = words[-1:] if len(words) == 2 else words[-2:]
    if any(_shaped_word(word) for word in words[: len(words) - len(core)]):
        return False
    return _contains_phrase(target_unit, (" ".join(core),), reader)


def category_map(pack_names: Iterable[str]) -> dict[str, str]:
    """policy id -> category, from the Humanus starter packs a site's language policies come from."""
    out: dict[str, str] = {}
    for name in pack_names:
        category = next((value for prefix, value in CATEGORY_BY_PACK_PREFIX if name.startswith(prefix)), "house")
        for policy in humanus.builtin_pack(name)["policies"]:
            out.setdefault(policy["id"], category)
    return out


def starter_pack(language: str, register: str | None = None) -> dict[str, Any]:
    """The pack a site checks text in ``language`` with when its policies are the language's starter packs (``editorial_languages``), and the
    pack of its ``register`` when it chose one (``usted``)."""
    from ..editorial_languages import register_pack_for, starter_packs_for

    names = starter_packs_for(language) + tuple(name for name in (register_pack_for(language, register),) if name)
    policies = [policy for name in names for policy in humanus.builtin_pack(name)["policies"]]
    version = hashlib.sha256(json.dumps({"names": names, "policies": policies}, sort_keys=True).encode()).hexdigest()[:12]
    return {"schemaVersion": 1, "packId": "papyrus-starters", "version": f"{language}-starters-{version}", "language": language, "policies": policies,
            "papyrusStarterPacks": list(names)}


def pack_fingerprint(pack: Mapping[str, Any]) -> str:
    return f"{pack['packId']}@{pack['version']}"


def _precise(policy: Mapping[str, Any]) -> bool:
    precision = (policy.get("evidence") or {}).get("precision")
    return isinstance(precision, (int, float)) and precision >= REWRITE_PRECISION_BAR


class BlockChecker:
    """Runs the two checks on one block. The judge is the run's model; the copy-edit pack is the site's pack for the language."""

    def __init__(self, *, source_language: str, target_language: str, glossary, copy_edit_pack: Mapping[str, Any], judge: Callable | None,
                 lanes: Mapping[str, bool], decision_model: Any = None, notes: Sequence[str] = ()):
        self.source_language, self.target_language = source_language, target_language
        self.glossary = glossary
        self.copy_edit_pack = dict(copy_edit_pack)
        self.copy_edit_pack.pop("papyrusStarterPacks", None)
        self.categories = category_map(copy_edit_pack.get("papyrusStarterPacks") or [])
        self.precise = {policy["id"] for policy in copy_edit_pack["policies"] if _precise(policy)}
        self.faithfulness_pack = humanus.builtin_pack(FAITHFULNESS_PACK)
        self.judge = judge
        #: The site's translation notes for the language (its writing overlay's register, tone and wording): the lines the translator is given. The
        #: bilingual judge reads them too, so a rendering they permit (an equivalent for a pun or an idiom) is not held as a mistranslation.
        self.notes = tuple(notes)
        self.lanes = dict(lanes)
        self.decision_model = decision_model

    @property
    def versions(self) -> dict[str, str]:
        """Everything a stored check result depends on besides the two texts."""
        return {"humanus": humanus.__version__ if hasattr(humanus, "__version__") else _humanus_version(),
                "faithfulnessPack": pack_fingerprint(self.faithfulness_pack), "copyEditPack": pack_fingerprint(self.copy_edit_pack),
                "glossary": self.glossary.version, "sourceLanguagePack": humanus.resolve_language(self.source_language).version,
                "targetLanguagePack": humanus.resolve_language(self.target_language).version,
                "lanes": ",".join(sorted(name for name, on in self.lanes.items() if on)),
                "nameRules": NAME_RULES_VERSION,
                **({"translationNotes": hashlib.sha256("\n".join(self.notes).encode("utf-8")).hexdigest()[:16]} if self.notes else {})}

    def faithfulness(self, source: str, target: str) -> tuple[list[Finding], dict[str, Any]]:
        request = {"schemaVersion": 1, "content": {"text": target, "format": "markdown", "language": self.target_language},
                   "source": {"text": source, "format": "markdown", "language": self.source_language},
                   "glossary": self.glossary.humanus(self.glossary.entries_in([source], self.source_language)),
                   **({"translationNotes": list(self.notes)} if self.notes else {}),
                   "pack": self.faithfulness_pack, "options": {"lanes": {"rules": False, "classifier": False, "parity": True, "judge": True}}}
        result = humanus.check(request, decision_model=None, bilingual_judge=self.judge)
        judge = result["lanes"].get("judge") or {}
        if judge.get("status") != "ran":
            raise JudgeUnavailable(f"the bilingual judge did not run: {judge.get('reason') or judge.get('status')}")
        return [self._finding(f, "faithfulness") for f in self._reconsider_names(result["findings"], source, target)], result["lanes"]

    def parity(self, source: str, target: str) -> tuple[list[Finding], dict[str, Any]]:
        """The parity rules alone (numbers, links, citations, code, directives, structure and the glossary) of ``target`` against ``source``, with no
        bilingual judge: no model is called. This is what a person's finished copy is checked with (``import_copy``)."""
        request = {"schemaVersion": 1, "content": {"text": target, "format": "markdown", "language": self.target_language},
                   "source": {"text": source, "format": "markdown", "language": self.source_language},
                   "glossary": self.glossary.humanus(self.glossary.entries_in([source], self.source_language)),
                   "pack": self.faithfulness_pack, "options": {"lanes": {"rules": False, "classifier": False, "parity": True, "judge": False}}}
        result = humanus.check(request, decision_model=None)
        return [self._finding(f, "faithfulness") for f in self._reconsider_names(result["findings"], source, target)], result["lanes"]

    def _reconsider_names(self, raw_findings: Sequence[Mapping[str, Any]], source: str, target: str) -> list[dict[str, Any]]:
        glossary_checked = reconsider_glossary_findings(raw_findings, source=source, target=target)
        return reconsider_name_findings(glossary_checked, target=target, target_language=self.target_language, glossary=self.glossary)

    def faithfulness_document(self, source: str, target: str) -> tuple[list[Finding], dict[str, Any]]:
        """The whole translated body against the whole source with the parity rules only (the judge has read every block already): the
        structure, links and directives of the document as a whole."""
        findings, lanes = self.parity(source, target)
        document_wide = {"structure", "links", "citations", "code", "directives"}
        return [f for f in findings if f.policy in document_wide], lanes

    def copy_edit(self, target: str) -> tuple[list[Finding], dict[str, Any]]:
        request = {"schemaVersion": 1, "content": {"text": target, "format": "markdown", "language": self.target_language},
                   "pack": self.copy_edit_pack,
                   "options": {"lanes": {"rules": bool(self.lanes.get("rules", True)), "classifier": bool(self.lanes.get("classifier", False))}}}
        result = humanus.check(request, decision_model=self.decision_model if self.lanes.get("classifier") else None)
        return [self._finding(f, self.categories.get(f["policyId"], "house")) for f in result["findings"]], result["lanes"]

    def _finding(self, raw: Mapping[str, Any], category: str) -> Finding:
        span = raw.get("span") or {}
        faithful = category == "faithfulness"
        drives = (faithful and raw["severity"] == "error") or (not faithful and raw["policyId"] in self.precise)
        return Finding(category=category, policy=raw["policyId"], severity=raw["severity"], status=raw["status"], message=raw["message"],
                       excerpt=raw.get("excerpt") or "", source_excerpt=(raw.get("source") or {}).get("excerpt") or "",
                       replacement=raw.get("replacement"), span=(span.get("start"), span.get("end")) if span else None,
                       drives_rewrite=drives and raw.get("replacement") is None)


class JudgeUnavailable(RuntimeError):
    """The bilingual judge did not run on a block: a translation is never checked without it."""


def _humanus_version() -> str:
    from importlib.metadata import version

    return version("humanus")


def apply_fixes(text: str, findings: Iterable[Finding]) -> tuple[str, int]:
    """``text`` with every certain repair applied (a finding's ``replacement`` over its span), from the end so earlier spans stay valid;
    overlapping repairs after the first are left for the next round. Returns the text and the number applied."""
    from humanus.check import Utf16Offsets

    offsets = Utf16Offsets(text)
    chosen: list[tuple[int, int, str]] = []
    for finding in sorted((f for f in findings if f.replacement is not None and f.span), key=lambda f: f.span[0], reverse=True):
        start, end = offsets.to_index(finding.span[0]), offsets.to_index(finding.span[1])
        if chosen and end > chosen[-1][0]:
            continue
        chosen.append((start, end, finding.replacement))
    for start, end, replacement in chosen:
        text = text[:start] + replacement + text[end:]
    return text, len(chosen)


_CLOSING_EMPHASIS = re.compile(r"(?<=[^\s*_])([\.,:;!?。，：；！？、）」』》”’]+)(\*\*|\*|__|_)(?=\w)")


def closing_emphasis(text: str, spaced: bool) -> str:
    """Emphasis that closes after punctuation and runs straight into a word does not render (CommonMark's flanking rule: the translation
    experiment's ``**7 月 9 日：**Hugging Face``). The punctuation moves outside the emphasis; a language written with spaces also gets a
    space after it when the punctuation is a Latin one. A marker is a closer when an odd number of the same marker comes before it in the
    paragraph; an opener after punctuation (``他说，**重要**``) is left alone."""
    out, last = [], 0
    for match in _CLOSING_EMPHASIS.finditer(text):
        punctuation, marker = match.group(1), match.group(2)
        paragraph_start = text.rfind("\n\n", 0, match.start()) + 1
        before = text[paragraph_start:match.start()]
        if len(re.findall(re.escape(marker) if len(marker) == 2 else rf"(?<![*_]){re.escape(marker)}(?![*_])", before)) % 2 == 0:
            continue
        space = " " if spaced and punctuation[-1] in ".,:;!?" else ""
        out.append(text[last:match.start()] + f"{marker}{punctuation}{space}")
        last = match.end()
    return "".join(out) + text[last:]
