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
from papyrus_content.command_runner import InvalidArgument, StaffReads, StaleRevision  # noqa: E402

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


@when('the editor adds "{url}" titled "{title}" because "{why}" with {stars:d} stars')
def _add_rated(context, url, title, why, stars):
    context.answer = staff(context).reference_add(EDITOR, url=url, title=title, rationale=why, stars=stars)


@given('an editor signed in to a site with a section "{title}" where nobody has added "{url}"')
def _with_section(context, title, url):
    context.site = Site()
    context.site.sections = [{"id": "mom#security", "title": title, "enabled": True, "sortOrder": 1}]
    context.section_changes = []

    def change(client, **arguments):
        context.section_changes.append(arguments)
        context.site.row.update(curationSectionId="mom#security", updatedAt="2026-12-07T10:07:00Z")
        return {"ok": True, "changed": True, "sectionId": "mom#security"}

    import papyrus_content.reference_section as module
    original = module.set_reference_section
    module.set_reference_section = change
    context.add_cleanup(lambda: setattr(module, "set_reference_section", original))


@when('the editor files the new source "{url}" titled "{title}" because "{why}" with {stars:d} stars in the section "{section}"')
def _add_filed(context, url, title, why, stars, section):
    context.answer = staff(context).reference_add(EDITOR, url=url, title=title, rationale=why, stars=stars, section=section)


@when('the editor files the new source "{url}" titled "{title}" because "{why}" in the section "{section}"')
def _add_unknown_section(context, url, title, why, section):
    context.error = None
    try:
        staff(context).reference_add(EDITOR, url=url, title=title, rationale=why, section=section)
    except InvalidArgument as error:
        context.error = error


def _approval_sent(context) -> dict:
    assert [name for name, _ in context.site.sent] == ["IntakePendingReferences"], context.site.sent
    item = json.loads(context.site.sent[0][1]["input"])["items"][0]
    assert "approval" in item, item
    return item["approval"]


@then('the site was sent one request, which carried the approval, {stars:d} stars and the section "{section}"')
def _filed(context, stars, section):
    assert _approval_sent(context) == {"stars": stars, "section": section}
    assert context.section_changes == []   # no later call files it


@then('the answer\'s Reference is in the section "{title}" rated {stars:d} stars')
def _in_section(context, title, stars):
    card = context.answer["reference"]
    assert card["section"] == {"id": "mom#security", "title": title} and card["starRating"] == stars, card


@then('the add is refused because there is no section "{name}" and the site was sent nothing')
def _no_section(context, name):
    assert isinstance(context.error, InvalidArgument) and f"no section '{name}'" in str(context.error), context.error
    assert context.site.sent == []


@then("the answer says the capture is none and the prediction is pending")
def _pending_progress(context):
    assert (context.answer["intake"]["capture"], context.answer["intake"]["prediction"], context.answer["intake"]["continues"]) == ("none", "pending", True), context.answer["intake"]


@then("the answer says the intake continues on the site and that references show prints its progress")
def _says_continues(context):
    note = context.answer["intake"]["note"]
    assert "continue on the site" in note and "references show" in note, note


@given('an editor signed in to a site where an accepted Reference is in the section "{title}" with its text captured and its prediction made')
def _shown(context, title):
    context.site = Site(status="accepted")
    context.site.sections = [{"id": "mom#security", "title": title, "enabled": True, "sortOrder": 1}]
    context.site.row.update(curationSectionId="mom#security", captureState="full", predictedAcceptProbability=0.8)


@when("the editor shows the Reference")
def _show(context):
    context.answer = staff(context).reference_get(EDITOR, lineageId="ref")


@then('the card names the section "{title}"')
def _card_section(context, title):
    assert context.answer["reference"]["section"] == {"id": "mom#security", "title": title}, context.answer


@then("the card says the capture is full, the prediction is ready and nothing continues")
def _card_intake(context):
    intake = context.answer["reference"]["intake"]
    assert (intake["capture"], intake["prediction"], intake["continues"]) == ("full", "ready", False), intake


@when('the command line is given "{line}"')
def _line(context, line):
    from papyrus_content.command_grammar import CommandLineError, Run, parse_command
    from papyrus_content.grammar_cli import cli_runnable

    context.parsed, context.refusal = None, None
    try:
        context.parsed = parse_command(line.split(), runnable=cli_runnable, cli=True)
    except CommandLineError as error:
        context.refusal = str(error)


@then('the add is sent to the site with {stars:d} stars and the section "{section}"')
def _parsed(context, stars, section):
    assert context.parsed is not None and context.parsed.verb.route == "references:add", context.refusal
    assert context.parsed.arguments["stars"] == stars and context.parsed.arguments["section"] == section and "rating" not in context.parsed.arguments, context.parsed.arguments


@then("the command line is refused saying --rating is not available and --stars rates it")
def _retired(context):
    assert context.parsed is None and "'--rating' is not available" in context.refusal and "--stars rates it" in context.refusal, context.refusal


@then("the Reference is created and approved")
def _created(context):
    assert (context.answer["created"], context.answer["approved"], context.answer["reference"]["curationStatus"]) == (True, True, "accepted"), context.answer


@then("the answer says the source is manual")
def _manual(context):
    assert context.answer["source"] == "manual"


@then("the site was sent one request, which carried the approval")
def _only_accept(context):
    assert _approval_sent(context) == {}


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


@then("the site was sent one request, which carried the approval and {stars:d} stars")
def _rated(context, stars):
    assert _approval_sent(context) == {"stars": stars}


@then("the answer's Reference is accepted and rated {stars:d} stars")
def _accepted_rated(context, stars):
    card = context.answer["reference"]
    assert (card["curationStatus"], card["starRating"]) == ("accepted", stars), card


@given('an editor signed in to a site where "{url}" is already an accepted Reference')
def _accepted(context, url):
    context.site = Site(status="accepted")
    context.site.intake_answer = {"ok": True, "references": [{"id": "ref-v1", "lineageId": "ref", "curationStatus": "accepted", "created": False, "matchedBy": ["sourceUri"]}]}


@then("the site was asked to rate it {stars:d} stars after the intake")
def _rated_after(context, stars):
    assert [name for name, _ in context.site.sent] == ["IntakePendingReferences", "AgentReferenceStars"], context.site.sent
    assert context.site.sent[1][1]["stars"] == stars


@then("the answer says the source was not approved by this add")
def _not_approved(context):
    assert context.answer["approved"] is False and context.answer["created"] is False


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
    staff(context).reference_reject(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision=REVISION, decision="reject", note=note, reasonCode=code)


@then('the site records the reason code "{code}"')
def _code(context, code):
    assert context.site.sent[-1][1]["reasonCode"] == code


@then("an unknown reason code is refused")
def _unknown_code(context):
    try:
        staff(context).reference_reject(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision=REVISION, decision="reject", note="x", reasonCode="because")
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
        staff(context).reference_clear_rating(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision="2026-01-01T00:00:00Z")
    except StaleRevision as error:
        context.error = error


@then("the change is refused as a stale revision and the rating stays")
def _stale_stays(context):
    assert isinstance(context.error, StaleRevision) and context.site.row["starRating"] == 3


@when("the editor clears its rating with the revision they read")
def _clear(context):
    context.answer = staff(context).reference_clear_rating(EDITOR, lineageId="ref", expectedCurrentVersionId="ref-v1", expectedRevision=REVISION)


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
