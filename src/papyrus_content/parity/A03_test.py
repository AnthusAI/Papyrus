import json
import sys
import types
from collections import defaultdict

import pytest

from .. import command_registry
from ..command_registry import BY_PATH, EDITORIAL
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import A03
from .audit import audit_captured
from .roles import ADMIN, EDITOR

PERSON = Principal("staff", "ed@example.test")
AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
READER = Principal("reader", "reader-1")
MOVED_WORDS = set(A03.MOVED_WORDS)
CORPUS = "knowledge-corpus-news"


class FakeSite:
    """A site's authoring client in memory: tables by model name, indexes by name and key, every mutation recorded, and no network."""

    def __init__(self, name="alice"):
        self.name, self.tenant_id = name, None
        self.tables = defaultdict(dict)
        self.indexes = defaultdict(list)
        self.relations_by_index = defaultdict(list)
        self.deleted, self.upserted, self.mutations, self.summary_updates = [], [], [], []

    def put(self, model, row):
        self.tables[model][row["id"]] = row
        return row

    def list_records(self, model, **options):
        return list(self.tables[model].values())

    def get_record(self, model, record_id):
        return self.tables[model].get(record_id)

    def list_by_index(self, index, key, **options):
        return list(self.indexes[(index, key)])

    def index_many(self, index, keys, **options):
        return {key: list(self.relations_by_index[(index, key)]) for key in keys if self.relations_by_index[(index, key)]}

    def primary_language(self):
        return "en"

    def upsert(self, model, payload):
        self.upserted.append((model, payload))
        self.put(model, payload)
        if model == "SemanticRelation":
            self.indexes[("semanticRelationsBySubjectState", payload["subjectStateKey"])].append(payload)
        return payload["id"]

    def delete_record(self, model, record_id):
        self.deleted.append((model, record_id))
        self.tables[model].pop(record_id, None)

    def update_newsroom_summary(self, delta, **options):
        self.summary_updates.append(delta)
        return {}

    def graphql(self, query, variables):
        self.mutations.append(variables)
        return {"reviewReferenceCuration": {"id": variables.get("referenceId"), "action": variables.get("action")}}


def seeded_site(name="alice"):
    site = FakeSite(name)
    site.put("CategorySet", {"id": "set-1", "classifierId": "c1"})
    site.put("Category", {"id": "cat-1", "lineageId": "cat-1", "categoryKey": "policy", "categorySetId": "set-1", "versionState": "current", "status": "active"})
    site.put("Reference", {"id": "ref-1", "lineageId": "ref-1", "versionState": "current", "curationStatus": "accepted", "title": "One", "sourceUri": "https://example.test/1"})
    return site


def staff_for(site, *, through=None, site_admin=False):
    staff = StaffReads(client=site)
    staff.site_admin = site_admin
    if through:
        staff.through = through
    return staff


def run_hosted(words, arguments, site, principal=PERSON, site_admin=False):
    return run_command(principal, words, arguments, staff=staff_for(site, site_admin=site_admin))


def run_on_the_command_line(words, arguments, site, principal=PERSON):
    return run_command(principal, words, arguments, staff=staff_for(site, through="cli"))


@pytest.fixture(autouse=True)
def no_aws(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)
    monkeypatch.setitem(sys.modules, "botocore", None)
    for name in ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_S3_VECTOR_INDEX_ARN"):
        monkeypatch.delenv(name, raising=False)


def test_the_seven_verbs_are_editorial_registered_commands_with_the_role_the_site_already_gives():
    assert set(A03.MOVED) == MOVED_WORDS and set(A03.HANDLERS) == {command.handler for command in A03.COMMANDS}
    for words in MOVED_WORDS:
        verb = BY_PATH[tuple(words.split())]
        assert verb.lane == EDITORIAL and verb.route and not verb.cli_function, words
        assert A03.MOVED[words].least_role == (ADMIN if words == "references remove-label" else EDITOR), words
        assert words in StaffReads.available_commands
    assert "references suggest-links" not in MOVED_WORDS and BY_PATH[("references", "suggest-links")].cli_function


def test_the_ledger_keeps_only_the_verb_that_cannot_run_on_the_callers_token():
    from importlib import resources

    ledger = json.loads(resources.files("papyrus_content").joinpath("data/cli_only/A03.json").read_text(encoding="utf-8"))
    assert list(ledger["verbs"]) == ["references suggest-links"]
    assert "S3 Vectors" in ledger["verbs"]["references suggest-links"]["reason"]


