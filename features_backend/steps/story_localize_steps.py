"""A published Story is translated by one procedure (features_backend/translation/story-localize.feature).

The run goes through `localize.run.localize_story` on the shared in-memory fake backend, with the site's reads (settings, glossary, policies,
spend history) given as the Machines on Machines starters and the attachments kept in memory. The translator, judge and agent are scripted;
nothing here reaches a network."""

from __future__ import annotations

import io
import json
import re
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content.localize import desired_state, record as localize_record  # noqa: E402
from papyrus_content.localize.checks import BlockChecker, starter_pack  # noqa: E402
from papyrus_content.localize.engine import LocalizeRequest  # noqa: E402
from papyrus_content.localize.models import ModelUnavailable  # noqa: E402
from papyrus_content.localize.run import localize_story  # noqa: E402
from papyrus_content.translation_glossary import starter_glossary  # noqa: E402

STORY = "story-waymo"
LINEAGE = "story-waymo--es-419"
P1 = "Waymo cars may crash 68 percent less often, the company says."
P2 = "The [report](https://example.test/report) covers 12 cities."
IMAGE = '::image{src="assets/waymo.png" alt="A driverless car" credit="Image: Jane Doe, CC BY 2.0"}'
TITLE, DECK = "Waymo crashes fall", "A report from twelve cities."
SPANISH = {
    TITLE: "Bajan los choques de Waymo",
    DECK: "Un informe de doce ciudades.",
    "Waymo cars may crash 68 percent less often, the company says.": "Los autos de Waymo pueden chocar un 68 % menos, según la empresa.",
    "The [report]⟦1⟧ covers 12 cities.": "El [informe]⟦1⟧ abarca 12 ciudades.",
    '::image{src="⟦1⟧" alt="A driverless car" credit="⟦2⟧"}': '::image{src="⟦1⟧" alt="Un auto sin conductor" credit="⟦2⟧"}',
    "Waymo cars may crash 70 percent less often, the company says.": "Los autos de Waymo pueden chocar un 70 % menos, según la empresa.",
    "A short summary of the report.": "Un breve resumen del informe.",
    "A white car on a road.": "Un auto blanco en una carretera.",
    "It is worth noting that the report covers 12 cities.": "Cabe destacar que el informe abarca 12 ciudades.",
}
USAGE = {"input_tokens": 1000, "output_tokens": 500}


class Clock:
    """The run's clock, advanced by the scripted agent."""

    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


class Scripted:
    """The translator, the judge and the agent: tables of what each answers, and a record of every request.

    The agent is a small policy that reads the conversation the way the model would. It looks at what it was shown (the opening message, the results of
    ``check``, the findings a rejected ``done`` gave back) and, for each finding that blocks, either dismisses it when the scenario says the finding is wrong
    (``world.dismiss_reasons``, by rule) or revises the block with ``world.repair`` (the new text for the old); then it checks the blocks it changed, and
    calls ``done`` when nothing blocks. A scenario may script the first turns itself (``world.first_calls``: one list of calls for each turn)."""

    model = "gpt-6-luna"
    GUARD = 12   # a scripted agent that cannot make progress stops the scenario instead of looping

    def __init__(self, world):
        self.world = world
        self.spend = None
        self.translate_requests: list[dict] = []
        self.agent_requests: list[dict] = []
        self.judge_calls = 0

    def bind(self, spend):
        self.spend = spend
        return self

    def translate(self, request):
        self.translate_requests.append(request)
        self.spend.add("translate", self.model, USAGE)
        table = {**SPANISH, **self.world.translations}
        first = getattr(self.world, "first_answers", {})
        return {"blocks": [{"id": block["id"], "text": first.pop(block["text"], None) or table.get(block["text"], block["text"])} for block in request["blocks"]]}

    def agent_turn(self, request):
        self.agent_requests.append(request)
        self.spend.add("agent", self.model, USAGE)
        self.world.clock.now += self.world.turn_seconds   # a turn takes this long on the run's clock
        turn = 1 + max([int(item["call_id"].split("-")[1]) for item in request["input"] if item.get("type") == "function_call"] or [0])   # the turns the conversation already holds
        scripted = getattr(self.world, "first_calls", [])
        calls = scripted[turn - 1] if turn <= len(scripted) else self._decide(request, turn)
        return {"calls": [{"callId": f"call-{turn}-{number}", "name": name, "arguments": arguments} for number, (name, arguments) in enumerate(calls, start=1)],
                "text": None}

    def _view(self, items):
        opening = json.loads(items[0]["content"])
        texts = {block["id"]: block["translation"] for block in opening["blocks"]}
        found = {finding["id"]: finding for block in opening["blocks"] for finding in block["findings"] if finding["blocking"] and "dismissed" not in finding}
        document = {finding["id"]: finding for finding in opening["documentFindings"] if finding["blocking"]}
        pending, refused = {}, set()
        for item in items[1:]:
            if item.get("type") == "function_call":
                pending[item["call_id"]] = (item["name"], json.loads(item["arguments"]))
                continue
            name, _ = pending[item["call_id"]]
            output = json.loads(item["output"])
            if name == "revise" and "revised" in output:
                texts[output["revised"]] = output["translation"]
            elif name == "check":
                for block in output.get("blocks", []):
                    found = {key: value for key, value in found.items() if value["block"] != block["id"]}
                    found.update({finding["id"]: finding for finding in block["findings"] if finding["blocking"] and "dismissed" not in finding})
                    texts[block["id"]] = block.get("translation", texts.get(block["id"]))
            elif name == "check_document":
                document = {finding["id"]: finding for finding in output["findings"] if finding["blocking"]}
            elif name == "dismiss" and "dismissed" in output:
                found.pop(output["dismissed"], None)
            elif name == "dismiss" and "refused" in output:
                refused.add(pending[item["call_id"]][1]["finding"])
            elif name == "done" and not output.get("accepted"):
                found = {finding["id"]: finding for finding in output["open"] if not finding["id"].startswith("document:")}
                document = {finding["id"]: finding for finding in output["open"] if finding["id"].startswith("document:")}
        return texts, {**found, **document}, refused

    def _decide(self, request, turn):
        assert turn <= self.GUARD, "the scripted agent made no progress: " + json.dumps(request["input"][-2:], ensure_ascii=False)[:600]
        texts, open_findings, refused = self._view(request["input"])
        calls, revised = [], []
        for finding in open_findings.values():
            reason = self.world.dismiss_reasons.get(finding["policy"])
            if reason and not finding["mustFix"] and not finding["id"].startswith("document:"):
                calls.append(("dismiss", {"finding": finding["id"], "reason": reason}))
            elif getattr(self.world, "tries_to_dismiss", False) and finding["mustFix"] and finding["id"] not in refused:
                calls.append(("dismiss", {"finding": finding["id"], "reason": "I think the structure is fine as it is."}))
            elif finding.get("block") and finding["block"] not in revised:
                revised.append(finding["block"])
                calls.append(("revise", {"block": finding["block"], "text": self.world.repair(texts[finding["block"]])}))
        if revised:
            calls.append(("check", {"blocks": revised}))
            calls.append(("check_document", {})) if any(key.startswith("document:") for key in open_findings) else None
        if not calls:
            calls.append(("done", {"summary": self.world.summary}))
        return calls

    def judge(self, prompt):
        self.judge_calls += 1
        if self.world.judge_down:
            raise ModelUnavailable("the model service could not be reached (URLError)")
        self.spend.add("judge", self.model, {"input_tokens": 300, "output_tokens": 40})
        match = re.search(r"SOURCE \(en\):\n(.*)\n\nTRANSLATION \([^)]*\):\n(.*)$", prompt["user"], re.S)
        source, target = match.group(1), match.group(2)
        issues = []
        if "the company says" in source and "según" not in target:
            issues.append({"category": "attribution-changed", "sourceQuote": "the company says", "targetQuote": target.split(",")[0],
                           "explanation": "The attribution to the company was dropped."})
        if " may " in source and "pueden" not in target:
            issues.append({"category": "certainty-changed", "sourceQuote": "may", "targetQuote": target.split(" ")[0],
                           "explanation": "The hedge 'may' was dropped."})
        for quote, alarm in self.world.judge_alarms.items():   # a finding the judge makes that the translation does not deserve
            if quote in source:
                issues.append(alarm)
        return {"issues": issues}


