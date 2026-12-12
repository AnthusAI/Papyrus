"""Steps for the section agent (features_backend/references/section-on-accept.feature; PPY-fa51b5).

Everything is synthetic: an in-memory data client, a scripted decision model, and a local folder standing in for each site's bucket. Two sites can exist at once, each with its
own tenant, bucket and data, and the same engine code runs for both.
"""
from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from features_backend.steps.cyclotron_relevance_sweep_steps import LocalBucket  # noqa: E402
from features_backend.steps.reference_auto_section_steps import (CONFIDENT_PROOF, NOW, PROOF_MODEL, AutoSectionClient, SlugModel, _patches, accepted,  # noqa: E402
                                                                 person_sets_section, proof_report, row, section)
from papyrus_content import section_on_accept as engine  # noqa: E402
from papyrus_content.agent_gate import run_context  # noqa: E402
from papyrus_content.agent_policy.resolve import PolicyState  # noqa: E402

SITE_ONE, SITE_TWO = "alpha", "beta"


class SectionSiteClient(AutoSectionClient):
    """The fake client, plus the lineage index a wake reads one Reference through."""

    def list_by_index(self, index_name, key_value, **kwargs):
        if index_name == "referencesByLineageAndVersion":
            return [dict(item) for item in self._table("Reference").values() if item.get("lineageId") == key_value]
        return super().list_by_index(index_name, key_value, **kwargs)


class Site:
    def __init__(self, root: Path, name: str):
        self.name, self.bucket_name = name, f"{name}-private-media"
        self.client = SectionSiteClient({"Reference": []})
        self.bucket = LocalBucket(root / name)
        self.model = SlugModel()
        self.sections = [section(f"{name}#security", 1), section(f"{name}#music", 2), section(f"{name}#art", 3)]
        self.rung = "off"
        self.last = None
        self.client._table("NewsroomSection").update({item["id"]: dict(item) for item in self.sections})

    def services(self) -> engine.Services:
        return engine.Services(self.client, lambda: list(self.sections), snapshots=self.bucket, model=self.model, now=lambda: NOW, worker=f"{self.name}-worker")

    def steering(self, optimizer: bool = False) -> dict:
        return engine.derived_steering(tenant_id=self.name, bucket=self.bucket_name, local_path=str(Path(tempfile.mkdtemp(prefix="taught-")) / "store"), optimizer=optimizer)

    def teach(self) -> None:
        with _patches(self.client):
            engine.teach_site(self.services(), self.steering(), corpus_id="knowledge-corpus-example")

    def approve_proof(self) -> None:
        engine.store_proof(self.bucket, self.steering(), proof_report(CONFIDENT_PROOF))

    def environment(self) -> dict[str, str]:
        policy = PolicyState(1, {"agents": {"section": {"rung": self.rung}}})
        return {**run_context.to_environment(f"run-{self.name}", "section", policy, None), "PAPYRUS_TENANT_ID": self.name, "PAPYRUS_SITE_BUCKET": self.bucket_name}

    def wake(self, lineage: str) -> dict:
        with _patches(self.client):
            return engine.assign_section(self.environment(), self.services(), {"change": "accepted", "subjectKind": "Reference", "subjectId": lineage, "what": "accepted"})


def _sites(context) -> dict[str, Site]:
    if not getattr(context, "sections_sites", None):
        context.sections_tmp = tempfile.TemporaryDirectory()
        context.sections_root = Path(context.sections_tmp.name)
        context.sections_sites = {}
    return context.sections_sites


def _site(context, name: str = SITE_ONE) -> Site:
    return _sites(context)[name]


def _make(context, name: str) -> Site:
    _sites(context)
    site = Site(context.sections_root, name)
    site.teach()
    site.approve_proof()
    context.sections_sites[name] = site
    return site


@given('a site "{name}" whose Sections are Security, Music and Art, with a taught cyclotron and an approved Section proof')
def step_site(context, name):
    _make(context, name)


