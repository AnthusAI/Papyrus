"""The site's own record: what the deploy writes, and what the runner takes from it instead of from a wake's message."""
import json

import pytest

from papyrus_content import site_runtime_record as records
from papyrus_content.agent_wakes import WakeSiteRejected
from papyrus_content.site_runtime_record_fakes import ParameterStore, records_of, site_record

SITE = "distinctive"
RECORD = site_record(SITE)
OTHER = {"appsyncEndpoint": "https://other.appsync-api.us-east-1.amazonaws.com/graphql", "tenantId": "other", "policyOwner": "other", "siteBucket": "other-bucket", "openaiKeyParameter": "/other/key"}
CARRIED = {name: RECORD[name] for name in records.SITE_FIELDS if RECORD[name] is not None}
FACTS = {**CARRIED, records.PROVIDER_KEYS: {}}
BACKEND = {"site": SITE, "openaiKeyParameter": "/papyrus/shipped/openai-api-key", "providerKeyParameters": {"openai": "/amplify/shared/app/OPENAI_API_KEY"}}


def reader(store, clock=lambda: 0.0):
    return records.SiteRecords(read=lambda site: records.stored_text(store, site), now=clock)


def test_the_parameter_is_named_by_the_site_as_its_queue_is():
    assert records.parameter_name("Machines.On Machines") == "/papyrus/sites/machines-on-machines/runtime"


def test_a_request_gets_its_place_from_the_record():
    assert records_of(RECORD).request_at_its_site({"publicationId": SITE}, SITE) == {"publicationId": SITE, **CARRIED}


def test_a_request_that_still_carries_equal_fields_is_unchanged():
    request = {"publicationId": SITE, **CARRIED}
    assert records_of(RECORD).request_at_its_site(request, SITE) == request


@pytest.mark.parametrize("field", records.SITE_FIELDS)
@pytest.mark.parametrize("value", ["other", "", 7, []])
def test_a_request_that_carries_another_value_is_rejected(field, value):
    with pytest.raises(WakeSiteRejected, match=field) as rejected:
        records_of(RECORD).request_at_its_site({"publicationId": SITE, **CARRIED, field: OTHER[field] if value == "other" else value}, SITE)
    assert rejected.value.queue_site == SITE


@pytest.mark.parametrize("field", ["tenantId", "openaiKeyParameter"])
def test_a_field_the_record_does_not_have_cannot_come_from_the_message(field):
    without = records_of({**RECORD, field: None})
    assert field not in without.request_at_its_site({"publicationId": SITE}, SITE)
    with pytest.raises(WakeSiteRejected, match=field):
        without.request_at_its_site({"publicationId": SITE, field: CARRIED[field]}, SITE)


def test_an_image_rounds_key_parameter_is_the_records_for_its_provider():
    known, image_round = records_of(RECORD), {"imageRound": {"roundId": "r", "provider": "openai"}}
    assert known.request_at_its_site(image_round, SITE)["providerKeyParameter"] == "/amplify/shared/app/OPENAI_API_KEY"
    for wrong in ({**image_round, "providerKeyParameter": "/other/key"}, {"imageRound": {"provider": "gemini"}, "providerKeyParameter": "/other/key"}, {"providerKeyParameter": "/other/key"}):
        with pytest.raises(WakeSiteRejected, match="providerKeyParameter"):
            known.request_at_its_site(wrong, SITE)


@pytest.mark.parametrize("record_required", [False, True])
@pytest.mark.parametrize("stored", [
    "", "not json", "[]", "{}", json.dumps({**RECORD, "version": 2}), json.dumps({**RECORD, "site": "another"}), json.dumps({**RECORD, "appsyncEndpoint": "https://evil.example/graphql"}),
    json.dumps({**RECORD, "appsyncEndpoint": None}), json.dumps({**RECORD, "siteBucket": None}), json.dumps({**RECORD, "siteBucket": "No Bucket"}), json.dumps({**RECORD, "tenantId": "not a tenant!"}),
    json.dumps({**RECORD, "tenantId": 7}), json.dumps({**RECORD, "openaiKeyParameter": "key"}), json.dumps({**RECORD, "providerKeyParameters": ["x"]}), json.dumps({**RECORD, "extra": 1})])