@given('the published English Story "{story}" version {number:d} in the Machines on Machines newsroom')
def step_story(context, story, number):
    context.client = FakeAuthoringClient()
    context.files: dict[str, bytes] = {}
    context.translations: dict[str, str] = {}
    context.repair = lambda text: text
    context.dismiss_reasons: dict[str, str] = {}
    context.judge_alarms: dict[str, dict] = {}
    context.first_calls: list[list[tuple[str, dict]]] = []
    context.summary = "Checked every block; nothing was left to change."
    context.clock = Clock()
    context.turn_seconds = 0.0
    context.window_seconds = None   # how long the runner gives a run before it stops it; None: no limit
    context.judge_down = False
    context.ceiling = None
    context.paragraphs = [P1, P2, IMAGE]
    _publish(context, number)


def _publish(context, number: int) -> None:
    body = "\n\n".join(context.paragraphs) + "\n"
    row = {"id": f"{STORY}-v{number}", "lineageId": STORY, "versionNumber": number, "versionState": "current", "type": "article", "status": "published",
           "stage": "published", "slug": "waymo-crashes-fall", "section": "machines", "title": TITLE, "headline": TITLE, "deck": DECK, "bodyMarkus": body,
           "contentHash": f"hash-v{number}", "language": "en", "languageGroupId": STORY, "updatedAt": "2026-11-13T00:00:00Z",
           "metadata": json.dumps({"frontMatterYaml": f"title: {TITLE}\ndeck: {DECK}\n"})}
    context.client.tables.setdefault("Item", {})[row["id"]] = row
    context.primary = row


@given('a scripted translator, judge and agent for "{language}"')
def step_models(context, language):
    context.language = language
    context.models = Scripted(context)


def _collect(context):
    def collect(client, *, story, language, judge, procedure_version, ceiling_usd=None, decision_model=None, automation_id=None, procedure_key=None):
        source = localize_record.source_version(context.primary, "en")
        lineage = f"{story}--{language}"
        current, previous = localize_record.previous_alignment(client, lineage)
        source, previous, variants = localize_record.with_image_variants(client, context.primary, source, current, previous)
        glossary = starter_glossary(language)
        checker = BlockChecker(source_language="en", target_language=language, glossary=glossary, copy_edit_pack=starter_pack(language, getattr(context, "register", None)), judge=judge,
                               lanes={"rules": True, "classifier": False})
        if getattr(context, "blind_note_structure", False):
            checker.faithfulness = _blind_to_note_structure(checker.faithfulness)
        english = BlockChecker(source_language="en", target_language="en", glossary=glossary, copy_edit_pack=starter_pack("en"), judge=None,
                               lanes={"rules": True, "classifier": False})
        key = localize_record.run_key(source, language, procedure_version=procedure_version, checker_versions=checker.versions)
        return LocalizeRequest(source=source, language=language, localization_lineage=lineage, run_key=key, glossary=glossary, checker=checker,
                               slug_policy="translated", previous=previous, ceiling_usd=context.ceiling, prediction=getattr(context, "prediction", None), procedure_version=procedure_version,
                               source_checker=lambda text: english.copy_edit(text)[0], image_variants=variants)
    return collect


def _blind_to_note_structure(faithfulness):
    """The block check as it was on the held run: it did not report the structure of a note container, so only the whole-body check saw it."""
    def check(source, target):
        findings, lanes = faithfulness(source, target)
        if source.startswith(":::note"):
            findings = [f for f in findings if f.policy != "structure"]
        return findings, lanes
    return check


def _upload(context):
    def upload(client, attachment, body):
        client.tables.setdefault("ModelAttachment", {})[attachment["id"]] = dict(attachment)
        context.files[attachment["storagePath"]] = bytes(body)
        return attachment
    return upload


def _run(context):
    context.models.translate_requests.clear()
    context.models.agent_requests.clear()
    context.client.calls.clear()
    context.error = None
    with mock.patch("papyrus_content.localize.run.collect", _collect(context)), \
            mock.patch("papyrus_content.model_attachments.upload_attachment_body", _upload(context)), \
            mock.patch("papyrus_content.model_attachments.download_attachment_buffer", lambda client, row: context.files.get(row["storagePath"])):
        try:
            deadline = None if context.window_seconds is None else context.clock.now + context.window_seconds
            context.output = localize_story(context.client, story=STORY, language=context.language, models=context.models.bind, deadline=deadline, clock=context.clock)
        except Exception as error:   # noqa: BLE001 - the scenario reads the failure
            context.error = error
            context.output = None


@when('the translation run for "{language}" runs')
def step_run(context, language):
    _run(context)


@given('the translation run for "{language}" has finished')
def step_finished(context, language):
    _run(context)
    assert context.output and context.output["outcome"] in ("saved", "held"), (context.output, context.error)


@when("the same run is started again")
def step_again(context):
    context.versions_before = len(_versions(context))
    context.judge_before = context.models.judge_calls
    _run(context)


def _versions(context):
    return sorted((row for row in context.client.tables.get("Item", {}).values() if row.get("lineageId") == LINEAGE), key=lambda r: r["versionNumber"])


def _latest(context):
    versions = _versions(context)
    assert versions, "no translation was saved"
    return versions[-1]


def _provenance(context, row=None):
    row = row or _latest(context)
    attachment = context.client.tables["ModelAttachment"][next(key for key, value in context.client.tables["ModelAttachment"].items()
                                                                if value["ownerId"] == row["id"] and value["role"] == "localization_provenance")]
    return json.loads(context.files[attachment["storagePath"]])


@then("the run is saved")
def step_saved(context):
    assert context.error is None, context.error
    assert context.output["outcome"] == "saved" and "hold" not in context.output, context.output
    assert not [row for row in context.client.tables.get("ReviewRequest", {}).values() if row["state"] == "open"], context.client.tables.get("ReviewRequest")


@then('a version of "{lineage}" exists written in "{language}" in the language group "{group}"')
def step_version(context, lineage, language, group):
    row = _latest(context)
    assert row["lineageId"] == lineage and row["language"] == language and row["languageGroupId"] == group, row


@then('that version is unpublished, has no board stage and was written by "{actor}"')
def step_unpublished(context, actor):
    row = _latest(context)
    assert row["status"] == "draft" and not row.get("stage") and not row.get("headStageKey") and row["versionCreatedBy"] == actor, row
    assert not context.client.tables.get("PublishedItem")


@then("it names source version 3 and the source's content hash")
def step_source(context):
    row = _latest(context)
    assert row["sourceLineageId"] == STORY and row["sourceVersionNumber"] == 3 and row["sourceContentHash"] == "hash-v3", row


@then("its provenance names the models, the rule versions, the findings and the cost")
def step_provenance(context):
    provenance = _provenance(context)
    assert provenance["models"]["translate"] == "gpt-6-luna" and provenance["models"]["judge"] == "gpt-6-luna"
    assert provenance["versions"]["faithfulnessPack"].startswith("translation-faithfulness@") and provenance["versions"]["glossary"].startswith("sha256:")
    assert "findings" in provenance and provenance["cost"]["totalUsd"] > 0 and provenance["source"]["contentHash"] == "hash-v3"


@then("the English Story's version is unchanged")
def step_english_unchanged(context):
    assert not [call for call in context.client.calls if call[0] in ("update", "upsert") and call[2] == context.primary["id"]], context.client.calls


