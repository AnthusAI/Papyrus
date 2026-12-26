import boto3
import pytest
from moto import mock_aws

from .monitor_settings import Caller, MonitorSettingsError, Roster, handle

ENDPOINT = "https://aaaaaaaaaaaaaaaaaaaaaaaaaa.appsync-api.us-east-1.amazonaws.com/graphql"
OTHER = "https://bbbbbbbbbbbbbbbbbbbbbbbbbb.appsync-api.us-east-1.amazonaws.com/graphql"
BINDING = {"publication": "mine", "corpusId": "knowledge-corpus-mine", "endpoint": ENDPOINT, "tenantId": "mine", "siteId": "mine", "accountId": "123"}
X_READ = {"connectionFunction": "connection", "cycleCap": "1.00", "cycleDay": 1, "postPrice": "0.005", "userPrice": "0.010"}
ROUTE = {"publicationId": "mine", "site": "mine.example.test", "corpusId": "knowledge-corpus-mine"}
STAMP = iter(f"2026-12-14T10:00:{i:02d}Z" for i in range(60))


@pytest.fixture
def roster():
    with mock_aws():
        table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}, {"AttributeName": "sk", "AttributeType": "S"}])
        yield Roster(table)


def who(groups=("editor",), endpoint=ENDPOINT, scope="publication"):
    return Caller(groups, endpoint, "person", scope=scope, now=lambda: next(STAMP))


def news(**more):
    return {"id": "news-mine", "sourceType": "x-news", "settings": {"binding": BINDING, "xRead": X_READ, "newsModes": {"searches": {"queries": ["a"]}}}, "routing": ROUTE, **more}


def test_an_admin_creates_a_site_monitor_disabled_with_a_hint_and_an_audit_row(roster):
    made = handle(roster, who(("admin",)), "create", news())
    assert "error" not in made, made
    assert made["monitor"]["enabled"] is False and made["monitor"]["yours"] is True and "monitors enable" in made["hint"]
    assert "accountId" not in made["monitor"]["settings"]["binding"]
    audit = [i for i in roster.table.scan()["Items"] if i["sk"].startswith("AUDIT#")]
    assert len(audit) == 1 and audit[0]["actor"] == "person" and set(audit[0]["spend"]) == {"binding", "xRead"} and audit[0]["after"]["binding"] == {"set": True}
    assert roster.ids() == ["news-mine"]


def test_spend_settings_are_an_admins_and_an_editor_is_refused_in_words(roster):
    refused = handle(roster, who(("editor",)), "create", news())
    assert refused["error"] == "forbidden" and "spend settings" in refused["message"]
    handle(roster, who(("admin",)), "create", news())
    again = handle(roster, who(("editor",)), "update", {"id": "news-mine", "settings": {"xRead": {**X_READ, "cycleCap": "999"}}})
    assert again["error"] == "forbidden" and "spend settings" in again["message"]
    edited = handle(roster, who(("editor",)), "update", {"id": "news-mine", "settings": {"newsModes": {"searches": {"queries": ["b"], "everyDays": 1, "windowHours": 24}}}})
    assert edited["changed"] == ["newsModes"] and edited["monitor"]["newsModes"]["searches"]["everyDays"] == 1


def test_every_problem_is_listed_in_one_refusal(roster):
    refused = handle(roster, who(("admin",)), "create", {"id": "Bad Id", "sourceType": "feed", "settings": {}})
    assert refused["error"] == "invalid"
    refused = handle(roster, who(("admin",)), "create", {"id": "f", "sourceType": "feed", "settings": {"nonsense": 1, "color": 2}, "routing": ROUTE})
    assert refused["error"] == "invalid" and len(refused["problems"]) >= 3
    assert any("nonsense" in p for p in refused["problems"]) and any("sourceUrl is needed" in p for p in refused["problems"])
    bad = handle(roster, who(("admin",)), "create", news(settings={"binding": {**BINDING, "accountId": "x"}, "xRead": {**X_READ, "cycleDay": 99}}))
    assert any("numeric X account id" in p for p in bad["problems"]) and any("cycleDay" in p for p in bad["problems"])
    assert roster.ids() == []