def test_a_malformed_record_refuses_every_wake_whether_or_not_a_record_is_required(stored, record_required, monkeypatch):
    monkeypatch.setattr(records, "SITE_RECORD_REQUIRED", record_required)
    with pytest.raises(WakeSiteRejected, match="is refused"):
        reader(ParameterStore({records.parameter_name(SITE): stored})).request_at_its_site({"publicationId": SITE, **CARRIED}, SITE)


def test_a_message_that_carries_only_the_model_key_parameter_is_accepted_when_it_equals_the_record_or_there_is_no_record(monkeypatch):
    monkeypatch.setattr(records, "SITE_RECORD_REQUIRED", False)
    key_only = {"publicationId": SITE, "openaiKeyParameter": RECORD["openaiKeyParameter"]}
    assert reader(ParameterStore()).request_at_its_site(key_only, SITE) == key_only
    store = ParameterStore()
    store.hold(RECORD)
    assert reader(store).request_at_its_site(key_only, SITE)["openaiKeyParameter"] == RECORD["openaiKeyParameter"]
    with pytest.raises(WakeSiteRejected, match="openaiKeyParameter"):
        reader(store).request_at_its_site({**key_only, "openaiKeyParameter": "/other/key"}, SITE)


def test_this_release_does_not_require_a_record():
    assert records.SITE_RECORD_REQUIRED is False


def test_while_no_record_is_required_a_site_without_one_runs_on_its_message_with_a_warning(monkeypatch, capsys):
    monkeypatch.setattr(records, "SITE_RECORD_REQUIRED", False)
    store = ParameterStore()
    known = reader(store)
    request = {"publicationId": SITE, **OTHER, "imageRound": {"provider": "openai"}, "providerKeyParameter": "/other/key"}
    assert known.request_at_its_site(request, SITE) == request
    warning = json.loads(capsys.readouterr().out)
    assert (warning["level"], warning["warning"], warning["site"], warning["parameter"]) == ("WARNING", "site_record_missing", SITE, "/papyrus/sites/distinctive/runtime")
    assert "'distinctive'" in warning["message"] and "/papyrus/sites/distinctive/runtime" in warning["message"]
    store.hold(RECORD)
    with pytest.raises(WakeSiteRejected, match="appsyncEndpoint"):
        known.request_at_its_site(request, SITE)
    assert known.request_at_its_site({}, SITE) == CARRIED and capsys.readouterr().out == ""


def test_once_a_record_is_required_a_site_without_one_runs_nothing_and_the_miss_is_not_kept(monkeypatch):
    monkeypatch.setattr(records, "SITE_RECORD_REQUIRED", True)
    store = ParameterStore()
    known = reader(store)
    with pytest.raises(WakeSiteRejected, match="has no record"):
        known.request_at_its_site({"publicationId": SITE, **CARRIED}, SITE)
    store.hold(RECORD)
    assert known.request_at_its_site({}, SITE) == CARRIED


@pytest.mark.parametrize("record_required", [False, True])
def test_a_record_that_cannot_be_read_refuses_the_wake_whether_or_not_a_record_is_required(record_required, monkeypatch):
    monkeypatch.setattr(records, "SITE_RECORD_REQUIRED", record_required)

    def denied(site):
        raise PermissionError("denied")
    with pytest.raises(WakeSiteRejected, match="could not be read"):
        records.SiteRecords(read=denied).request_at_its_site(CARRIED, SITE)


