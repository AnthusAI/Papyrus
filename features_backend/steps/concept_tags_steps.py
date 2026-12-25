"""Tagging a story or a Reference with an existing concept (features_backend/knowledge/concept-tags.feature). A stand-in site; no network, login or AWS."""
from __future__ import annotations

import contextlib
import io
import json
import shlex
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import concept_tags_commands  # noqa: E402
from papyrus_content.concept_tags import audit_story_links  # noqa: E402
from test_concept_tags import Site  # noqa: E402

TARGETS = {"big": ("story", "item-big"), "reference-a": ("reference", "reference-a")}


def _relations(context) -> list[dict]:
    return list(context.site.tables.get("SemanticRelation", {}).values())


def _tag(context, kind: str, target: str, concept: str, extra: str = "") -> None:
    if kind == "reference":
        _tag_reference(context, target, concept)
        return
    from papyrus_content.command_grammar import CommandLineError, Run, parse_command, tokenize
    from papyrus_content.story_operations import Caller, Services, run_story_operation

    # `papyrus stories concepts link` is a grammar command that runs on the site: parse it as typed, then run the operation as the signed-in person.
    lineage = TARGETS.get(target, ("story", target))[1]
    context.failure = None
    context.out = context.err = ""
    try:
        parsed = parse_command(tokenize(f"stories concepts link {lineage} --concept {shlex.quote(concept)} {extra}".strip()))
        if not isinstance(parsed, Run):
            raise CommandLineError("this command was not run")
    except CommandLineError as error:
        context.failure = error
        return
    answer = run_story_operation("link_concept", dict(parsed.arguments), context.site, Caller(context.person, "editor-sub", "cli-session"), Services(clock=lambda: "2026-12-07T10:00:00Z"))
    if not answer.get("ok"):
        context.failure = ValueError(" ".join(error["message"] for error in answer["errors"]))
        return
    lines, warnings = [], []
    for row in answer["concepts"]:
        page = "public page" if row["publicPage"] else "no public page"
        lines.append("\t".join(["stories", "concepts-link", row["target"], str(row["nodeKey"]), row["name"], page, row["outcome"]]))
        if row.get("warning"):
            warnings.append(f"stories\tconcepts-link\twarning\t{row['warning']}")
    context.out, context.err = "\n".join(lines) + "\n", "\n".join(warnings) + "\n"


def _tag_reference(context, target: str, concept: str) -> None:
    """`papyrus references concepts link` is the grammar handler now: it answers with the tag row, which this prints in the tab-separated shape the Then steps read."""
    from papyrus_content.command_runner import Principal, StaffReads, ToolError

    context.failure = None
    context.out = context.err = ""
    try:
        answer = StaffReads(context.site).reference_link_concept(Principal("staff", context.person), lineageId=target, concept=concept)
    except ToolError as error:
        context.failure = error
        return
    row = answer["concept"]
    page = "public page" if row["publicPage"] else "no public page"
    context.out = "\t".join(["references", "concepts-link", answer["target"], str(row["nodeKey"]), row["name"], page, row["outcome"]]) + "\n"
    context.err = f"references\tconcepts-link\twarning\t{row['warning']}\n" if row.get("warning") else ""


@given('a site with a published article "A big story", an accepted Reference, and these concepts: an accepted "Voice Cloning" with a public page, an accepted "Unpublished idea" with none, accepted "Translation" concepts of three kinds, and a rejected "Spam"')
def _site(context):
    context.site = Site()
    context.nodes_before = json.dumps(context.site.tables["SemanticNode"], sort_keys=True)
    context.person = "Ada Example"


@given('the story "big" is already tagged with "Voice Cloning" under the older name "related_to"')
def _legacy(context):
    context.site.tables["SemanticRelation"] = {"legacy": {
        "id": "legacy", "relationState": "current", "predicate": "related_to", "subjectKind": "item", "subjectLineageId": "item-big", "objectKind": "semanticNode",
        "objectId": "editor_concept--voice-cloning-v1", "objectLineageId": "semantic-node-editor_concept--voice-cloning", "subjectStateKey": "item#item-big#current",
        "metadata": json.dumps({"kind": "item.concept"})}}


@given('the story "big" has a rejected tag for "Voice Cloning"')
def _rejected(context):
    _legacy(context)
    row = context.site.tables["SemanticRelation"]["legacy"]
    row.update({"predicate": "tagged_with", "relationState": "rejected", "subjectStateKey": "item#item-big#rejected"})
    context.before = json.dumps(context.site.tables["SemanticRelation"], sort_keys=True)


@when('a signed-in editor "{name}" tags the story "{slug}" with the concept "{concept}"')
def _story_tag(context, name, slug, concept):
    context.person = name
    _tag(context, "story", slug, concept)


@when('a signed-in editor "{name}" tags the story "{slug}" with "{concept}" passing the option "{extra}"')
def _story_tag_extra(context, name, slug, concept, extra):
    context.person = name
    _tag(context, "story", slug, concept, extra)


@when('a signed-in editor "{name}" tags the Reference "{target}" with "{concept}"')
def _reference_tag(context, name, target, concept):
    context.person = name
    _tag(context, "reference", target, concept)


