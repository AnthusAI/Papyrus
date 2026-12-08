"""papyrus references on the grammar (features_backend/references/reference-curation-grammar.feature). The handlers run against an in-memory site, the
same one the unit tests use; the command line runs through the grammar front end. No network, login or AWS."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content import concept_tags, grammar_cli  # noqa: E402
from papyrus_content.mcp_reference_curation_test import ADD, AGENT, EDITOR, Site, TagSite  # noqa: E402,F401
from papyrus_content.mcp_tools import InvalidArgument, StaffReads, StaleRevision  # noqa: E402

REVISION = "2026-12-07T10:00:00Z"


def staff(context) -> StaffReads:
    return StaffReads(context.site)


@given('an editor signed in to a site where nobody has added "{url}"')
def _nobody(context, url):
    context.site = Site()


@given('an editor signed in to a site where "{url}" is already a pending Reference')
def _pending(context, url):
    context.site = Site()
    context.site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "pending", "created": False, "matchedBy": ["sourceUri"]}]}


@given('an editor signed in to a site where a person rejected "{url}"')
def _rejected(context, url):
    context.site = Site(status="rejected")
    context.site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "rejected", "created": False, "matchedBy": ["sourceUri"]}]}


@when('the editor adds "{url}" titled "{title}" because "{why}"')
def _add(context, url, title, why):
    context.answer = staff(context).reference_add(EDITOR, url=url, title=title, rationale=why)


@when('the editor adds "{url}" titled "{title}" because "{why}" with a rating of {stars:d}')
def _add_rated(context, url, title, why, stars):
    context.answer = staff(context).reference_add(EDITOR, url=url, title=title, rationale=why, rating=stars)


@then("the Reference is created and approved")
def _created(context):
    assert (context.answer["created"], context.answer["approved"], context.answer["reference"]["curationStatus"]) == (True, True, "accepted"), context.answer


@then("the answer says the source is manual")
def _manual(context):
    assert context.answer["source"] == "manual"


@then("the site was asked to accept it and nothing else")
def _only_accept(context):
    assert [name for name, _ in context.site.sent] == ["IntakePendingReferences", "AgentReviewReference"]
    assert context.site.sent[1][1]["action"] == "accept"


@then("no new Reference is created and the pending one is approved")
def _existing(context):
    assert (context.answer["created"], context.answer["approved"], context.answer["reference"]["curationStatus"]) == (False, True, "accepted"), context.answer


@then("the Reference stays rejected")
def _stays(context):
    assert context.answer["reference"]["curationStatus"] == "rejected" and context.answer["approved"] is False
    assert [name for name, _ in context.site.sent] == ["IntakePendingReferences"]


@then("the answer says to use references approve to reverse that")
def _says(context):
    assert "references approve" in context.answer["problems"][0]


@then("the site was asked to accept it and then to rate it {stars:d} stars")
def _rated(context, stars):
    assert [name for name, _ in context.site.sent] == ["IntakePendingReferences", "AgentReviewReference", "AgentReferenceStars"]
    assert context.site.sent[2][1]["stars"] == stars


@given("an editor signed in to a site where a Reference has {total:d} characters of captured text")
def _text(context, total):
    context.site = Site(status="accepted")
    context.total = total
    context.text_calls = []


@when("the editor reads {length:d} characters of its text from offset {offset:d}")
def _read(context, length, offset):
    import papyrus_content.reference_text_read as module

    def read(client, lineage, *, offset, limit):
        end = min(context.total, offset + limit)
        return {"referenceId": "ref-v1", "url": "https://example.org/a", "source": "capture", "sourceKind": None, "capturedAt": None, "text": "abcdefghi"[offset:end],
                "totalCharacters": context.total, "offset": offset, "returnedCharacters": end - offset, "truncated": False, "flags": [],
                "nextOffset": end if end < context.total else None}

    original = module.read_reference_text
    module.read_reference_text = read
    context.add_cleanup(lambda: setattr(module, "read_reference_text", original))
    context.answer = staff(context).reference_read_text(EDITOR, lineageId="ref", offset=offset, length=length)


@then("the slice starts at offset {offset:d} and says the next offset is {following:d}")
def _slice(context, offset, following):
    assert context.answer["text"]["offset"] == offset and context.answer["text"]["nextOffset"] == following


@then("the command line prints the text after the lines that say where it came from")
def _printed(context):
    from papyrus_content.grammar.references import TEXT_RENDERERS

    lines = TEXT_RENDERERS["references read-text"](context.answer, {})
    assert lines[0].startswith("reference: ") and "next: --offset 6" in lines and lines[-2:] == ["---", "def"]


@given("an editor signed in to a site where an accepted Reference changed after the editor read it")
def _changed(context):
    context.site = Site(status="accepted")


@when('the editor puts it in the section "{section}" with the revision they read')
def _section(context, section):
    context.error = None
    try:
        staff(context).reference_set_section(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="2026-12-01T00:00:00Z", section=section)
    except StaleRevision as error:
        context.error = error


@then("the change is refused as a stale revision and nothing is written")
def _refused(context):
    assert isinstance(context.error, StaleRevision) and context.site.sent == []


@given('an editor signed in to a site with an accepted Concept "{node_key}"')
def _concept(context, node_key):
    context.site = Site(status="accepted")
    context.relation = {"id": "rel-1", "relationState": "current", "metadata": json.dumps({"kind": "reference.concept"})}
    context.tagged = False
    outcomes = iter(["write", "exists"])
    originals = (concept_tags.tag_with_concepts, concept_tags.current_reference, concept_tags.resolve_concept_exact, concept_tags._existing_tag)
    concept_tags.tag_with_concepts = lambda client, kind, target, concepts, **kw: {"target": target, "concepts": [{"nodeKey": node_key, "outcome": next(outcomes)}]}
    concept_tags.current_reference = lambda client, target: {"id": "ref-v1", "lineageId": "ref"}
    concept_tags.resolve_concept_exact = lambda client, text, **kw: {"id": "n-v1", "lineageId": "n", "nodeKey": node_key}
    concept_tags._existing_tag = lambda client, state_kind, lineage, node: None if getattr(context, "removed", False) else context.relation
    context.add_cleanup(lambda: [setattr(concept_tags, name, value) for name, value in zip(("tag_with_concepts", "current_reference", "resolve_concept_exact", "_existing_tag"), originals)])
    context.tag_site = TagSite(context.relation)
    context.node_key = node_key


@when("the editor tags a Reference with it twice")
def _tag_twice(context):
    context.tag_answers = [staff(context).reference_link_concept(EDITOR, lineageId="ref", concept="city council") for _ in range(2)]


@then("the first answer says the tag was written and the second says it already exists")
def _written(context):
    assert [answer["outcome"] for answer in context.tag_answers] == ["write", "exists"]


@when("the editor removes the tag with a note")
def _untag(context):
    context.untag = concept_tags.untag_concept(context.tag_site, "reference", "ref", "city council", note="Not about the council")
    context.removed = True


@then("the site is asked to reject that tag with the note")
def _rejects(context):
    assert context.untag["outcome"] == "removed"
    assert context.tag_site.sent[0][1] == {"relationId": "rel-1", "decision": "reject", "note": "Not about the council"}


@then("removing it again says there was no tag")
def _absent(context):
    assert concept_tags.untag_concept(context.tag_site, "reference", "ref", "city council")["outcome"] == "absent"


@when('the editor rejects a Reference with the note "{note}" and the reason code "{code}"')
def _reject(context, note, code):
    staff(context).reference_decide(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision=REVISION, decision="reject", note=note, reasonCode=code)


@then('the site records the reason code "{code}"')
def _code(context, code):
    assert context.site.sent[-1][1]["reasonCode"] == code


@then("an unknown reason code is refused")
def _unknown_code(context):
    try:
        staff(context).reference_decide(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision=REVISION, decision="reject", note="x", reasonCode="because")
    except InvalidArgument:
        return
    raise AssertionError("an unknown reason code was accepted")


@given("an editor signed in to a site where an accepted Reference has three stars")
def _stars(context):
    context.site = Site(status="accepted", stars=3)


@when("the editor clears its rating with a stale revision")
def _clear_stale(context):
    context.error = None
    try:
        staff(context).reference_clear_stars(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="2026-01-01T00:00:00Z")
    except StaleRevision as error:
        context.error = error


@then("the change is refused as a stale revision and the rating stays")
def _stale_stays(context):
    assert isinstance(context.error, StaleRevision) and context.site.row["starRating"] == 3


@when("the editor clears its rating with the revision they read")
def _clear(context):
    context.answer = staff(context).reference_clear_stars(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision=REVISION)


@then("the Reference has no rating and is still accepted")
def _cleared(context):
    assert context.answer["reference"]["starRating"] is None and context.answer["reference"]["curationStatus"] == "accepted"


@when('a person runs the old command "{line}"')
def _old(context, line):
    out, err = io.StringIO(), io.StringIO()
    context.status = grammar_cli.run(line.split(), client=object(), out=out, err=err)
    context.err = err.getvalue()


@then('the command line says it is now "{words}"')
def _now(context, words):
    assert context.status == 2 and f"is now '{words}'" in context.err, context.err
