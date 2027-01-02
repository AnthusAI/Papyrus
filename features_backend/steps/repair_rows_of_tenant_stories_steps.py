"""Steps for the repair of checklist steps and index keys that belong to Stories naming a tenant."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from papyrus_content.tenant_adoption import apply_repair_of_rows_of_tenant_stories, plan_repair_of_rows_of_tenant_stories  # noqa: E402
from papyrus_content.tenant_adoption_test import MUTATION_PATTERN, LegacyBackend  # noqa: E402
from procedures.newsroom.tests.test_tenancy import tenant_client  # noqa: E402

TENANT_STORY = "content-item-rivers"
STEP_SAVED_WITH_NO_TENANT = f"step-{TENANT_STORY}-illustration-v2"
STORY_VERSION_WITH_A_BARE_KEY = f"{TENANT_STORY}-v1"
ROWS_THAT_MUST_STAY_WITHOUT_A_TENANT = ("item-archive-letter", "step-item-archive-letter-draft-v1", "item-page-about")


def mutations_sent(backend) -> int:
    return sum(1 for query, _ in backend.queries if MUTATION_PATTERN.search(query))


@given('a site where the tenant "{tenant}" has a published Story with a checklist')
def step_site_with_a_tenant_story(context, tenant):
    context.site = LegacyBackend()
    context.site.tables = {"Item": {
        f"{TENANT_STORY}-v2": {"id": f"{TENANT_STORY}-v2", "lineageId": TENANT_STORY, "type": "article", "tenantId": tenant, "typeStatus": f"{tenant}#article#published",
                               "headStageKey": f"{tenant}#published", "updatedAt": "2026-11-13T19:00:00.000Z"},
        f"step-{TENANT_STORY}-draft-v1": {"id": f"step-{TENANT_STORY}-draft-v1", "lineageId": f"step-{TENANT_STORY}-draft", "type": "sub-task", "tenantId": tenant,
                                          "parentLineageId": TENANT_STORY, "typeStatus": f"{tenant}#sub-task#done", "updatedAt": "2026-11-13T19:05:00.000Z"},
    }}


@given("one step of that Story was saved with no tenant")
def step_one_step_with_no_tenant(context):
    context.site.tables["Item"][STEP_SAVED_WITH_NO_TENANT] = {
        "id": STEP_SAVED_WITH_NO_TENANT, "lineageId": f"step-{TENANT_STORY}-illustration", "type": "sub-task", "parentLineageId": TENANT_STORY,
        "slug": f"step-{TENANT_STORY}-illustration", "typeStatus": "sub-task#skipped", "updatedAt": "2026-11-13T19:11:00.000Z"}


@given("one version of that Story holds its type and status key without the tenant")
def step_one_version_with_a_bare_key(context):
    context.site.tables["Item"][STORY_VERSION_WITH_A_BARE_KEY] = {
        "id": STORY_VERSION_WITH_A_BARE_KEY, "lineageId": TENANT_STORY, "type": "article", "tenantId": "mom", "typeStatus": "article#published",
        "updatedAt": "2026-11-12T08:00:00.000Z"}


@given("the site also holds a Story with no tenant, with a checklist step, and a page with no tenant")
def step_rows_that_rightly_have_no_tenant(context):
    context.site.tables["Item"].update({
        "item-archive-letter": {"id": "item-archive-letter", "lineageId": "item-archive-letter", "type": "article", "typeStatus": "article#published"},
        "step-item-archive-letter-draft-v1": {"id": "step-item-archive-letter-draft-v1", "type": "sub-task", "parentLineageId": "item-archive-letter", "typeStatus": "sub-task#done"},
        "item-page-about": {"id": "item-page-about", "lineageId": "item-page-about", "type": "page", "typeStatus": "page#draft"},
    })
    context.rows_before = copy.deepcopy(context.site.tables["Item"])


@when('the repair of rows of tenant Stories is planned for the tenant "{tenant}"')
def step_plan_the_repair(context, tenant):
    context.mutations_before = mutations_sent(context.site)
    context.repair = plan_repair_of_rows_of_tenant_stories(tenant_client(context.site, None), tenant).to_dict()


@when('the repair of rows of tenant Stories is applied for the tenant "{tenant}"')
def step_apply_the_repair(context, tenant):
    client = tenant_client(context.site, None)
    apply_repair_of_rows_of_tenant_stories(client, plan_repair_of_rows_of_tenant_stories(client, tenant))


@when('the repair of rows of tenant Stories is applied for the tenant "{tenant}" to the steps only')
def step_apply_the_repair_to_steps_only(context, tenant):
    client = tenant_client(context.site, None)
    apply_repair_of_rows_of_tenant_stories(client, plan_repair_of_rows_of_tenant_stories(client, tenant, only_steps=True))


@given("the head version of an unrated published Story of the tenant holds its head stage key without the tenant")
def step_published_head_with_a_bare_key(context):
    context.site.tables["Item"]["content-item-bridges-v3"] = {
        "id": "content-item-bridges-v3", "lineageId": "content-item-bridges", "type": "article", "stage": "published", "tenantId": "mom",
        "typeStatus": "mom#article#published", "headStageKey": "published", "updatedAt": "2026-10-30T10:00:00.000Z"}


@then("that head version still holds its head stage key as it was")
def step_head_stage_key_untouched(context):
    assert context.site.tables["Item"]["content-item-bridges-v3"]["headStageKey"] == "published"


@then("the repair's report names the head index backfill as the command that checks head stage keys")
def step_report_names_the_backfill(context):
    import contextlib
    import io

    from papyrus_content.tenant_adoption_commands import report_repair_of_rows_of_tenant_stories

    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        report_repair_of_rows_of_tenant_stories(tenant_client(context.site, None), "mom", apply=False, as_json=False)
    assert "PAPYRUS_TENANT_ID=mom papyrus stories backfill-head-index --dry-run" in printed.getvalue(), printed.getvalue()


@then("the Story version's type and status key is still without the tenant")
def step_the_version_is_untouched(context):
    assert context.site.tables["Item"][STORY_VERSION_WITH_A_BARE_KEY]["typeStatus"] == "article#published"


@then("it would give the tenant to {count:d} checklist step and name it with its Story")
def step_would_adopt_the_step(context, count):
    listed = context.repair["stepsGivenTheTenant"]
    assert [(row["id"], row["story"]) for row in listed] == [(STEP_SAVED_WITH_NO_TENANT, TENANT_STORY)][:count], listed
    assert listed[0]["changes"]["typeStatus"] == {"was": "sub-task#skipped", "willBe": "mom#sub-task#skipped"}, listed
    assert listed[0]["changes"]["tenantId"] == {"was": None, "willBe": "mom"}, listed


@then("it would put the tenant in front of the index keys of {count:d} row")
def step_would_prefix_the_keys(context, count):
    listed = context.repair["keysGivenTheTenant"]
    assert len(listed) == count and listed[0]["id"] == STORY_VERSION_WITH_A_BARE_KEY, listed
    assert listed[0]["changes"] == {"typeStatus": {"was": "article#published", "willBe": "mom#article#published"}}, listed


@then("the repair has written nothing to the site")
def step_nothing_written(context):
    assert mutations_sent(context.site) == context.mutations_before


@then("it counts {count:d} checklist step left alone because its Story names no tenant")
def step_counts_steps_left_alone(context, count):
    assert context.repair["stepsWithNoTenantLeftAlone"] == {"its Story names no tenant": count}, context.repair


@then("it counts the other rows with no tenant by type: {articles:d} article and {pages:d} page")
def step_counts_other_rows(context, articles, pages):
    assert context.repair["otherRowsWithNoTenantByType"] == {"article": articles, "page": pages}, context.repair


@then('the step carries the tenant "{tenant}" and its type and status key has the tenant in front')
def step_the_step_is_repaired(context, tenant):
    step = context.site.tables["Item"][STEP_SAVED_WITH_NO_TENANT]
    assert step["tenantId"] == tenant and step["typeStatus"] == f"{tenant}#sub-task#skipped", step


@then("the step's last-updated time is unchanged")
def step_the_time_is_kept(context):
    assert context.site.tables["Item"][STEP_SAVED_WITH_NO_TENANT]["updatedAt"] == "2026-11-13T19:11:00.000Z"


@then("the Story version's type and status key has the tenant in front")
def step_the_version_is_repaired(context):
    version = context.site.tables["Item"][STORY_VERSION_WITH_A_BARE_KEY]
    assert version["typeStatus"] == "mom#article#published" and version["updatedAt"] == "2026-11-12T08:00:00.000Z", version


@then("the rows with no tenant are exactly as they were")
def step_untenanted_rows_untouched(context):
    for row_id in ROWS_THAT_MUST_STAY_WITHOUT_A_TENANT:
        assert context.site.tables["Item"][row_id] == context.rows_before[row_id], row_id


@then("it would change no row")
def step_would_change_nothing(context):
    assert context.repair["pendingWrites"] == 0, context.repair