def test_a_record_is_kept_for_a_minute_and_read_again_when_a_request_disagrees_with_it():
    store, clock = ParameterStore(), [0.0]
    store.hold(RECORD)
    known = reader(store, lambda: clock[0])
    known.request_at_its_site({}, SITE)
    known.request_at_its_site(CARRIED, SITE)
    assert len(store.reads) == 1
    store.hold({**RECORD, "openaiKeyParameter": "/new/key"})
    assert known.request_at_its_site({"openaiKeyParameter": "/new/key"}, SITE)["openaiKeyParameter"] == "/new/key" and len(store.reads) == 2
    clock[0] = records.SECONDS_A_RECORD_IS_KEPT
    known.request_at_its_site({}, SITE)
    assert len(store.reads) == 3


def test_sites_do_not_share_a_kept_record():
    known = records_of(RECORD, site_record("another"))
    assert known.request_at_its_site({}, SITE)["siteBucket"] == "distinctive-bucket" and known.request_at_its_site({}, "another")["siteBucket"] == "another-bucket"


def test_the_deploy_writes_once_and_an_equal_record_is_not_written_again():
    store = ParameterStore()
    record, warnings = records.record_of_deploy(SITE, FACTS, output=BACKEND)
    assert warnings == [] and record["openaiKeyParameter"] == "/papyrus/shipped/openai-api-key"
    assert records.write_record(store, record, apply=False, knows_the_backend=True)["action"] == "created" and store.writes == []
    assert records.write_record(store, record, apply=True, knows_the_backend=True)["action"] == "created"
    assert records.write_record(store, record, apply=True, knows_the_backend=True)["action"] == "unchanged" and len(store.writes) == 1
    assert reader(store).request_at_its_site({}, SITE)["openaiKeyParameter"] == "/papyrus/shipped/openai-api-key"


def test_a_changed_or_malformed_record_is_replaced():
    store = ParameterStore({records.parameter_name(SITE): "broken"})
    assert records.write_record(store, RECORD, apply=True, knows_the_backend=True)["action"] == "updated"
    result = records.write_record(store, {**RECORD, "siteBucket": "new-bucket"}, apply=True, knows_the_backend=True)
    assert result["changed"] == ["siteBucket"] and json.loads(store.values[records.parameter_name(SITE)])["siteBucket"] == "new-bucket"


def test_a_shell_without_the_backends_output_cannot_take_a_key_away():
    store = ParameterStore()
    store.hold(RECORD)
    without_key = {**RECORD, "openaiKeyParameter": None, "policyOwner": None}
    with pytest.raises(records.SiteRecordError, match="openaiKeyParameter"):
        records.write_record(store, without_key, apply=True, knows_the_backend=False)
    assert store.writes == []
    assert records.write_record(store, without_key, apply=True, knows_the_backend=True)["changed"] == ["openaiKeyParameter"]


def test_what_the_deploy_does_not_name_comes_from_the_router_publication_and_a_difference_stops_the_deploy():
    router = {"publicationId": SITE, **CARRIED}
    record, warnings = records.record_of_deploy(SITE, {**FACTS, "tenantId": None, "openaiKeyParameter": None}, publications=[router])
    assert (record["tenantId"], record["openaiKeyParameter"], warnings) == (SITE, CARRIED["openaiKeyParameter"], [])
    with pytest.raises(records.SiteRecordError, match="names another openaiKeyParameter than the site's record.*papyrus monitors update"):
        records.record_of_deploy(SITE, FACTS, output=BACKEND, publications=[router])
    record, warnings = records.record_of_deploy(SITE, FACTS, output=BACKEND, publications=[{**router, "openaiKeyParameter": BACKEND["openaiKeyParameter"]}])
    assert record["openaiKeyParameter"] == BACKEND["openaiKeyParameter"] and warnings == []


def test_the_wrong_brand_or_endpoint_or_an_incomplete_deploy_writes_no_record():
    with pytest.raises(records.SiteRecordError, match="The backend here is the site 'another'"):
        records.record_of_deploy(SITE, FACTS, output={**BACKEND, "site": "another"})
    with pytest.raises(records.SiteRecordError, match="another endpoint"):
        records.record_of_deploy(SITE, FACTS, publications=[OTHER])
    with pytest.raises(records.SiteRecordError, match="does not name appsyncEndpoint, siteBucket"):
        records.record_of_deploy(SITE, {})