@then('no text sent to the translator or the agent contains "{url}" or "{name}"')
def step_never_sent(context, url, name):
    sent = json.dumps([context.models.translate_requests, context.models.agent_requests], ensure_ascii=False)
    assert context.models.agent_requests and url not in sent and name not in sent, sent


@given('the translator first answers "{damaged}" for "{source}" and is right when asked again')
def step_damaged_first(context, damaged, source):
    context.first_answers = {source: damaged}


@then("the translator was asked again about the link and told where the target belongs, without being shown the target")
def step_asked_again(context):
    asked = [block for request in context.models.translate_requests for block in request["blocks"] if block.get("problem")]
    assert asked and "directly after the closing" in asked[0]["problem"], asked
    assert "https://example.test/report" not in json.dumps(context.models.translate_requests, ensure_ascii=False)


@then('the saved translation has the link "{text}" with its target and no stray address')
def step_link_whole(context, text):
    body = _latest(context)["bodyMarkus"]
    assert f"[{text}](https://example.test/report)" in body and body.count("https://example.test/report") == 1, body


@then("the saved translation keeps the link target and the credit exactly as the English has them")
def step_kept(context):
    body = _latest(context)["bodyMarkus"]
    assert "](https://example.test/report)" in body and 'credit="Image: Jane Doe, CC BY 2.0"' in body, body


@given('the translator writes "{wrong}" where the English says "{right}"')
def step_wrong_number(context, wrong, right):
    if right == "68 percent":
        context.translations[P1] = SPANISH[P1].replace("68 %", wrong)
    else:
        context.translations["The [report]⟦1⟧ covers 12 cities."] = "El [informe]⟦1⟧ abarca varias ciudades."


@then('the saved translation says "{text}"')
def step_says(context, text):
    assert text in _latest(context)["bodyMarkus"], _latest(context)["bodyMarkus"]


@then("the agent was never asked to revise a block")
def step_no_revision(context):
    assert not _calls(context, "revise"), _calls(context, "revise")


@given('the translator drops the attribution "the company says"')
def step_drops_attribution(context):
    context.translations[P1] = "Los autos de Waymo pueden chocar un 68 % menos."


@given('the agent\'s first revision also drops "may" and its second revision is right')
def step_repair_drops_may(context):
    answers = ["Los autos de Waymo chocan un 68 % menos, según la empresa.", "Los autos de Waymo pueden chocar un 68 % menos, según la empresa."]
    context.repair = lambda text: answers.pop(0) if "Waymo" in text else text


@then("the agent was shown the dropped attribution and then the dropped hedge")
def step_shown_in_order(context):
    opening = json.loads(context.models.agent_requests[0]["input"][0]["content"])
    shown = [output for _, _, output in _exchanges(context) if output.get("blocks")]
    messages = [finding["message"] for block in opening["blocks"] for finding in block["findings"]]
    messages += [finding["message"] for output in shown for block in output["blocks"] for finding in block["findings"]]
    attribution = next(index for index, message in enumerate(messages) if "attribution" in message)
    hedge = next(index for index, message in enumerate(messages) if "hedge" in message)
    assert attribution < hedge, messages


@then("the provenance records both revisions")
def step_both_revisions(context):
    revisions = _provenance(context)["agent"]["revisions"]
    assert len(revisions) == 2 and all(revision["block"] and revision["after"] for revision in revisions), revisions


@given("the agent declares the translation done at once")
def step_done_at_once(context):
    context.first_calls = [[("done", {"summary": "It is finished."})]]


@given("the agent restores the number when the finding comes back")
def step_restores_number(context):
    context.repair = lambda text: text.replace("varias ciudades", "12 ciudades")


@then("the agent was shown the missing number as its next observation")
def step_shown_number(context):
    (rejected,) = [output for name, _, output in _exchanges(context) if name == "done" and not output["accepted"]]
    assert any(finding["policy"] == "numbers" and "12" in finding["message"] for finding in rejected["open"]), rejected


@then("the run went on until the number was fixed")
def step_went_on(context):
    tools = [call["tool"] for turn in _provenance(context)["rounds"] for call in turn["calls"]]
    assert tools[0] == "done" and "revise" in tools and tools[-1] == "done", tools
    assert [call.get("accepted") for turn in _provenance(context)["rounds"] for call in turn["calls"] if call["tool"] == "done"] == [False, True]


@then("no review request was raised for the translation")
def step_no_review_request(context):
    assert not context.client.tables.get("ReviewRequest"), context.client.tables.get("ReviewRequest")


@then("the translation is saved")
def step_saved_anyway(context):
    assert _latest(context)["status"] == "draft" and not context.client.tables.get("PublishedItem")


@then("no model is called")
def step_no_model(context):
    assert not context.models.translate_requests and not context.models.agent_requests and context.models.judge_calls == context.judge_before
    assert context.output["outcome"] == "unchanged", context.output


@then("no translation version is saved")
def step_no_version(context):
    assert len(_versions(context)) == context.versions_before


@given("a corrector rewrote the translated dek")
def step_corrector(context):
    row = _latest(context)
    provenance = _provenance(context, row)
    for entry in provenance["alignment"]:
        if entry["text"] == SPANISH[DECK]:
            entry.update(text="Un informe sobre doce ciudades, revisado.", owner="human", pinned=True)
    attachment = next(value for value in context.client.tables["ModelAttachment"].values() if value["ownerId"] == row["id"] and value["role"] == "localization_provenance")
    context.files[attachment["storagePath"]] = json.dumps(provenance).encode()


@when("the English Story is republished as version {number:d} with one paragraph changed and the translation asked for again")
def step_republish(context, number):
    context.client.tables["Item"][context.primary["id"]]["versionState"] = "superseded"
    context.paragraphs = [P1.replace("68", "70"), P2, IMAGE]
    _publish(context, number)
    desired_state.want(context.client, source=context.primary, language=context.language, requested_by="cli")


@given('an editor asked for the "{language}" translation of "{story}"')
def step_asked(context, language, story):
    desired_state.want(context.client, source=context.primary, language=language, requested_by="cli")


@then("exactly one block was sent to the translator")
def step_one_block(context):
    sent = [block for request in context.models.translate_requests for block in request["blocks"]]
    assert len(sent) == 1, sent


@then("the dek is exactly as the corrector wrote it")
def step_dek(context):
    assert _latest(context)["deck"] == "Un informe sobre doce ciudades, revisado.", _latest(context)["deck"]


@given("an older release saved that translation with its findings never shown to an agent")
def step_older_unreviewed(context):
    """The version as the release before the agent was made to review a kept draft saved it: no turn, no record of a review, the findings left in it."""
    row = _latest(context)
    provenance = _provenance(context, row)
    assert provenance["remaining"], "the scenario needs a finding left on the translation"
    provenance["agent"].pop("reviewed")
    provenance["agent"]["turns"], provenance["rounds"] = 0, []
    attachment = next(value for value in context.client.tables["ModelAttachment"].values() if value["ownerId"] == row["id"] and value["role"] == "localization_provenance")
    context.files[attachment["storagePath"]] = json.dumps(provenance).encode()


@given("the same release recorded its run as finished the same way")
def step_run_recorded_same(context):
    for value in context.client.tables["ModelAttachment"].values():
        if value["role"] == "localize_stage" and str(value.get("sortKey")).startswith("run/"):
            finished = json.loads(context.files[value["storagePath"]])
            finished["provenance"]["agent"].pop("reviewed")
            finished["provenance"]["agent"]["turns"] = 0
            context.files[value["storagePath"]] = json.dumps(finished).encode()


@given("the pipeline before provenance saved that translation with no provenance record")
def step_no_provenance(context):
    row = _latest(context)
    attachments = context.client.tables["ModelAttachment"]
    for key in [key for key, value in attachments.items() if value["ownerId"] == row["id"] and value["role"] == "localization_provenance"]:
        del attachments[key]