def test_list_labels_answers_the_same_on_the_hosted_tools_and_the_command_line_and_reads_only_the_callers_site():
    site = seeded_site()
    label = site.put("SemanticRelation", {"id": "rel-1", "relationState": "current", "predicate": "authoritative_label", "relationTypeKey": "authoritative_label",
                                          "subjectKind": "reference", "subjectId": "ref-1", "subjectLineageId": "ref-1", "objectKind": "category", "objectId": "cat-1",
                                          "objectLineageId": "cat-1", "metadata": "{}"})
    site.indexes[("semanticRelationsBySubjectState", "reference#ref-1#current")].append(label)
    hosted = run_hosted("references list-labels", {"reference": "ref-1"}, site)
    command_line = run_on_the_command_line("references list-labels", {"reference": "ref-1"}, site)
    assert hosted["exitCode"] == 0 and hosted["text"] == command_line["text"] == "rel-1\tauthoritative_label\taccepted\tref-1\tOne\tpolicy\t-\tset-1\n"
    other_site = seeded_site("bob")
    assert run_hosted("references list-labels", {"reference": "ref-1"}, other_site)["text"] == "references\tlabels\t0\n"


def test_add_label_writes_once_and_a_second_call_changes_nothing():
    site = seeded_site()
    arguments = {"reference": "ref-1", "category": "policy", "categorySet": "set-1", "note": "checked"}
    first = run_hosted("references add-label", arguments, site)
    assert first["exitCode"] == 0 and len(site.upserted) == 1 and site.upserted[0][1]["predicate"] == "authoritative_label"
    assert len(site.summary_updates) == 1
    again = run_hosted("references add-label", arguments, site)
    assert "idempotent" in again["text"] and len(site.upserted) == 1


def test_add_label_with_dry_run_writes_nothing_and_says_so_on_both_surfaces():
    site = seeded_site()
    arguments = {"reference": "ref-1", "category": "policy", "categorySet": "set-1", "note": "checked", "dryRun": True}
    hosted = run_hosted("references add-label", arguments, site)
    command_line = run_on_the_command_line("references add-label", arguments, site)
    assert site.upserted == [] and hosted["text"] == command_line["text"] and "skipped" in hosted["text"]


def test_remove_label_deletes_the_relation_and_refuses_one_that_is_not_a_label():
    site = seeded_site()
    site.put("SemanticRelation", {"id": "rel-1", "predicate": "authoritative_label", "relationTypeKey": "authoritative_label", "subjectKind": "reference", "objectKind": "category",
                                  "subjectId": "ref-1", "objectId": "cat-1", "metadata": "{}"})
    site.put("SemanticRelation", {"id": "rel-2", "predicate": "related_to", "relationTypeKey": "related_to", "subjectKind": "reference", "objectKind": "reference"})
    with pytest.raises(InvalidArgument, match="not an authoritative_label"):
        run_hosted("references remove-label", {"relation": "rel-2"}, site, site_admin=True)
    answer = run_hosted("references remove-label", {"relation": "rel-1"}, site, site_admin=True)
    assert answer["exitCode"] == 0 and site.deleted == [("SemanticRelation", "rel-1")]


def test_remove_label_is_refused_for_an_editor_and_an_admins_agent_quotes_its_instruction():
    site = seeded_site()
    site.put("SemanticRelation", {"id": "rel-1", "predicate": "authoritative_label", "relationTypeKey": "authoritative_label", "subjectKind": "reference", "objectKind": "category",
                                  "subjectId": "ref-1", "objectId": "cat-1", "metadata": "{}"})
    with audit_captured() as records, pytest.raises(ToolForbidden, match="admin group"):
        run_hosted("references remove-label", {"relation": "rel-1"}, site)
    assert records[-1]["outcome"] == "refused"
    with pytest.raises(InvalidArgument, match="on-instruction-of"):
        run_hosted("references remove-label", {"relation": "rel-1"}, site, principal=AGENT, site_admin=True)
    assert site.deleted == []
    instructed = {"relation": "rel-1", "onInstructionOf": "Ada", "quote": "take that label off"}
    assert run_hosted("references remove-label", instructed, site, principal=AGENT, site_admin=True)["exitCode"] == 0 and len(site.deleted) == 1


def test_list_link_problems_names_the_reference_it_audited_on_both_surfaces():
    site = seeded_site()
    hosted = run_hosted("references list-link-problems", {"reference": "ref-1"}, site)
    command_line = run_on_the_command_line("references list-link-problems", {"reference": "ref-1"}, site)
    assert hosted["text"] == command_line["text"] and "1 References" in hosted["text"]


