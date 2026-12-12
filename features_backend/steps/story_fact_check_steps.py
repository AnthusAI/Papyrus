"""The Fact-check step (features_backend/stories/story-fact-check.feature). The same in-memory backend as the Story procedure; the sources are fakes, so
nothing reaches the network."""

from __future__ import annotations

import json
import shlex
import tempfile
from pathlib import Path
from unittest.mock import patch

import yaml
from behave import given, then, when

from papyrus_content import story_checklist as checklist
from papyrus_content.story_citation_check import CITATION_CHECK_METADATA_KEY, SourceReading
from papyrus_content.story_reporting import latest_story_version

from story_checklist_steps import close_required, item, lineage_of
from story_procedure_steps import client_of, patched, site_of, world
from stories_bridge import run_stories

LINEAGE = "story-1"


def fact_check_state(context) -> dict:
    if not hasattr(context, "fact_check"):
        context.fact_check = {"sources": {}, "directory": Path(tempfile.mkdtemp(prefix="papyrus-fact-check-")), "answers": None}
    return context.fact_check


def current_version(context) -> dict:
    return latest_story_version(client_of(context), LINEAGE)


def current_metadata(context) -> dict:
    return json.loads(current_version(context).get("metadata") or "{}")


def write_current(context, **fields) -> None:
    client_of(context).update_record("Item", {"id": current_version(context)["id"], **fields})


def fake_source_reader(context):
    sources = fact_check_state(context)["sources"]

    def read(address: str) -> SourceReading:
        known = sources.get(address)
        if known is None:
            return SourceReading("unreachable", detail="no such host")
        return known

    return read


@given('the draft reads "{body}"')
def draft_reads(context, body):
    world(context).body = body
    world(context).client = None


@given('the draft now reads "{body}"')
@when('the draft now reads "{body}"')
def draft_now_reads(context, body):
    write_current(context, bodyMarkus=body)


@given('the draft cites "{key}" titled "{title}" at "{address}"')
def draft_cites(context, key, title, address):
    metadata = current_metadata(context)
    front_matter = yaml.safe_load(metadata.get("frontMatterYaml") or "") or {}
    front_matter.setdefault("citations", {})[key] = {"type": "webpage", "title": title, "URL": address}
    metadata["frontMatterYaml"] = yaml.safe_dump(front_matter, sort_keys=False)
    write_current(context, metadata=json.dumps(metadata))


@given('the source at "{address}" reads "{text}"')
def source_reads(context, address, text):
    fact_check_state(context)["sources"][address] = SourceReading("read", 200, address, text)


@given('the source at "{address}" answers 404')
def source_missing(context, address):
    fact_check_state(context)["sources"][address] = SourceReading("missing", 404, address, detail="HTTP 404")


@given('the source at "{address}" refuses programs with 403')
def source_refuses(context, address):
    fact_check_state(context)["sources"][address] = SourceReading("refused", 403, address, detail="HTTP 403")


@given("every required step except Fact-check is closed")
def required_closed_but_fact_check(context):
    close_required(context, except_keys=("fact_check",))


@given("the editor adds a picture line to the top of the draft")
def picture_line_added(context):
    version = current_version(context)
    write_current(context, bodyMarkus='::image{src="assets/board/cover.png" alt="The board room"}\n\n' + (version.get("bodyMarkus") or ""))
    client_of(context).upsert("MediaAsset", {"id": f"media-{version['id']}-cover", "itemId": version["id"], "type": "image", "role": "body",
                                             "sortKey": "000#assets/board/cover.png", "alt": "The board room", "metadata": json.dumps({"srcPath": "assets/board/cover.png"})})


def run_hosted(context, line, body=None):
    """A `papyrus stories citations ...` command through the grammar, as an editor on the hosted tools would run it: its answer in `context.output`."""
    ran = run_stories(site_of(context), line, body=body)
    context.succeeded, context.error, context.output, context.errors = ran.status == 0, None if ran.status == 0 else ran.text, ran.out if ran.status == 0 else ran.text, ran.err


@given('the checker is an agent on the hosted tools named "{name}"')
def agent_on_hosted_tools(context, name):
    from stories_bridge import SiteOverFake

    context.site = SiteOverFake(client_of(context), lane="mcp-session", actor=name, person=None)


@then('the answer lists a finding "{text}" for "{scope}"')
def answer_lists_finding(context, text, scope):
    assert not context.succeeded and context.error, context.output
    assert text in context.error and scope in context.error, context.error


@when("the checker asks for the worklist")
def ask_for_worklist(context):
    state = fact_check_state(context)
    run_hosted(context, f"stories citations worklist {LINEAGE}")
    assert context.succeeded, context.error
    state["answers"] = yaml.safe_load(context.output)


def answers(context) -> dict:
    found = fact_check_state(context)["answers"]
    assert found is not None, "ask for the worklist first"
    return found


def passage(context, passage_id: str) -> dict:
    return next(row for row in answers(context)["passages"] if row["passage"] == passage_id)


@then('the worklist lists the source "{key}" at "{address}"')
def worklist_lists_source(context, key, address):
    assert answers(context)["sources"][key]["address"] == address, answers(context)["sources"]


@then('the worklist has the passage "{passage_id}" citing "{keys}" reading "{text}"')
def worklist_has_passage(context, passage_id, keys, text):
    row = passage(context, passage_id)
    assert list(row["support"]) == [key.strip() for key in keys.split(",")], row
    assert row["text"] == text, row