@then("every block was translated again")
def step_every_block_sent(context):
    blocks = _provenance(context)["blocks"]   # the drafts themselves may be answered from the stored stages of the run that made them
    assert blocks["translated"] >= 3 and blocks["reused"] == 0, blocks


@then("a new version of the translation is saved")
def step_new_version(context):
    assert len(_versions(context)) == context.versions_before + 1, (len(_versions(context)), context.versions_before)


@when("the translation is asked for again by a newer release")
def step_asked_again_by_newer_release(context):
    """A newer release has another procedure version, so its run key differs and the finished run of the old one does not stand in for it."""
    stages = context.client.tables["ModelAttachment"]
    for key in [key for key, value in stages.items() if value["role"] == "localize_stage" and str(value.get("sortKey")).startswith("run/")]:
        del stages[key]
    context.versions_before = len(_versions(context))
    _run(context)
    assert context.error is None and context.output["outcome"] == "saved", (context.output, context.error)


@then("no block was sent to the translator")
def step_no_block_sent(context):
    assert not context.models.translate_requests, context.models.translate_requests


def _second_paragraph_block(context) -> str:
    from papyrus_content.localize.blocks import blocks_of

    return next(block.id for block in blocks_of("\n\n".join(context.paragraphs) + "\n", title=TITLE, deck=DECK) if block.text == context.paragraphs[1])


@then("the agent was shown the name finding on the second paragraph, which does not block")
def step_shown_nonblocking(context):
    opening = json.loads(context.models.agent_requests[0]["input"][0]["content"])
    block = next(entry for entry in opening["blocks"] if entry["id"] == _second_paragraph_block(context))
    assert block["findings"] and not any(finding["blocking"] for finding in block["findings"]), block["findings"]
    assert [finding["policy"] for finding in block["findings"]] == ["names-adapted"] and block["translation"].startswith("Muchos")


@then("the agent was asked for at least one turn and its done was accepted")
def step_agent_ran(context):
    assert context.models.agent_requests, "the agent was never asked"
    last = _provenance(context)["rounds"][-1]["calls"][-1]
    assert last["tool"] == "done" and last["accepted"] is True, last


@then("the agent was never asked for a turn")
def step_agent_never_asked(context):
    assert not context.models.agent_requests and _provenance(context)["agent"]["turns"] == 0, context.models.agent_requests


@then("the provenance says an agent reviewed the text")
def step_reviewed(context):
    assert _provenance(context)["agent"]["reviewed"] is True
    assert json.loads(_latest(context)["metadata"])["localization"]["agentReviewed"] is True


@then("the findings it left are in the provenance as they were")
def step_findings_left(context):
    assert _provenance(context)["remaining"], _provenance(context)


@given('the agent revises the second paragraph to say "{text}" and declares the translation done in the same turn')
def step_revise_and_done(context, text):
    context.first_calls = [[("revise", {"block": _second_paragraph_block(context), "text": text}), ("done", {"summary": context.summary})]]


@then("done was first refused only because the agent had not seen the finding of the revised text, and then accepted")
def step_refused_unseen(context):
    done = [call for turn in _provenance(context)["rounds"] for call in turn["calls"] if call["tool"] == "done"]
    assert [call["accepted"] for call in done] == [False, True], done
    assert done[0]["open"] == [] and done[0]["unseen"], done[0]


@given('the English Story\'s second paragraph says "{text}"')
def step_second_paragraph(context, text):
    context.paragraphs[1] = text
    _publish(context, context.primary["versionNumber"])


@given('the site\'s "{language}" writing guidelines choose the register "{register}"')
def step_register(context, language, register):
    context.register = register


@given('the translator writes "{text}" for the second paragraph')
def step_second_translation(context, text):
    context.translations[re.sub(r"\]\((https?://[^)]+)\)", "]⟦1⟧", context.paragraphs[1])] = text


@given('the translator keeps the stock phrase as "{text}"')
def step_stock(context, text):
    pass   # the scripted table already renders the paragraph this way


@then('the English Story\'s version carries advice for "{language}" naming the phrase "{phrase}"')
def step_advice(context, language, phrase):
    metadata = json.loads(context.client.tables["Item"][context.primary["id"]]["metadata"])
    phrases = metadata["translationAdvice"][language]["phrases"]
    assert any(phrase in entry["phrase"] for entry in phrases), phrases


@given("the judging model cannot be reached")
def step_judge_down(context):
    context.judge_down = True


@then("the run fails saying the model service could not be reached")
def step_failed(context):
    assert isinstance(context.error, ModelUnavailable) and "could not be reached" in str(context.error), context.error


@then("no translation is saved")
def step_nothing_saved(context):
    assert not _versions(context)


@when("the judging model is back and the run starts again")
def step_back(context):
    context.judge_down = False
    _run(context)


@then("the translator is not called again")
def step_translator_not_again(context):
    assert not context.models.translate_requests, context.models.translate_requests


@given("the run's budget is already spent by the first translation")
def step_ceiling(context):
    context.ceiling = 0.0000001


@then("the run waits, saying its cost reached the budget")
def step_waits(context):
    assert context.error is None, context.error
    assert context.output["outcome"] == "waiting" and "budget" in context.output["reason"], context.output


@then("no translation is saved and no review request was raised for the translation")
def step_nothing_saved_no_review(context):
    assert not _versions(context) and not context.client.tables.get("ReviewRequest")


@then('the request "{request_id}" is waiting')
def step_request_waiting(context, request_id):
    assert context.client.tables["LocalizationRequest"][request_id]["state"] == "waiting", context.client.tables["LocalizationRequest"][request_id]


@when("the budget is available again and the run starts again")
def step_budget_back(context):
    context.ceiling = None
    _run(context)


@then("the run was never marked held or failed for its cost")
def step_never_held_for_cost(context):
    row = context.client.tables["LocalizationRequest"]["story-waymo#es-419"]
    assert row["state"] == "saved" and "held" not in json.dumps(row) and "failed" not in json.dumps(row), row


@given('the learned band for "{language}" is far below what this run costs')
def step_band(context, language):
    from papyrus_content.localize.budget import Prediction

    context.prediction = Prediction(language, 100, 5, 0.000001, 0.000002)


@then("the provenance records the cost and the band without a stop")
def step_band_recorded(context):
    cost = _provenance(context)["cost"]
    assert cost["totalUsd"] > cost["prediction"]["upperUsd"] and context.output["outcome"] == "saved", cost


# --- the desired-state record ------------------------------------------------------------------------------------------------

@when('an editor asks for the "{language}" translation of "{story}"')
def step_ask(context, language, story):
    context.output_lines = _command(context, ["--story", story, "--language", language, "--automation", "mom.story-localize"])


@given("nobody asked for a translation")
def step_nobody(context):
    context.client.tables.pop("LocalizationRequest", None)


def _command(context, flags):
    from papyrus_content import story_commands

    context.started = []

    def graphql(query, variables=None):
        context.started.append(variables)
        return {"runAutomation": json.dumps({"state": "started", "key": "run-1"})}

    context.client.graphql = graphql
    out = io.StringIO()
    with mock.patch.object(story_commands, "create_authoring_client", return_value=(context.client, None)), \
            mock.patch("papyrus_content.localize.record.collect", _collect(context)), \
            mock.patch("papyrus_content.story_reporting.published_story_version", lambda client, story: context.primary), redirect_stdout(out):
        story_commands.stories_localize(flags)
    return out.getvalue().splitlines()


@then('the request "{request_id}" names source version {number:d} and is wanted')
def step_wanted(context, request_id, number):
    row = context.client.tables["LocalizationRequest"][request_id]
    assert row["sourceVersionNumber"] == number and row["state"] == "wanted", row
    assert context.started and json.loads(context.started[0]["input"])["language"] == "es-419", context.started


@then('the request "{request_id}" is saved with the run\'s key')
def step_saved_key(context, request_id):
    row = context.client.tables["LocalizationRequest"][request_id]
    assert row["state"] == "saved" and row["runKey"] == context.output["runKey"], row