@when('an editor audits the links of the story "{slug}"')
def _audit(context, slug):
    context.findings = audit_story_links(context.site, [TARGETS[slug][1]])


@then('the tagging succeeds and prints "{outcome}" for "{name}" with{page}')
def _succeeds(context, outcome, name, page):
    assert context.failure is None, f"{context.failure!r}\n{context.out}\n{context.err}"
    line = next(line.split("\t") for line in context.out.splitlines())
    expected_page = "public page" if page.strip() == "a public page" else "no public page"
    assert (line[4], line[5], line[6]) == (name, expected_page, outcome), line


@then('the tagging fails with "{message}"')
def _fails(context, message):
    assert context.failure is not None and message in str(context.failure), f"{context.failure!r}\n{context.out}"


@then('the tagging fails naming "{one}", "{two}" and "{three}"')
def _fails_naming(context, one, two, three):
    assert context.failure is not None and all(key in str(context.failure) for key in (one, two, three)), context.failure


@then('it points at "{command}"')
def _points(context, command):
    assert command in str(context.failure), context.failure


@then("the tagging read no concept table")
def _not_listed(context):
    assert not [call for call in context.site.calls if call[0] == "list" and call[1] == "SemanticNode"], context.site.calls


@then('it warned that "{name}" has no published page')
def _warned(context, name):
    assert f"{name} has no published page" in context.err, context.err


@then("no tag was written")
def _no_tag(context):
    assert context.site.tables.get("SemanticRelation", {}) == {}, _relations(context)


@then("no concept was created")
def _no_concept(context):
    assert json.dumps(context.site.tables["SemanticNode"], sort_keys=True) == context.nodes_before


@then('the story has one current "{predicate}" edge to "{key}", kind "{kind}", provenance "{provenance}", added by "{name}"')
def _story_edge(context, predicate, key, kind, provenance, name):
    rows = _relations(context)
    assert len(rows) == 1, rows
    meta = json.loads(rows[0]["metadata"])
    assert (rows[0]["predicate"], rows[0]["relationState"], rows[0]["objectLineageId"], meta["kind"], meta["provenance"], meta["addedBy"]) == (
        predicate, "current", f"semantic-node-{key}", kind, provenance, name), rows[0]


@then('the Reference has one current "{predicate}" edge, kind "{kind}"')
def _reference_edge(context, predicate, kind):
    rows = _relations(context)
    assert len(rows) == 1 and (rows[0]["predicate"], rows[0]["relationState"], rows[0]["subjectKind"], json.loads(rows[0]["metadata"])["kind"]) == (predicate, "current", "reference", kind), rows


@then('the only edge is still the "{predicate}" one')
def _only(context, predicate):
    rows = _relations(context)
    assert [row["predicate"] for row in rows] == [predicate] and rows[0]["id"] == "legacy", rows


@then("the edge is still rejected")
def _still_rejected(context):
    assert json.dumps(context.site.tables["SemanticRelation"], sort_keys=True) == context.before


@then('the audit lists the problem "{problem}"')
def _problem(context, problem):
    assert problem in {finding["problem"] for finding in context.findings}, context.findings


@given('the story "big" has a Spanish translation "{lineage}"')
def _translation(context, lineage):
    context.site.tables["Item"][f"{lineage}-v1"] = {
        "id": f"{lineage}-v1", "lineageId": lineage, "versionNumber": 1, "versionState": "current", "headline": "Una gran historia", "title": "Una gran historia",
        "stage": "published", "slug": "una-gran-historia", "type": "article", "section": "news", "language": "es-419", "languageGroupId": "item-big"}
    context.site.tables["Item"]["item-big-v1"].update(language="en", languageGroupId="item-big")


@then('the only story edge is on "{lineage}" and none is on the translation')
def _edge_on_original(context, lineage):
    rows = _relations(context)
    assert [row["subjectLineageId"] for row in rows] == [lineage], rows


@given('the site is the tenant backend "{tenant}", whose stored language groups carry the tenant prefix')
def _tenant_backend(context, tenant):
    context.site.tenant_id = tenant
    for row in context.site.tables["Item"].values():
        row.setdefault("language", "en")
        row["languageGroupId"] = f"{tenant}#{row.get('languageGroupId') or row['lineageId']}"


@given('the site addresses its Stories by id under "{base}", and "A big story" links to "{first}" and "{second}"')
def _text_links(context, base, first, second):
    context.urls = {"storyAddress": "id", "style": "directory", "types": {"article": {"base": base}}}
    row = context.site.tables["Item"]["item-big-v1"]
    row["bodyMarkus"] = f"Read [one]({first}) and [two]({second}).\n"


@when('an editor audits the links in the text of the story "{slug}"')
def _audit_text(context, slug):
    from papyrus_content.story_link_check import Target, audit_text_links

    class Lookup:
        def by_public_id(self, public_id):
            return None

        def by_slug(self, text):
            return [Target("item-big", "4e4f510b", "article", None, "a-big-story", True)] if text == "a-big-story" else []

    context.findings = audit_text_links(context.site, [TARGETS[slug][1]], context.urls, lookup=Lookup())


@then('the audit has a "{problem}" finding that names the address "{address}"')
def _problem_naming(context, problem, address):
    assert any(f["problem"] == problem and address in f["detail"] for f in context.findings), context.findings