@given('a second site "{name}" whose Sections are Security, Music and Art, with a taught cyclotron and an approved Section proof')
def step_second_site(context, name):
    _make(context, name)


@given('the site lets the section agent write at the rung "{rung}"')
def step_rung(context, rung):
    _site(context).rung = rung


@given('the site "{name}" lets the section agent write at the rung "{rung}"')
def step_rung_named(context, name, rung):
    _site(context, name).rung = rung


@given('Reference "{lineage}" titled "{title}" was accepted with no section')
def step_accepted(context, lineage, title):
    _site(context).client.upsert("Reference", accepted(lineage, title))


@given('Reference "{lineage}" titled "{title}" was accepted on the site "{name}" with no section')
def step_accepted_named(context, lineage, title, name):
    _site(context, name).client.upsert("Reference", accepted(lineage, title))


@given('Reference "{lineage}" titled "{title}" was accepted and a person put it in "{section_id}"')
def step_person_section(context, lineage, title, section_id):
    client = _site(context).client
    client.upsert("Reference", accepted(lineage, title))
    person_sets_section(client, lineage, section_id)


@given('Reference "{lineage}" titled "{title}" was accepted and a person cleared its section')
def step_person_cleared(context, lineage, title):
    client = _site(context).client
    client.upsert("Reference", accepted(lineage, title))
    person_sets_section(client, lineage, None)


@given("{count:d} other accepted References that nobody has given a Section")
def step_others(context, count):
    site = _site(context)
    for number in range(count):
        site.client.upsert("Reference", accepted(f"other-{number}", f"Clearly a security story {number}"))
    context.sections_others_before = copy.deepcopy({key: value for key, value in site.client.tables["Reference"].items() if key.startswith("other-")})


@given("the site's bucket holds no approved Section proof")
def step_no_proof(context):
    site = _site(context)
    (site.bucket.root / site.bucket_name / "tenants" / site.name / "site" / "cyclotron" / "section-proof.json").unlink()


@given("the site's cyclotron has never been taught")
def step_never_taught(context):
    site = _site(context)
    (site.bucket.root / site.bucket_name / "tenants" / site.name / "site" / "cyclotron" / "state.tar.gz").unlink()


@given('the site has since added a Section "{title}"')
def step_added(context, title):
    site = _site(context)
    site.sections.append(section(f"{site.name}#{title.lower()}", 4))
    site.client._table("NewsroomSection").update({item["id"]: dict(item) for item in site.sections})


@when('the Reference "{lineage}" is accepted and the section agent wakes')
def step_wake(context, lineage):
    site = _site(context)
    context.sections_calls_before = site.model.calls
    site.last = site.wake(lineage)


@when('the Reference "{lineage}" is accepted and the section agent wakes again')
def step_wake_again(context, lineage):
    step_wake(context, lineage)


@when('the Reference "{lineage}" is accepted on the site "{name}" and the section agent wakes')
def step_wake_named(context, lineage, name):
    site = _site(context, name)
    site.last = site.wake(lineage)


@then('the run ends "{outcome}" with the reason "{reason}"')
def step_outcome(context, outcome, reason):
    last = _site(context).last
    assert (last["run_outcome"], last["run_outcome_reason"]) == (outcome, reason), {key: last[key] for key in ("summary", "run_outcome", "run_outcome_reason", "detail")}


@then('the Reference "{lineage}" is in the section "{section_id}"')
def step_in_section(context, lineage, section_id):
    assert row(_site(context).client, lineage).get("curationSectionId") == section_id, row(_site(context).client, lineage)


@then('on the site "{name}" the Reference "{lineage}" is in the section "{section_id}"')
def step_in_section_named(context, name, lineage, section_id):
    assert row(_site(context, name).client, lineage).get("curationSectionId") == section_id


@then('the Reference "{lineage}" has no section')
def step_no_section(context, lineage):
    assert not row(_site(context).client, lineage).get("curationSectionId")