@then("the run stops saying no translation is requested")
def step_stops_none(context):
    assert context.output["outcome"] == "stopped" and "no translation is requested" in context.output["reason"], context.output


@then("no model is called for it")
def step_no_model_for_it(context):
    assert not context.models.translate_requests and context.models.judge_calls == 0, context.models.judge_calls


@given("the English Story is republished as version 4 and the translation asked for again")
def step_republished(context):
    context.client.tables["Item"][context.primary["id"]]["versionState"] = "superseded"
    _publish(context, 4)
    desired_state.want(context.client, source=context.primary, language=context.language, requested_by="cli")


@when("a run started for version {number:d} runs")
def step_run_for(context, number):
    with mock.patch("papyrus_content.localize.run.collect", _collect(context)), \
            mock.patch("papyrus_content.model_attachments.upload_attachment_body", _upload(context)):
        context.output = localize_story(context.client, story=STORY, language=context.language, source_version=number, models=context.models.bind)


@then("the run stops saying a newer source is requested")
def step_stops_newer(context):
    assert context.output["outcome"] == "stopped" and "newer source" in context.output["reason"], context.output


@when('an editor previews the "{language}" translation of "{story}"')
def step_preview(context, language, story):
    context.output_lines = _command(context, ["--story", story, "--language", language, "--dry-run"])


@then("the plan lists {count:d} blocks to translate and the glossary terms the translator will meet")
def step_plan(context, count):
    (line,) = context.output_lines
    plan = json.loads(line.split("\t")[3])
    assert plan["blocksToTranslate"] == count and isinstance(plan["glossaryTerms"], list), plan


@then("no request was written")
def step_no_request(context):
    assert not context.client.tables.get("LocalizationRequest") and not context.started


@given('the English Story has the stored picture "{path}"')
def step_picture(context, path):
    context.client.tables.setdefault("MediaAsset", {})["media-waymo"] = {
        "id": "media-waymo", "itemId": context.primary["id"], "type": "image", "sortKey": "0001", "metadata": json.dumps({"srcPath": path})}


@then('the saved translation\'s address is "{slug}" and not the English "{english}"')
def step_address(context, slug, english):
    assert _latest(context)["slug"] == slug != english, _latest(context)["slug"]


@then('the saved translation has the stored picture "{path}", so it can be published')
def step_has_picture(context, path):
    pictures = [json.loads(row["metadata"])["srcPath"] for row in context.client.tables["MediaAsset"].values() if row["itemId"] == _latest(context)["id"]]
    assert pictures == [path], pictures


@then("the Spanish lineage has {count:d} versions")
def step_versions_count(context, count):
    assert len(_versions(context)) == count, [row["versionNumber"] for row in _versions(context)]


# --- the cost history is read through the automation's procedure key ------------------------------------------------------------

@given("a site registered the translation procedure under its own key and an automation that runs it")
def step_own_key(context):
    context.client.tables.setdefault("Automation", {})["mom.story-localize"] = {"id": "mom.story-localize", "procedureKey": "mom.registered-story-localize"}
    context.client.tables.setdefault("ProcedureRun", {})["run-1"] = {
        "id": "run-1", "procedureKey": "mom.registered-story-localize", "runStatus": "completed", "requestedAt": "2026-11-13T10:00:00Z",
        "output": json.dumps({"language": "es-419", "sourceCharacters": 1200, "costUsd": 0.03})}
    context.client.tables["ProcedureRun"]["other"] = {
        "id": "other", "procedureKey": "papyrus.story.localize", "runStatus": "completed", "requestedAt": "2026-11-13T11:00:00Z",
        "output": json.dumps({"language": "es-419", "sourceCharacters": 9, "costUsd": 9.0})}


@when("a translation is planned or run for that automation")
def step_plan_for_automation(context):
    context.procedure_key = localize_record.automation_procedure_key(context.client, "mom.story-localize")
    context.history = localize_record.spend_history(context.client, context.procedure_key)


@then("the predicted cost comes from that procedure's measured runs, found through the automation's procedure key")
def step_history_from_key(context):
    assert context.procedure_key == "mom.registered-story-localize", context.procedure_key
    assert context.history == [{"language": "es-419", "sourceCharacters": 1200, "costUsd": 0.03}], context.history


@then("a plan with no automation named predicts from no history")
def step_no_automation_no_history(context):
    assert localize_record.automation_procedure_key(context.client, None) is None


@then("an automation that does not exist is refused naming it")
def step_missing_automation(context):
    try:
        localize_record.automation_procedure_key(context.client, "mom.missing")
    except ValueError as error:
        assert "mom.missing" in str(error), error
    else:
        raise AssertionError("a missing automation was accepted")


# --- a run started from the command line, with no automation ----------------------------------------------------------------

def _run_here(context, *, lane="iam", key="test-key", run_status="completed", not_registered=False):
    """`stories localize` with no --automation, the runner's code replaced by a recorder (it would load the procedure from a site)."""
    import os

    from papyrus_content import story_commands
    from papyrus_content.localize import start
    from papyrus_content.procedure_runner import ProcedureNotRunnable

    context.runner_calls = []
    context.started = []

    def run(request, **kwargs):
        context.runner_calls.append({"request": request, **kwargs, "request_was_written": bool(context.client.tables.get("LocalizationRequest"))})
        if not_registered:
            raise ProcedureNotRunnable("ProcedureDefinition not found.")
        return {"runId": "run-9", "runStatus": run_status, "costUsd": 0.02, "error": None if run_status == "completed" else "the model was down",
                "output": {"outcome": "saved"}}

    context.client.endpoint = "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql"
    context.client.tenant_id = "mom"
    context.client.graphql = lambda query, variables=None: context.started.append(variables) or {}
    environment = {"PAPYRUS_GRAPHQL_AUTH": lane} if lane else {}
    out = io.StringIO()
    context.error = None
    with mock.patch.dict(os.environ, environment, clear=False), mock.patch.object(start, "run_procedure_request", run), \
            mock.patch("papyrus_content.site_selection.host_for", lambda endpoint=None: "mom"), \
            mock.patch.object(story_commands, "create_authoring_client", return_value=(context.client, None)), \
            mock.patch("papyrus_content.localize.record.collect", _collect(context)), \
            mock.patch("papyrus_content.story_reporting.published_story_version", lambda client, story: context.primary), redirect_stdout(out):
        if lane is None:
            os.environ.pop("PAPYRUS_GRAPHQL_AUTH", None)
        if key is None:
            os.environ.pop("OPENAI_API_KEY", None)
        elif key:
            os.environ["OPENAI_API_KEY"] = key
        try:
            story_commands.stories_localize(["--story", STORY, "--language", "es-419"])
        except ValueError as error:
            context.error = str(error)
    context.output_lines = out.getvalue().splitlines()


@given("a site that registered the translation procedure under SITE.story-localize and has the language enabled")
def step_registered_site(context):
    context.client.tables.pop("LocalizationRequest", None)


@when('an operator signed in with AWS credentials runs "papyrus stories localize" for a published Story and the language, naming no automation')
def step_run_here(context):
    _run_here(context)


@then("the translation request is written first")
def step_request_first(context):
    assert context.runner_calls[0]["request_was_written"] and context.client.tables["LocalizationRequest"]["story-waymo#es-419"]["state"] == "wanted"


@then("the procedure runner's own code loads the registered procedure, records a ProcedureRun with its usage, cost and output, and runs it in a child process signed as the operator")
def step_runner_code(context):
    from papyrus_content.procedure_runner import execute_in_child

    (call,) = context.runner_calls
    assert call["request"]["procedureKey"] == "mom.story-localize", call["request"]
    assert call["request"]["input"]["story"] == STORY and call["request"]["input"]["language"] == "es-419"
    assert call["execute"] is execute_in_child
    assert call["environment"]["PAPYRUS_GRAPHQL_AUTH"] == "iam" and call["environment"]["PAPYRUS_GRAPHQL_ENDPOINT"] == context.client.endpoint