def answer_source(context, key: str, **fields) -> None:
    answers(context)["sources"][key].update(fields)


@when('the checker confirms "{key}" exists as a primary "{kind}"')
def confirms_primary(context, key, kind):
    answer_source(context, key, exists="confirmed", sourceKind=kind, primary=True)


@when('the checker answers every source as a primary "{kind}"')
def every_source_primary(context, kind):
    for key in answers(context)["sources"]:
        answer_source(context, key, exists="confirmed", sourceKind=kind, primary=True)


@when('the checker leaves "{key}" unconfirmed')
def leaves_unconfirmed(context, key):
    answer_source(context, key, exists=None)


@when('the checker says "{key}" is a "{kind}" that is not primary, having searched "{note}"')
def says_not_primary(context, key, kind, note):
    answer_source(context, key, exists="confirmed", sourceKind=kind, primary=False, primarySearch=note or None)


@when('the checker says "{key}" is a "{kind}" that is not primary, with no search note')
def says_not_primary_without_note(context, key, kind):
    answer_source(context, key, exists="confirmed", sourceKind=kind, primary=False, primarySearch=None)


@when('the checker quotes "{quote}" from "{key}" for "{passage_id}"')
def quotes(context, quote, key, passage_id):
    passage(context, passage_id)["support"][key] = quote


@when("the checker quotes every passage correctly")
def quotes_every_passage(context):
    quotes(context, "Agencies shall use the term Super Intelligence in place of Artificial Intelligence", "order", "p1")
    quotes(context, "Agencies shall use the term Super Intelligence", "order", "p2")
    quotes(context, "Most researchers we surveyed disagree with renaming the field", "paper", "p2")


@when('the checker gives the text of "{key}" reading "{text}"')
def gives_text(context, key, text):
    answer_source(context, key, sourceText=text)


@when("the checker records the answers")
def records_answers(context):
    state = fact_check_state(context)
    with patch("papyrus_content.story_citation_check.fetch_source_reading", fake_source_reader(context)):
        run_hosted(context, f"stories citations record {LINEAGE}", body=yaml.safe_dump(answers(context), sort_keys=False, allow_unicode=True))


@when('the fact-check procedure records the answers with its tool as "{label}"')
def records_answers_with_tool(context, label):
    from papyrus_newsroom import tactus_tools

    with patched(context), patch("papyrus_content.story_citation_check.fetch_source_reading", fake_source_reader(context)):
        context.tool_result = tactus_tools.papyrus_record_story_citation_check(LINEAGE, answers(context), label)


@when("the fact-check procedure asks for the worklist with its tool")
def worklist_with_tool(context):
    from papyrus_newsroom import tactus_tools

    with patched(context):
        context.tool_result = tactus_tools.papyrus_story_citation_worklist(LINEAGE)
    fact_check_state(context)["answers"] = context.tool_result


@then('the tool reports the check passed and the step "{step}"')
def tool_passed(context, step):
    assert context.tool_result["passed"] is True and context.tool_result["step"] == step, context.tool_result


@then('the tool reports the check did not pass, finding "{text}" for "{scope}"')
def tool_failed(context, text, scope):
    result = context.tool_result
    assert result["passed"] is False and result["step"] is None, result
    assert any(finding["scope"] == scope and text in finding["message"] for finding in result["findings"]), result


@then('the citation check found "{text}" for "{scope}"')
def check_found(context, text, scope):
    lines = [line.split("\t") for line in context.output.splitlines() if line.startswith("finding\t")]
    assert any(line[1] == scope and text in line[3] for line in lines), context.output


@then("the current version records no citation check")
def no_record(context):
    assert CITATION_CHECK_METADATA_KEY not in current_metadata(context), current_metadata(context)


@then("the current version records a passing citation check of {passages:d} passages and {sources:d} sources")
def passing_record(context, passages, sources):
    record = current_metadata(context)[CITATION_CHECK_METADATA_KEY]
    assert record["passed"] is True, record
    assert record["versionId"] == current_version(context)["id"], record
    assert (record["counts"]["passages"], record["counts"]["sources"]) == (passages, sources), record["counts"]


@then('the current version records that "{key}" was read from "{how}"')
def read_from(context, key, how):
    assert current_metadata(context)[CITATION_CHECK_METADATA_KEY]["sources"][key]["readVia"] == how


@then('the checklist item "{key}" findings quote "{quote}" from "{source}" for "{passage_id}"')
def findings_quote(context, key, quote, source, passage_id):
    findings_say(context, key, f'{passage_id} [@{source}] "{quote}"')


@then('the checklist item "{key}" findings say "{text}"')
def findings_say(context, key, text):
    row = item(context, key)
    findings = str(row.get("note") or "")
    assert text in findings.split("\n"), findings


def console_claim(context, text: str) -> dict:
    claims = current_metadata(context).get("factCheckClaims") or []
    found = [claim for claim in claims if claim["text"] == text]
    assert found, f"no claim {text!r} in the console's list: {[claim['text'] for claim in claims]}"
    return found[0]


@then('the claim "{text}" is "{status}" in the console')
def claim_status(context, text, status):
    assert console_claim(context, text)["status"] == status, console_claim(context, text)


@then('the claim "{text}" shows the line "{quote}" from "{label}"')
def claim_shows_line(context, text, quote, label):
    sources = console_claim(context, text)["sources"]
    assert any(source["label"] == label and source["quote"] == quote for source in sources), sources