def test_create_concept_previews_with_dry_run_and_names_what_it_would_make():
    site = seeded_site()
    hosted = run_hosted("references create-concept", {"reference": "ref-1", "concept": "Open Models", "dryRun": True}, site)
    command_line = run_on_the_command_line("references create-concept", {"reference": "ref-1", "concept": "Open Models", "dryRun": True}, site)
    assert hosted["text"] == command_line["text"] and "create concept" in hosted["text"] and site.upserted == [] and site.mutations == []


def pending_reference_linked_to_a_story(site, count=1):
    for number in range(count):
        lineage = f"pending-{number}"
        site.indexes[("referencesByCurationStatusKey", f"{CORPUS}#pending")].append(
            {"id": f"{lineage}-v1", "lineageId": lineage, "versionState": "current", "title": f"Pending {number}"})
        site.relations_by_index[("semanticRelationsBySubjectState", f"reference#{lineage}#current")].append(
            {"id": f"link-{number}", "relationState": "current", "predicate": "supports", "subjectKind": "reference", "subjectLineageId": lineage,
             "objectKind": "item", "objectLineageId": "story-1"})


def test_accept_linked_accepts_each_linked_pending_reference_as_the_caller_and_a_dry_run_accepts_none():
    site = seeded_site()
    pending_reference_linked_to_a_story(site, 2)
    preview = run_hosted("references accept-linked", {"corpusKey": "news", "dryRun": True}, site)
    assert site.mutations == [] and "would accept 2" in preview["text"]
    answer = run_hosted("references accept-linked", {"corpusKey": "news"}, site)
    assert [call["action"] for call in site.mutations] == ["accept", "accept"] and "accepted 2" in answer["text"]
    assert answer["text"] == run_on_the_command_line("references accept-linked", {"corpusKey": "news", "dryRun": True}, site)["text"].replace("would accept", "accepted")


def test_accept_linked_names_at_most_three_corpora_in_one_call_on_both_surfaces():
    site = seeded_site()
    too_many = {"corpusKey": "a,b,c,d"}
    for run in (run_hosted, run_on_the_command_line):
        with pytest.raises(InvalidArgument, match="at most 3 corpora") as refused:
            run("references accept-linked", too_many, site)
        assert refused.value.field == "corpusKey"
    assert site.mutations == []
    assert run_hosted("references accept-linked", {"corpusKey": "a,b,c", "dryRun": True}, site)["exitCode"] == 0


def test_promote_to_article_refuses_a_reference_that_is_not_a_monitor_record_with_the_plain_message():
    site = seeded_site()
    with pytest.raises(InvalidArgument, match="not a monitor record"):
        run_hosted("references promote-to-article", {"reference": "ref-1", "section": "research", "dryRun": True}, site)


def test_a_caller_who_is_not_staff_is_refused_every_verb():
    site = seeded_site()
    for words in sorted(MOVED_WORDS):
        with pytest.raises(ToolForbidden):
            run_command(READER, words, {}, staff=staff_for(site))
    assert site.upserted == [] and site.deleted == [] and site.mutations == []


def test_the_record_of_who_acted_names_the_person_and_the_agent_and_never_the_values():
    site = seeded_site()
    arguments = {"reference": "ref-1", "category": "policy", "categorySet": "set-1", "note": "secret words", "dryRun": True}
    with audit_captured() as records:
        run_hosted("references add-label", arguments, site)
        run_hosted("references add-label", arguments, site, principal=AGENT)
    person, agent = records
    assert person["words"] == "references add-label" and person["actorKind"] == "person" and person["person"] == "ed@example.test" and person["role"] == EDITOR
    assert agent["actorKind"] == "agent" and agent["agentSubject"] == "agent-1" and agent["person"] == "ed@example.test" and agent["outcome"] == "done"
    assert "secret words" not in json.dumps(records)


def test_an_agent_runs_an_editor_write_on_its_persons_role_without_quoting_an_instruction():
    site = seeded_site()
    arguments = {"reference": "ref-1", "category": "policy", "categorySet": "set-1", "note": "n"}
    assert run_hosted("references add-label", arguments, site, principal=AGENT)["exitCode"] == 0 and len(site.upserted) == 1


def test_the_hosted_tools_refuse_the_flags_that_choose_a_sign_in():
    site = seeded_site()
    for flag in ("auth", "backend", "site", "tenant", "endpoint", "profile"):
        with pytest.raises(InvalidArgument, match="Unknown argument") as refused:
            run_command(PERSON, "references list-labels", {flag: "iam"}, staff=staff_for(site))
        assert refused.value.field == flag


def test_every_verb_runs_with_aws_libraries_poisoned():
    assert sys.modules["boto3"] is None
    site = seeded_site()
    assert run_hosted("references list-labels", {}, site)["exitCode"] == 0
