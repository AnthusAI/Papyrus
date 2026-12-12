"""The budget alert address is typed at apply time (story PPY-f412bb, features/account-budget-typed-address.feature).

Nothing here calls AWS: the cloud is the scripted AccountCloud of test_account_stacks.py. The address is a placeholder on a reserved domain.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import test_account_stacks as base  # noqa: E402

sd, AccountCloud, stack_cfg = base.sd, base.AccountCloud, base.stack_cfg
ROOT = base.ROOT
TEMPLATE = ROOT / "infra" / "account" / "stacks" / "budget.yaml"
ADDRESS = "alerts@example.invalid"
OTHER_ADDRESS = "someone-else@example.invalid"
BUDGET = stack_cfg("acct-budget", "budget.yaml", parameters={"BudgetName": "monthly", "AlertEmail": {"fromEnv": "BUDGET_ALERT_EMAIL", "keepPrevious": True}},
                   capabilities=["CAPABILITY_IAM"])
EXISTING = {"acct-budget": {"StackStatus": "CREATE_COMPLETE", "Parameters": [{"ParameterKey": "BudgetName", "ParameterValue": "monthly"},
                                                                             {"ParameterKey": "AlertEmail", "ParameterValue": "****"}]}}


def make(tmp_path, cloud, stacks, env=None):
    """A context whose budget.yaml is the real template, not the stand-in of test_account_stacks."""
    ctx = base.make(tmp_path, cloud, stacks, env=env)
    (tmp_path / "budget.yaml").write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    return ctx


def template() -> dict:
    return sd.parse_template(TEMPLATE.read_text(encoding="utf-8"))


def pattern() -> re.Pattern:
    return re.compile(template()["Parameters"]["AlertEmail"]["AllowedPattern"])


# --- the template ---------------------------------------------------------------------------------------------------------------------


def test_the_address_is_a_noecho_string_and_no_ssm_parameter_is_involved():
    text = TEMPLATE.read_text(encoding="utf-8")
    param = template()["Parameters"]["AlertEmail"]
    assert param["Type"] == "String" and param["NoEcho"] is True and "AllowedPattern" in param
    assert "AWS::SSM" not in text and "ssm" not in text.lower()


def test_the_budget_carries_the_prospectus_cost_tags():
    """PPY-25e0d7 cost tags on the account's budget (owner account, the papyrus app, no deployment: it watches the whole account). The tags are
    ResourceTags, which CloudFormation updates in place, so adding them is a Modify that also lets an adopted stack store a newer template."""
    tags = {t["Key"]: t["Value"] for t in template()["Resources"]["MonthlyBudget"]["Properties"]["ResourceTags"]}
    assert tags == {"anthus:account": "owner", "anthus:app": "papyrus", "anthus:cost-key": "owner/papyrus/"}
    assert tags["anthus:cost-key"] == f"{tags['anthus:account']}/{tags['anthus:app']}/"


def test_the_pattern_accepts_an_address_and_refuses_the_old_ssm_name_and_other_shapes():
    ok = pattern()
    assert ok.match(ADDRESS) and ok.match("a.b+c@sub.example.invalid")
    for bad in ("/demo/budget-alert-email", "demo/budget-alert-email", "no-at-sign.example", "a@b", "two@@example.invalid", "a b@example.invalid", ""):
        assert not ok.match(bad), bad


def test_the_resources_are_unchanged_retained_and_use_the_parameter_in_every_notification():
    budget = template()["Resources"]["MonthlyBudget"]
    assert budget["DeletionPolicy"] == "Retain" and budget["UpdateReplacePolicy"] == "Retain"
    notes = budget["Properties"]["NotificationsWithSubscribers"]
    assert [n["Notification"]["Threshold"] for n in notes] == [50, 80, 100]
    assert all(n["Subscribers"] == [{"SubscriptionType": "EMAIL", "Address": {"Ref": "AlertEmail"}}] for n in notes)


def test_the_description_keeps_the_adopted_budget_caveat_and_no_address_is_written_down():
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "must equal the live subscriber" in text and "replaces the budget" in text
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text.replace("^[^@\\\\s]+@[^@\\\\s]+\\\\.[^@\\\\s]+$", ""))


@pytest.mark.skipif(shutil.which("cfn-lint") is None, reason="cfn-lint is not installed")
def test_cfn_lint_passes():
    result = subprocess.run(["cfn-lint", str(TEMPLATE)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


# --- the deployer: typed once, kept afterwards ----------------------------------------------------------------------------------------


def test_the_variable_wins_and_is_passed_as_the_value(tmp_path):
    cloud = AccountCloud(stacks=EXISTING, changes={"update": []})
    sd.deploy_stack(make(tmp_path, cloud, [BUDGET], env={"BUDGET_ALERT_EMAIL": OTHER_ADDRESS}), BUDGET)
    assert {"ParameterKey": "AlertEmail", "ParameterValue": OTHER_ADDRESS} in cloud.created[0]["parameters"]


def test_a_later_apply_without_the_variable_keeps_the_previous_value(tmp_path):
    cloud = AccountCloud(stacks=EXISTING, changes={"update": []})
    sd.deploy_stack(make(tmp_path, cloud, [BUDGET], env={}), BUDGET)
    assert {"ParameterKey": "AlertEmail", "UsePreviousValue": True} in cloud.created[0]["parameters"]
    assert not any(p["ParameterKey"] == "AlertEmail" and "ParameterValue" in p for p in cloud.created[0]["parameters"])


def test_a_stack_that_does_not_exist_needs_the_variable(tmp_path):
    for env in ({}, {"BUDGET_ALERT_EMAIL": ""}):
        cloud = AccountCloud()
        with pytest.raises(sd.Stop, match="BUDGET_ALERT_EMAIL"):
            sd.deploy_stack(make(tmp_path, cloud, [BUDGET], env=env), BUDGET)
        assert cloud.created == [] and cloud.log == []


def test_a_stack_that_lacks_the_parameter_needs_the_variable(tmp_path):
    cloud = AccountCloud(stacks={"acct-budget": {"StackStatus": "CREATE_COMPLETE", "Parameters": [{"ParameterKey": "BudgetName", "ParameterValue": "monthly"}]}})
    with pytest.raises(sd.Stop, match="BUDGET_ALERT_EMAIL"):
        sd.deploy_stack(make(tmp_path, cloud, [BUDGET], env={}), BUDGET)
    assert cloud.created == []


def test_plan_notes_instead_of_stopping_and_says_when_the_value_is_kept(tmp_path):
    missing = make(tmp_path, AccountCloud(), [BUDGET], env={})
    sd.plan_stack(missing, BUDGET)
    assert "BUDGET_ALERT_EMAIL" in "\n".join(missing.messages) and missing.failed_checks == []
    kept = make(tmp_path, AccountCloud(stacks=EXISTING), [BUDGET], env={})
    values, notes = sd.resolve_parameters(kept, BUDGET, strict=False)
    assert "AlertEmail" not in values and any("keeps its previous value" in n for n in notes)


def test_from_env_without_keep_previous_is_unchanged(tmp_path):
    plain = stack_cfg("acct-budget", "budget.yaml", parameters={"BudgetName": "monthly", "AlertEmail": {"fromEnv": "BUDGET_ALERT_EMAIL"}})
    cloud = AccountCloud(stacks=EXISTING)
    with pytest.raises(sd.Stop, match="unset or empty"):
        sd.deploy_stack(make(tmp_path, cloud, [plain], env={}), plain)
    assert cloud.created == []


def test_the_plan_function_keeps_only_the_named_parameters():
    params = {"A": {"Type": "String"}, "B": {"Type": "String"}}
    current = {"A": "a", "B": "b"}
    assert sd.parameter_plan({"A": params["A"]}, current, {}, False, frozenset({"A"})) == [{"ParameterKey": "A", "UsePreviousValue": True}]
    with pytest.raises(sd.Stop, match="B has no default"):   # B is not named, so a missing value is still an error
        sd.parameter_plan(params, current, {}, False, frozenset({"A"}))


# --- the address is never printed ----------------------------------------------------------------------------------------------------


def test_the_address_is_in_no_output_stream_in_deploy_plan_or_a_refused_change(tmp_path, capsys):
    changes = {"update": [base.change("MonthlyBudget", rtype="AWS::Budgets::Budget")], "create": [base.change("MonthlyBudget", "Add", rtype="AWS::Budgets::Budget")]}
    seen = []
    for stacks in (None, EXISTING):
        cloud = AccountCloud(stacks=stacks, changes=changes)
        ctx = make(tmp_path, cloud, [BUDGET], env={"BUDGET_ALERT_EMAIL": ADDRESS})
        ctx.summary = str(tmp_path / f"summary-{bool(stacks)}.md")
        sd.plan_stack(ctx, BUDGET)
        sd.deploy_stack(ctx, BUDGET)
        seen += ctx.messages + [Path(ctx.summary).read_text()]
    # a deploy that stops names the variable, never the value
    with pytest.raises(sd.Stop) as stop:
        sd.deploy_stack(make(tmp_path, AccountCloud(), [BUDGET], env={}), BUDGET)
    seen.append(str(stop.value))
    captured = capsys.readouterr()
    seen += [captured.out, captured.err]
    assert seen and not any(ADDRESS in text or "example.invalid" in text for text in seen)


def test_the_diff_and_the_changed_check_never_show_the_address(tmp_path):
    cloud = AccountCloud(stacks=EXISTING)
    ctx = make(tmp_path, cloud, [BUDGET], env={"BUDGET_ALERT_EMAIL": ADDRESS})
    changed, reason = sd.changed_stack(ctx, BUDGET)
    assert ADDRESS not in reason and "example.invalid" not in reason and "****" not in reason.replace("template differs", "")


def test_a_legacy_ssm_name_is_still_one_line_text_so_only_the_pattern_refuses_it():
    """The deployer cannot tell an address from a name; CloudFormation's AllowedPattern refuses the old SSM name at change-set creation."""
    sd.validate_parameters({"AlertEmail": "/demo/budget-alert-email"})
    assert not pattern().match("/demo/budget-alert-email")


# --- baselines and docs ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["baseline.yaml", "baseline-local.yaml"])
def test_the_ssm_read_statement_stays_but_is_marked_legacy(name):
    text = (ROOT / "infra" / "account" / name).read_text(encoding="utf-8")
    assert text.count("Sid: ReadTheBudgetAlertAddress") == text.count("LEGACY (PPY-f412bb)") >= 1


def test_the_docs_no_longer_list_the_ssm_parameter_as_a_person_step_and_explain_the_migration():
    doc = (ROOT / "docs" / "account-pipeline.md").read_text(encoding="utf-8")
    assert "SSM String parameter `/<prefix>/budget-alert-email` with the alert address" not in doc
    assert "### Migrating an existing budget stack" in doc and "read -rs BUDGET_ALERT_EMAIL" in doc and "keepPrevious" in doc