def test_a_shared_monitors_source_is_an_admins_for_the_whole_pipeline_and_a_site_changes_only_its_own_routing(roster):
    shared = {"id": "hn", "sourceType": "hn-rss", "settings": {}}
    assert handle(roster, who(("admin",), scope="all"), "create", shared)["monitor"]["shared"] is True
    mine = {"publicationId": "mine", "site": "mine.example.test", "corpusId": "knowledge-corpus-mine"}
    added = handle(roster, who(("admin",), scope="all"), "update", {"id": "hn", "routing": {**mine, "appsyncEndpoint": ENDPOINT}})
    assert added["changed"] == ["routing"]
    editor = who(("editor",))
    assert handle(roster, editor, "update", {"id": "hn", "settings": {"intervalSeconds": 120}})["error"] == "forbidden"
    paused = handle(roster, editor, "disable", {"id": "hn"})   # a site pauses a shared monitor for itself, in its own routing entry
    assert paused["changed"] == ["routing.paused"] and paused["monitor"]["paused"] is True
    assert handle(roster, editor, "enable", {"id": "hn"})["monitor"]["paused"] is False
    assert handle(roster, editor, "update", {"id": "hn", "routing": {"mode": "dry-run"}})["error"] == "forbidden"   # the site's mode is a site admin's
    assert handle(roster, who(("admin",)), "update", {"id": "hn", "routing": {"mode": "dry-run"}})["monitor"]["siteMode"] == "dry-run"
    assert handle(roster, who(("admin",)), "update", {"id": "hn", "routing": {"mode": "live"}})["monitor"]["siteMode"] == "live"
    own = handle(roster, editor, "update", {"id": "hn", "routing": {"criteriaSince": "3"}})
    assert own["changed"] == ["routing"] and own["monitor"]["routing"][0]["criteriaSince"] == "3"
    stranger = handle(roster, who(("editor",), endpoint=OTHER), "update", {"id": "hn", "routing": {"criteriaSince": "9"}})
    assert stranger["error"] == "forbidden"
    assert handle(roster, who(("editor",), endpoint=OTHER), "list", {})["monitors"] == []
    assert [m["id"] for m in handle(roster, editor, "list", {})["monitors"]] == ["hn"]
    assert handle(roster, who(("admin",), scope="all"), "disable", {"id": "hn"})["monitor"]["enabled"] is False
    assert handle(roster, who(("editor",), endpoint=OTHER), "disable", {"id": "hn"})["error"] == "forbidden"   # a site that does not route to it has nothing to pause


def test_nobody_but_an_admin_asks_for_the_whole_pipeline_and_a_non_editor_gets_nothing():
    with pytest.raises(MonitorSettingsError):
        Caller(("editor",), ENDPOINT, "p", scope="all")
    with pytest.raises(MonitorSettingsError):
        Caller(("reader",), ENDPOINT, "p")


def test_enable_and_disable_by_the_owner_and_an_unknown_monitor_is_not_found(roster):
    handle(roster, who(("admin",)), "create", news())
    assert handle(roster, who(), "enable", {"id": "news-mine"})["monitor"]["enabled"] is True
    assert handle(roster, who(), "disable", {"id": "news-mine"})["changed"] == ["enabled"]
    assert handle(roster, who(), "enable", {"id": "nope"})["error"] == "not_found"
    assert handle(roster, who(), "show", {"id": "news-mine"})["monitor"]["settings"].get("binding") is None   # an editor never sees spend settings