@then("the command waits and prints the run id, status, cost and the procedure's output")
def step_prints_run(context):
    (line,) = context.output_lines
    assert "run-9" in line and "completed" in line and "$0.02" in line and "saved" in line, line


@then("no Automation, monitor or router publication is needed")
def step_no_automation(context):
    assert not context.started and not context.client.tables.get("Automation")


@then("a failed run exits non-zero and the same command continues from the finished stages")
def step_failed_run(context):
    _run_here(context, run_status="failed")
    assert context.error and "run-9" in context.error and "failed" in context.error and "same command again" in context.error, context.error


@when('"papyrus stories localize" is run without an automation on the signed-in lane')
def step_signed_in_lane(context):
    context.client.tables.pop("LocalizationRequest", None)
    _run_here(context, lane="user")


@then("it refuses, naming the operator lane")
def step_refuses_lane(context):
    assert context.error and "--auth iam" in context.error, context.error
    assert not context.client.tables.get("LocalizationRequest") and not context.runner_calls


@then("when no model key is in the process and no key parameter is named it refuses, naming both ways to give one")
def step_refuses_key(context):
    _run_here(context, key=None)
    assert context.error and "OPENAI_API_KEY" in context.error and "--openai-key-parameter" in context.error, context.error
    assert not context.client.tables.get("LocalizationRequest")


@then("a procedure that is not registered is reported with the register command for its key")
def step_not_registered(context):
    _run_here(context, not_registered=True)
    assert context.error and "procedures register --file procedures/newsroom/story_localize.tac --key mom.story-localize" in context.error, context.error


# --- the front matter's reader-facing texts are translated with the title and the dek -------------------------------------------

@given("the English Story also has a blurb and a cover picture alt text")
def step_blurb_and_alt(context):
    front = f"title: {TITLE}\ndeck: {DECK}\nblurb: A short summary of the report.\nimageAlt: A white car on a road.\nimage: /assets/waymo/cover.png\nsources:\n- title: The report\n  url: https://example.test/report\n"
    context.primary["metadata"] = json.dumps({"frontMatterYaml": front})


@then("the version's blurb and cover picture alt text are the translated ones")
def step_translated_fields(context):
    import yaml

    front = yaml.safe_load(json.loads(_latest(context)["metadata"])["frontMatterYaml"])
    assert front["blurb"] == "Un breve resumen del informe." and front["imageAlt"] == "Un auto blanco en una carretera.", front


@then("its picture path and its references stay as written")
def step_fields_fixed(context):
    import yaml

    front = yaml.safe_load(json.loads(_latest(context)["metadata"])["frontMatterYaml"])
    assert front["image"] == "/assets/waymo/cover.png" and front["sources"] == [{"title": "The report", "url": "https://example.test/report"}], front


@given("the English Story is republished as version 4 while the version 3 run is translating")
def step_republished_mid_run(context):
    translate = context.models.translate

    def translate_then_republish(request):
        answer = translate(request)
        if not getattr(context, "republished_mid_run", False):
            context.republished_mid_run = True
            context.client.tables["Item"][context.primary["id"]]["versionState"] = "superseded"
            _publish(context, 4)
            desired_state.want(context.client, source=context.primary, language=context.language, requested_by="publish")
        return answer

    context.models.translate = translate_then_republish


@then('the request "{request_id}" still names source version {number:d} and is wanted')
def step_request_still_wanted(context, request_id, number):
    row = context.client.tables["LocalizationRequest"][request_id]
    assert row["sourceVersionNumber"] == number and row["state"] == "wanted", row


NOTE_BLOCK = ":::note\nOut of office.\n:::"
NOTE_SPANISH = ":::note\nFuera de la oficina.\n:::"


@given('the English Story has a note "{text}" between its paragraphs')
def step_note(context, text):
    assert text == "Out of office.", text
    context.paragraphs = [P1, NOTE_BLOCK, P2, IMAGE]
    context.translations[NOTE_BLOCK] = NOTE_SPANISH
    _publish(context, 3)


@given('the translator adds the paragraph "{text}" inside the note')
def step_invented(context, text):
    context.invented = text
    context.translations[NOTE_BLOCK] = NOTE_SPANISH.replace("\n:::", f"\n\n{text}\n:::")


@given("the agent deletes any paragraph that is not in the English")
def step_agent_deletes(context):
    context.repair = lambda text: NOTE_SPANISH if text.startswith(":::note") else text


@then("the agent was shown the structure finding of the whole text, naming the note")
def step_shown_document_structure(context):
    opening = json.loads(context.models.agent_requests[0]["input"][0]["content"])
    note = next(entry for entry in opening["blocks"] if entry["english"].startswith(":::note"))
    found = [finding for finding in opening["documentFindings"] if finding["policy"] == "structure" and finding["block"] == note["id"]]
    assert found and found[0]["mustFix"] and not note["findings"], (found, note)


@given("the agent tries to dismiss the structure finding before it fixes the note")
def step_tries_dismiss_structure(context):
    context.tries_to_dismiss = True


@then("the dismissal was refused saying a finding about the whole text cannot be dismissed")
def step_dismissal_refused_document(context):
    refused = [output for name, _, output in _exchanges(context) if name == "dismiss" and "refused" in output]
    assert refused and "whole text" in refused[0]["refused"], refused


@then("the run did not end until the note was fixed")
def step_note_fixed_before_done(context):
    tools = [call["tool"] for turn in _provenance(context)["rounds"] for call in turn["calls"]]
    assert tools.index("dismiss") < tools.index("revise") < len(tools) - 1 and tools[-1] == "done", tools


@then("the agent was shown a structure finding for the note")
def step_shown_structure(context):
    shown = [finding for _, _, output in _exchanges(context) for finding in output.get("findings", []) + [f for b in output.get("blocks", []) for f in b["findings"]]]
    opening = json.loads(context.models.agent_requests[0]["input"][0]["content"])
    shown += [finding for entry in opening["blocks"] for finding in entry["findings"]] + opening["documentFindings"]
    assert any(finding["policy"] == "structure" for finding in shown), shown


@then("the saved translation has the note without the invented paragraph")
def step_note_clean(context):
    body = _latest(context)["bodyMarkus"]
    assert NOTE_SPANISH in body and context.invented not in body, body


@given("the block check does not see the structure inside a note, so only the check of the whole body does")
def step_blind(context):
    context.blind_note_structure = True


# --- soft line breaks ---------------------------------------------------------------------------------------------------------------------------

def _note(context, english_lines: list[str], spanish_lines: list[str], english_joints: list[str]) -> None:
    """The English note's lines with the joints between them ("\\n" or "\\n\\n"), and the Spanish the translator will write (replaced by each step)."""
    english = ":::note\n" + english_lines[0] + "".join(joint + line for joint, line in zip(english_joints, english_lines[1:])) + "\n:::"
    context.paragraphs = [P1, english, P2, IMAGE]
    context.note_source = english
    context.note_fixed = ":::note\n" + SPANISH_LINES[english_lines[0]] + "".join(joint + SPANISH_LINES[line] for joint, line in zip(english_joints, english_lines[1:])) + "\n:::"
    _publish(context, 3)


SPANISH_LINES = {"Out of office.": "Fuera de la oficina.", "Back on Monday.": "Vuelve el lunes.", "Thanks.": "Gracias.", "Bye.": "Adiós."}


def _translator_writes(context, lines: list[str], joints: list[str]) -> None:
    written = ":::note\n" + lines[0] + "".join(joint + line for joint, line in zip(joints, lines[1:])) + "\n:::"
    context.translations[context.note_source] = written
    context.note_written = written


@given('the English Story has a note whose two lines "{first}" and "{second}" are joined by a single newline')
def step_soft_note(context, first, second):
    _note(context, [first, second], [], ["\n"])