@then('the section of "{lineage}" was set by the machine, naming the selector decision and the learned threshold')
def step_machine(context, lineage):
    site = _site(context)
    current = row(site.client, lineage)
    assert current["curationSectionActorKind"] == "cyclotron" and current["curationSectionUpdatedBy"] == "auto:cyclotron"
    relation = site.client.tables["SemanticRelation"][current["curationSectionDecisionRelationId"]]
    assert relation["predicate"] == "site_decision_is" and "95.0% learned from 60 held-out editor Section choices" in current["curationSectionReason"]


@then('the selector\'s decision about "{lineage}" was not recorded')
def step_no_decision(context, lineage):
    assert not [item for item in _site(context).client.tables.get("SemanticRelation", {}).values() if item.get("predicate") == "site_decision_is"]


@then("the section selector was not asked")
def step_no_model(context):
    assert _site(context).model.calls == context.sections_calls_before


@then('the selector was asked about "{lineage}" once')
def step_asked_once(context, lineage):
    assert _site(context).model.calls == 1


@then("the run says there is no approved Section proof")
def step_says_no_proof(context):
    assert "no approved Section proof" in _site(context).last["detail"]


@then("no other Reference was read, decided or changed")
def step_no_other(context):
    site = _site(context)
    now = {key: value for key, value in site.client.tables["Reference"].items() if key.startswith("other-")}
    assert now == context.sections_others_before
    decided = {item.get("subjectLineageId") for item in site.client.tables.get("SemanticRelation", {}).values() if item.get("predicate") == "site_decision_is"}
    assert decided == {"ref-g"}, decided
    assert site.model.calls == 1


@then('the site "{name}" keeps its cyclotron and proof under its own tenant in its own bucket')
def step_own_bucket(context, name):
    site = _site(context, name)
    folder = site.bucket.root / site.bucket_name / "tenants" / name / "site" / "cyclotron"
    assert (folder / "state.tar.gz").exists() and (folder / "section-proof.json").exists()
    other = _site(context, SITE_ONE)
    assert site.bucket_name != other.bucket_name and not [item for item in site.client.tables.get("SemanticRelation", {}).values() if item.get("subjectLineageId") in other.client.tables["Reference"]]


@then("the core section definition listens for the accepted change of a Reference and has no schedule")
def step_definition(context):
    from papyrus_content.agent_definitions import definition

    data = definition.core_definition("section")
    assert data["wakes"] == {"changes": [{"kind": "Reference", "change": "accepted"}]}, data["wakes"]
    assert data["procedure"] == "assign_section" and data["responsibility"] == "section"


@then("an accepted Reference on any site is a wake for the section agent")
def step_feed(context):
    from papyrus_content import agent_listeners, change_feeds
    from papyrus_content.agent_definitions import definition, release
    from papyrus_content.item_change_feed import Site as FeedSite

    index = agent_listeners.build(release.load(None, definition.CORE_DIRECTORY))
    pending = {"id": "r-v1", "lineageId": "r", "versionNumber": 1, "curationStatus": "pending"}
    for tenant in ("alpha", "beta"):
        changes = [item for item in change_feeds.changes_of("Reference", pending, {**pending, "curationStatus": "accepted", "curationStatusUpdatedBy": "ada", "curationActorKind": "human",
                                                                                   "curationStatusUpdatedAt": NOW}, "MODIFY") if item.change == "accepted"]
        wakes = change_feeds.wakes_for(changes[0], index, FeedSite("publication", "https://example.test/graphql", tenant_id=tenant, site_bucket=f"{tenant}-bucket"), thread_of=lambda _: None)
        ours = [wake for wake in wakes if wake["trigger"]["automationId"] == "section"]
        assert len(ours) == 1 and ours[0]["wakeKey"] == "section|r|r-v1|accepted" and ours[0]["procedureKey"] == "assign_section" and ours[0]["tenantId"] == tenant, wakes