def test_run_now_starts_the_collector_for_a_monitor_the_caller_may_change_and_is_refused_otherwise(roster):
    asked = []
    run = lambda caller, op, request: handle(roster, caller, op, request, invoke=asked.append)   # noqa: E731
    handle(roster, who(("admin",)), "create", news())
    assert run(who(), "run", {"id": "news-mine"})["error"] == "invalid"   # disabled: refused in words, not skipped by the collector
    handle(roster, who(), "enable", {"id": "news-mine"})
    started = run(who(), "run", {"id": "news-mine", "modes": ["searches"]})
    assert started["changed"] == ["run"] and "background" in started["hint"] and asked == [{"monitorId": "news-mine", "force": True, "modes": ["searches"]}]
    assert run(who(), "run", {"id": "news-mine", "modes": ["nonsense"]})["error"] == "invalid"
    handle(roster, who(("admin",), scope="all"), "create", {"id": "hn", "sourceType": "hn-rss", "settings": {}})
    handle(roster, who(("admin",), scope="all"), "enable", {"id": "hn"})
    assert run(who(), "run", {"id": "hn"})["error"] == "forbidden"   # a shared monitor is run by an admin for the whole pipeline
    assert run(who(("admin",), scope="all"), "run", {"id": "hn"})["changed"] == ["run"]
    assert handle(roster, who(), "run", {"id": "news-mine"})["error"] == "invalid"   # not configured to run here
    audit = [i["op"] for i in roster.table.scan()["Items"] if i["sk"].startswith("AUDIT#")]
    assert audit.count("run") == 2


def test_the_type_table_is_served_whole_for_the_console_form(roster):
    from .monitoring import SOURCE_TYPES

    answer = handle(roster, who(), "types", {})["types"]
    assert set(answer) == set(SOURCE_TYPES)
    assert {s["name"] for s in answer["feed"]["settings"]} >= {"sourceUrl", "enabled", "intervalSeconds"} and answer["x-news"]["cost"]


LEGACY_HN = {"enabled": True, "limit": 30, "sourceUrl": "https://news.ycombinator.com/rss", "intervalSeconds": 900}   # the hn record as MoM held it: no sourceType, registered with ""


def test_a_record_with_no_type_is_the_hacker_news_feed_as_the_collector_reads_it(roster):
    roster.put("hn", "CONFIG", LEGACY_HN)
    roster.table.put_item(Item={"pk": "MONITORS", "sk": "MONITOR#hn", "sourceType": ""})
    shown = handle(roster, who(("admin",), scope="all"), "show", {"id": "hn"})
    assert "error" not in shown, shown
    assert shown["monitor"]["sourceType"] == "hn-rss" and shown["monitor"]["settings"]["limit"] == 30 and "hn-rss" in shown["types"]
    assert handle(roster, who(("admin",), scope="all"), "list", {})["monitors"][0]["sourceType"] == "hn-rss"


def test_the_first_change_to_a_record_with_no_type_writes_its_type_and_mends_the_roster_row(roster):
    roster.put("hn", "CONFIG", LEGACY_HN)
    roster.table.put_item(Item={"pk": "MONITORS", "sk": "MONITOR#hn", "sourceType": ""})
    done = handle(roster, who(("admin",), scope="all"), "enable", {"id": "hn"})
    assert done["changed"] == ["enabled"], done
    assert roster.get("hn", "CONFIG")["sourceType"] == "hn-rss" and roster.get("hn", "CONFIG")["limit"] == 30
    assert roster.table.get_item(Key={"pk": "MONITORS", "sk": "MONITOR#hn"})["Item"]["sourceType"] == "hn-rss"
    update = handle(roster, who(("admin",), scope="all"), "update", {"id": "hn", "settings": {"intervalSeconds": 1800}})
    assert update["changed"] == ["intervalSeconds"] and roster.get("hn", "CONFIG")["intervalSeconds"] == 1800
    refused = handle(roster, who(("admin",), scope="all"), "update", {"id": "hn", "settings": {"nonsense": 1}})
    assert refused["error"] == "invalid" and any("nonsense is not a setting" in p for p in refused["problems"]) and not any("limit" in p for p in refused["problems"])