def test_the_deploy_of_a_site_with_no_tenant_writes_itself_as_the_policy_owner_and_one_with_a_tenant_writes_none():
    facts = {**FACTS, "tenantId": None}
    untenanted, _ = records.record_of_deploy(SITE, facts)
    tenanted, _ = records.record_of_deploy(SITE, FACTS)
    assert untenanted["tenantId"] is None and untenanted["policyOwner"] == SITE
    assert tenanted["policyOwner"] is None and tenanted["tenantId"] == SITE


def test_a_record_that_names_an_owner_beside_a_tenant_or_another_site_is_refused():
    with pytest.raises(records.SiteRecordError, match="policyOwner"):
        records.checked_record(SITE, {**RECORD, "policyOwner": SITE})
    with pytest.raises(records.SiteRecordError, match="policyOwner"):
        records.checked_record(SITE, {**RECORD, "tenantId": None, "policyOwner": "other"})


def test_a_wake_cannot_claim_the_policy_of_another_site_than_its_record_names():
    record = {**RECORD, "tenantId": None, "policyOwner": SITE}
    store = records_of(record)
    assert store.request_at_its_site({"publicationId": SITE}, SITE)["policyOwner"] == SITE
    with pytest.raises(WakeSiteRejected):
        store.request_at_its_site({"publicationId": SITE, "policyOwner": "other"}, SITE)


def test_the_record_of_the_endpoint_is_the_one_record_naming_it_and_none_when_two_do_or_it_cannot_be_read():
    endpoint = "https://abc.appsync-api.us-east-1.amazonaws.com/graphql"

    class Parameters:
        def __init__(self, records):
            self.records = records

        def get_parameters_by_path(self, **options):
            return {"Parameters": [{"Name": f"/papyrus/sites/{site}/runtime", "Value": json.dumps(record)} for site, record in self.records.items()]}

    def record(site, tenant):
        return {"version": records.RECORD_VERSION, "site": site, "appsyncEndpoint": endpoint, "siteBucket": f"{site}-bucket", "tenantId": tenant, "openaiKeyParameter": None, "policyOwner": None}

    only_one = Parameters({"anth-us": record("anth-us", "anth-us")})
    assert records.record_of_the_endpoint(endpoint, parameters=only_one)["tenantId"] == "anth-us"
    assert records.record_of_the_endpoint(endpoint + "x", parameters=only_one) is None
    assert records.record_of_the_endpoint(endpoint, parameters=Parameters({"a": record("a", "a"), "b": record("b", "b")})) is None
    assert records.record_of_the_endpoint(endpoint, parameters=object()) is None


def test_a_router_publication_of_a_tenanted_site_that_names_no_tenant_is_a_warning_not_a_refusal():
    entry = {key: value for key, value in {"publicationId": SITE, **CARRIED}.items() if key != "tenantId"}
    record, warnings = records.record_of_deploy(SITE, FACTS, publications=[entry])
    assert record["tenantId"] == FACTS["tenantId"]
    assert len(warnings) == 1 and "names no tenantId" in warnings[0] and SITE in warnings[0] and "one entry at a time" in warnings[0]


def test_a_publication_that_names_the_sites_tenant_gives_no_warning():
    _, warnings = records.record_of_deploy(SITE, FACTS, publications=[{"publicationId": SITE, **CARRIED}])
    assert warnings == []


def test_an_entry_with_another_id_that_writes_to_the_sites_api_is_named_in_the_warning():
    own = {"publicationId": SITE, **CARRIED}
    elsewhere_named = {"publicationId": "web-" + SITE, "appsyncEndpoint": CARRIED["appsyncEndpoint"]}
    _, warnings = records.record_of_deploy(SITE, FACTS, publications=[own], entries_at_the_endpoint=[own, elsewhere_named])
    assert len(warnings) == 1 and "web-" + SITE in warnings[0] and f"publication {SITE} " not in warnings[0]