@given('the English Story has a note whose lines "{first}" and "{second}" are two paragraphs')
def step_two_paragraph_note(context, first, second):
    _note(context, [first, second], [], ["\n\n"])


@given('the English Story has a note whose lines are "{first}" and "{second}" joined by a single newline, then a blank line, then "{third}"')
def step_soft_then_blank(context, first, second, third):
    _note(context, [first, second, third], [], ["\n", "\n\n"])


@given('the English Story has a note whose lines "{first}" and "{second}" are joined by a single newline, then a blank line, then "{third}" and "{fourth}" joined by a single newline')
def step_soft_blank_soft(context, first, second, third, fourth):
    _note(context, [first, second, third, fourth], [], ["\n", "\n\n", "\n"])


@given("the translator writes the two lines of the note as two paragraphs")
def step_split_two(context):
    _translator_writes(context, [SPANISH_LINES["Out of office."], SPANISH_LINES["Back on Monday."]], ["\n\n"])


@given('the translator writes the two lines of the note as two paragraphs and adds the paragraph "{text}"')
def step_split_two_extra(context, text):
    _translator_writes(context, [SPANISH_LINES["Out of office."], SPANISH_LINES["Back on Monday."], text], ["\n\n", "\n\n"])


@given("the translator writes each of the three lines of the note as its own paragraph")
def step_split_three(context):
    _translator_writes(context, [SPANISH_LINES[line] for line in ("Out of office.", "Back on Monday.", "Thanks.")], ["\n\n", "\n\n"])


@given("the translator writes the four lines of the note as one, a blank line, two joined by a single newline, a blank line, and one")
def step_four_elsewhere(context):
    _translator_writes(context, [SPANISH_LINES[line] for line in ("Out of office.", "Back on Monday.", "Thanks.", "Bye.")], ["\n\n", "\n", "\n\n"])


def _spanish_note(*lines_and_joints: str) -> str:
    return ":::note\n" + "".join(lines_and_joints) + "\n:::"


@then("the saved translation has the note with its two lines joined by a single newline")
def step_note_soft(context):
    expected = _spanish_note(SPANISH_LINES["Out of office."], "\n", SPANISH_LINES["Back on Monday."])
    assert expected in _latest(context)["bodyMarkus"], _latest(context)["bodyMarkus"]


@then("the saved translation has the first two lines joined by a single newline and the third after a blank line")
def step_note_soft_blank(context):
    expected = _spanish_note(SPANISH_LINES["Out of office."], "\n", SPANISH_LINES["Back on Monday."], "\n\n", SPANISH_LINES["Thanks."])
    assert expected in _latest(context)["bodyMarkus"], _latest(context)["bodyMarkus"]


@then("the saved translation has the note with its two paragraphs as the translator wrote them")
def step_note_unchanged(context):
    assert context.note_written in _latest(context)["bodyMarkus"], _latest(context)["bodyMarkus"]


@given("the agent rewrites the note with the English's line structure")
def step_agent_rewrites_note(context):
    context.repair = lambda text: context.note_fixed if text.startswith(":::note") else text


@then("the saved translation has the note with the English's line structure")
def step_note_english_structure(context):
    assert context.note_fixed in _latest(context)["bodyMarkus"], _latest(context)["bodyMarkus"]


# --- what the agent was shown and did ------------------------------------------------------------------------------------------------------------

def _exchanges(context):
    """Every tool call the agent made in the last run with the result it was given: ``(tool, arguments, result)``, in order, read from the last request."""
    items = context.models.agent_requests[-1]["input"] if context.models.agent_requests else []
    calls = {}
    out = []
    for item in items[1:]:
        if item.get("type") == "function_call":
            calls[item["call_id"]] = (item["name"], json.loads(item["arguments"]))
        else:
            name, arguments = calls[item["call_id"]]
            out.append((name, arguments, json.loads(item["output"])))
    return out


def _calls(context, tool):
    return [(arguments, output) for name, arguments, output in _exchanges(context) if name == tool]


@given('the es-419 glossary renders "{term}" as "{form}"')
def step_glossary_form(context, term, form):
    from papyrus_content.translation_glossary import starter_glossary

    entry = next(entry for entry in starter_glossary("es-419").entries if entry["term"] == term)
    assert form in entry["translations"], entry


@given('the translator\'s first Spanish text for the second paragraph keeps "{text}"')
def step_keeps_term(context, text):
    context.translations[context.paragraphs[1]] = "El informe de U.S. abarca 12 ciudades."


@given('the agent revises the second paragraph to use "{form}"')
def step_agent_uses_form(context, form):
    context.repair = lambda text: text.replace("U.S.", form)


@then('the agent was shown the glossary finding naming "{form}"')
def step_shown_glossary(context, form):
    opening = json.loads(context.models.agent_requests[0]["input"][0]["content"])
    found = [finding for entry in opening["blocks"] for finding in entry["findings"] if finding["policy"] == "glossary"]
    assert found and form in found[0]["message"] and found[0]["blocking"] and not found[0]["mustFix"], found


@then("the agent revised that block and its next check showed no finding")
def step_revised_and_clean(context):
    revised = [arguments["block"] for arguments, _ in _calls(context, "revise")]
    checks = [block for _, output in _calls(context, "check") for block in output["blocks"] if block["id"] in revised]
    assert revised and checks and not [f for f in checks[-1]["findings"] if f["blocking"]], (revised, checks)


@given('the bilingual judge reports that "{target}" is not the term for "{source}"')
def step_judge_alarm(context, target, source):
    context.judge_alarms["covers 12 cities"] = {"category": "terminology", "sourceQuote": source, "targetQuote": target,
                                                "explanation": f"\"{target}\" is not the established term for \"{source}\"."}


@given('the agent judges that report wrong because "{reason}"')
def step_agent_dismisses(context, reason):
    context.dismiss_reasons["bilingual-judge"] = reason


@then("the agent dismissed the judge's finding with that reason")
def step_dismissed(context):
    dismissals = _provenance(context)["agent"]["dismissals"]
    assert len(dismissals) == 1 and dismissals[0]["policy"] == "bilingual-judge" and "ordinary Spanish verb" in dismissals[0]["reason"], dismissals


@then("the dismissal and its reason are in the run's provenance")
def step_dismissal_recorded(context):
    provenance = _provenance(context)
    (dismissal,) = provenance["agent"]["dismissals"]
    assert dismissal["reason"] and dismissal["block"] and dismissal["policy"] == "bilingual-judge", dismissal
    assert any(entry.get("dismissed") for entry in provenance["alignment"]) and provenance["evaluation"]["dismissed"] == {"bilingual-judge": 1}, provenance["evaluation"]
    assert any(call["tool"] == "dismiss" and call["reason"] for turn in provenance["rounds"] for call in turn["calls"])


@then("the agent was not shown the dismissed finding again")
def step_not_shown_again(context):
    assert context.models.agent_requests and "bilingual-judge" not in json.dumps(context.models.agent_requests, ensure_ascii=False)


@then("the newest provenance still carries the dismissal for that block")
def step_dismissal_carried(context):
    kept = [entry for entry in _provenance(context)["alignment"] if entry.get("dismissed")]
    assert len(kept) == 1 and kept[0]["dismissed"][0]["policy"] == "bilingual-judge" and kept[0]["dismissed"][0]["reason"], kept


@given("an older translation of the second paragraph dropped its link")
def step_dropped_link(context):
    row = _latest(context)
    provenance = _provenance(context, row)
    for entry in provenance["alignment"]:
        if entry["text"] == SPANISH["The [report]⟦1⟧ covers 12 cities."].replace("⟦1⟧", "(https://example.test/report)"):
            entry["text"] = "El informe abarca 12 ciudades."
    attachment = next(value for value in context.client.tables["ModelAttachment"].values() if value["ownerId"] == row["id"] and value["role"] == "localization_provenance")
    context.files[attachment["storagePath"]] = json.dumps(provenance).encode()
    context.repair = lambda text: "El [informe]⟦1⟧ abarca 12 ciudades." if "informe" in text and "⟦1⟧" not in text else text