def stored_router(roster, monitor_id, publications):
    roster.put(monitor_id, "CONFIG", {"sourceType": "hn", "enabled": True, "intervalSeconds": 3600})
    roster.register(monitor_id, "hn", None)
    roster.put(monitor_id, "CONFIG#router", {"enabled": True, "mode": "live", "decisions": "cyclotron", "publications": publications})
    roster.table.put_item(Item={"pk": f"MONITOR#{monitor_id}", "sk": "STATE#autoAcceptSince#mine", "since": "2026-12-13T00:00:00Z"})


def publication_entry(roster, monitor_id, publication_id="mine"):
    router = roster.get(monitor_id, "CONFIG#router")
    return next(p for p in router["publications"] if p["publicationId"] == publication_id)


OVERRIDE = {"by": "Ryan", "reason": "Ryan chose it on 2026-12-26"}


def test_an_admin_lifts_the_agreement_hold_for_the_whole_site_with_the_account_and_time_recorded_and_nothing_else_changed(roster):
    other_site = {**ROUTE, "publicationId": "other", "appsyncEndpoint": OTHER}
    mine = {**ROUTE, "appsyncEndpoint": ENDPOINT, "autoAccept": {"startBar": 0.97}}
    stored_router(roster, "hn", [other_site, mine])
    stored_router(roster, "papers", [dict(mine)])
    before = roster.get("hn", "CONFIG#router")
    answer = handle(roster, Caller(("admin",), ENDPOINT, "ada@example.test", now=lambda: "2026-12-26T14:00:00Z"), "update", {"id": "hn", "routing": {"autoAccept": {"agreementOverride": OVERRIDE}}, "reason": "Ryan's decision"})
    assert "error" not in answer, answer
    for monitor_id in ("hn", "papers"):
        policy = publication_entry(roster, monitor_id)["autoAccept"]
        assert policy["agreementOverride"] == {**OVERRIDE, "account": "ada@example.test", "at": "2026-12-26T14:00:00Z"}
        assert policy["startBar"] == 0.97
    assert publication_entry(roster, "hn", "other") == next(p for p in before["publications"] if p["publicationId"] == "other")
    assert roster.get("hn", "CONFIG#router")["mode"] == "live"
    assert roster.table.get_item(Key={"pk": "MONITOR#hn", "sk": "STATE#autoAcceptSince#mine"})["Item"]["since"] == "2026-12-13T00:00:00Z"
    audited = [item for item in roster.table.scan()["Items"] if item["sk"].startswith("AUDIT#") and item["pk"] == "MONITOR#papers"]
    assert len(audited) == 1 and audited[0]["actor"] == "ada@example.test"


def test_only_an_admin_may_lift_the_agreement_hold(roster):
    stored_router(roster, "hn", [{**ROUTE, "appsyncEndpoint": ENDPOINT}])
    refused = handle(roster, who(("editor",)), "update", {"id": "hn", "routing": {"autoAccept": {"agreementOverride": OVERRIDE}}})
    assert refused["error"] == "forbidden" and "admin" in refused["message"]
    assert not publication_entry(roster, "hn").get("autoAccept", {}).get("agreementOverride")


def test_naming_no_reason_refuses_the_override_and_null_removes_it_from_every_monitor_of_the_site(roster):
    mine = {**ROUTE, "appsyncEndpoint": ENDPOINT}
    stored_router(roster, "hn", [dict(mine)])
    stored_router(roster, "papers", [dict(mine)])
    admin = who(("admin",))
    refused = handle(roster, admin, "update", {"id": "hn", "routing": {"autoAccept": {"agreementOverride": {"by": "Ryan"}}}})
    assert refused["error"] == "invalid"
    handle(roster, admin, "update", {"id": "hn", "routing": {"autoAccept": {"agreementOverride": OVERRIDE}}})
    handle(roster, admin, "update", {"id": "hn", "routing": {"autoAccept": {"agreementOverride": None}}})
    assert [publication_entry(roster, monitor_id).get("autoAccept", {}).get("agreementOverride") for monitor_id in ("hn", "papers")] == [None, None]