@given("the agent tries to dismiss the dropped link before it restores it")
@when("the agent tries to dismiss the dropped link before it restores it")
def step_tries_dismiss_link(context):
    context.tries_to_dismiss = True


@then("the dismissal was refused saying a links finding must be fixed")
def step_refused_links(context):
    refused = [output for name, _, output in _exchanges(context) if name == "dismiss" and "refused" in output]
    assert refused and "links finding" in refused[0]["refused"] and "cannot be dismissed" in refused[0]["refused"], refused


@then("the run did not end until the link was restored")
def step_link_restored_before_done(context):
    tools = [call["tool"] for turn in _provenance(context)["rounds"] for call in turn["calls"]]
    assert tools.index("dismiss") < tools.index("revise") < len(tools) - 1 and tools[-1] == "done", tools


@then("the agent was shown the judge's finding as its next observation")
def step_shown_judge_next(context):
    (rejected,) = [output for name, _, output in _exchanges(context) if name == "done" and not output["accepted"]]
    assert any(finding["policy"] == "bilingual-judge" for finding in rejected["open"]), rejected


@then("the run went on until the finding was dismissed")
def step_went_on_until_dismissed(context):
    tools = [call["tool"] for turn in _provenance(context)["rounds"] for call in turn["calls"]]
    assert tools[0] == "done" and "dismiss" in tools and tools[-1] == "done", tools


@then("the run's outcome is the translation the agent declared done")
def step_outcome_declared_done(context):
    provenance = _provenance(context)
    last = provenance["rounds"][-1]["calls"][-1]
    assert context.output["outcome"] == "saved" and last["tool"] == "done" and last["accepted"] is True, (context.output, last)
    assert provenance["agent"]["summary"] == context.summary == context.output["reason"], provenance["agent"]


@then("the provenance records the agent's summary and its turns")
def step_summary_and_turns(context):
    provenance = _provenance(context)
    assert provenance["agent"]["turns"] == len(provenance["rounds"]) >= 1 and provenance["agent"]["summary"], provenance["agent"]


@then("the provenance has no held outcome")
def step_no_held(context):
    provenance = _provenance(context)
    assert provenance["outcome"] == "saved" and "held" not in json.dumps({key: provenance[key] for key in ("outcome", "reason", "checklist")}), provenance["outcome"]
    assert json.loads(_latest(context)["metadata"])["localization"]["outcome"] == "saved"


@given("an older release held that translation and raised an open flag review request for it")
def step_older_hold(context):
    from papyrus_content.review_requests import raise_review

    row = _latest(context)
    metadata = json.loads(row["metadata"])
    metadata["localization"]["outcome"] = "held"
    row["metadata"] = json.dumps(metadata)
    context.old_flag = f"localize-{metadata['localization']['runKey'][:24]}"
    raise_review(context.client, subject={"type": "story", "id": LINEAGE}, mode="flag", raised_by="papyrus.story.localize",
                 reason="The es-419 translation is held: faithfulness: numbers", request_id=context.old_flag)


@then("the older release's review request is closed as superseded by the new version")
def step_flag_superseded(context):
    from papyrus_content.review_requests import get_review

    flag = get_review(context.client, context.old_flag)
    assert flag["state"] == "withdrawn" and "Superseded by version 2" in json.dumps(flag["history"]), flag


@then("no review request for the translation is open")
def step_no_open_review(context):
    from papyrus_content.review_requests import rows_in_state

    assert not rows_in_state(context.client, "open")


# --- the runner's time window -------------------------------------------------------------------------------------------------------------------

@given("the runner stops a run {window:d} seconds after it starts and every turn of the agent takes {turn:d} seconds")
def step_window(context, window, turn):
    context.window_seconds, context.turn_seconds = window, float(turn)


@given("the agent needs {count:d} turns: it checks every block {checks:d} times and then declares the translation done")
def step_long(context, count, checks):
    assert count == checks + 1, (count, checks)
    context.first_calls = [[("check", {"blocks": []})] for _ in range(checks)] + [[("done", {"summary": context.summary})]]


@given('the translation was requested through the automation "{automation}" and asks for a clean result to be published')
def step_requested_through_automation(context, automation):
    row = context.client.tables["LocalizationRequest"][f"{STORY}#es-419"]
    row.update(automationId=automation, publish=True, requestedAt="2026-11-29T09:00:00Z")   # asked a day ago: the put-back is a new request, whatever the clock says
    context.requested_at = row["requestedAt"]


@then("the run stopped itself before the runner's limit, saying it continues in a new wake")
def step_stopped_itself(context):
    assert context.error is None, context.error
    out = context.output
    assert out["outcome"] == "waiting" and "time window" in out["reason"] and "new wake" in out["reason"], out
    assert context.clock.now - 1_000_000.0 < context.window_seconds, context.clock.now


@then("its {count:d} turns are stored")
def step_turns_stored(context, count):
    stored = [row["sortKey"] for row in context.client.tables["ModelAttachment"].values() if row["role"] == "localize_stage" and row["sortKey"].startswith("agent/")]
    assert len(stored) == count, stored


@then('the request "{request_id}" is wanted again for a new wake, still naming its automation and its publish choice')
def step_requeued(context, request_id):
    row = context.client.tables["LocalizationRequest"][request_id]
    assert row["state"] == "wanted" and row["automationId"] == "mom.story-localize" and row["publish"] is True, row
    assert row["requestedAt"] != context.requested_at and "time window" in row["reason"], row


@when("the new wake starts and the runner gives it {window:d} seconds")
def step_new_wake(context, window):
    context.window_seconds = window
    _run(context)


@then("the agent was asked only for the turns that were missing")
def step_only_missing(context):
    assert len(context.models.agent_requests) == 1, len(context.models.agent_requests)


@then("the translation run took {count:d} turns of the agent in all")
def step_all_turns(context, count):
    assert _provenance(context)["agent"]["turns"] == count, _provenance(context)["agent"]


@then("no run ended failed or timed out")
def step_not_failed(context):
    assert context.error is None and context.output["outcome"] == "saved", (context.error, context.output)
    assert context.client.tables["LocalizationRequest"][f"{STORY}#es-419"]["state"] == "saved"


@given("older releases held that translation three times and each raised its own open flag review request, and another lineage has one too")
def step_three_flags(context):
    from papyrus_content.review_requests import raise_review

    context.old_flags = []
    for number in range(1, 4):
        run_key = f"oldrun{number}" + "0" * 20
        context.client.tables["Item"][f"{LINEAGE}-old{number}"] = {
            "id": f"{LINEAGE}-old{number}", "lineageId": LINEAGE, "versionNumber": 0, "versionState": "superseded", "type": "article", "status": "draft",
            "language": "es-419", "languageGroupId": STORY, "metadata": json.dumps({"localization": {"outcome": "held", "runKey": run_key}})}
        flag = f"localize-{run_key[:24]}"
        raise_review(context.client, subject={"type": "story", "id": LINEAGE}, mode="flag", raised_by="papyrus.story.localize", reason="The es-419 translation is held: numbers", request_id=flag)
        context.old_flags.append(flag)
    raise_review(context.client, subject={"type": "story", "id": "story-other--es-419"}, mode="flag", raised_by="papyrus.story.localize", reason="held", request_id="localize-elsewhere")


@then('all the flag review requests on "{lineage}" are closed as superseded')
def step_all_closed(context, lineage):
    from papyrus_content.review_requests import get_review

    for flag in context.old_flags:
        closed = get_review(context.client, flag)
        assert closed["state"] == "withdrawn" and "Superseded" in json.dumps(closed["history"]), closed


@then("the other lineage's flag is still open")
def step_other_open(context):
    from papyrus_content.review_requests import get_review

    assert get_review(context.client, "localize-elsewhere")["state"] == "open"
