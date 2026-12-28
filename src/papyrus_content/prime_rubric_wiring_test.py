import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = (ROOT / "infra" / "monitoring" / "papyrus-monitoring.yaml").read_text()
WIRE = (ROOT / "amplify" / "functions" / "monitoring-view" / "wire.ts").read_text()


def test_the_data_api_may_invoke_only_the_narrow_function_and_never_the_router_itself():
    assert 'MONITORING_PRIME_RUBRIC_FUNCTION = "papyrus-monitoring-prime-rubric"' in WIRE
    assert "FunctionName: papyrus-monitoring-prime-rubric" in TEMPLATE
    invoked = re.findall(r"function:\$\{(\w+)\}", WIRE)
    assert sorted(invoked) == ["MONITORING_COLLECTOR_FUNCTION", "MONITORING_PRIME_RUBRIC_FUNCTION"]
    assert "papyrus-monitoring-router" not in WIRE


def test_the_narrow_function_runs_only_the_rubric_entry_point_with_a_short_time_limit():
    function = TEMPLATE.split("  PrimeRubricFunction:\n")[1].split("\n  RouterEnrichmentStoragePolicy:")[0]
    assert "Handler: papyrus_content.monitoring_router.prime_rubric_handler" in function
    assert re.search(r"Timeout: (\d+)", function) and int(re.search(r"Timeout: (\d+)", function).group(1)) <= 170


def test_the_narrow_function_logs_to_the_routers_log_group_which_its_role_may_already_write():
    function = TEMPLATE.split("  PrimeRubricFunction:\n")[1].split("\n  RouterEnrichmentStoragePolicy:")[0]
    assert "LoggingConfig:\n        LogGroup: !Ref RouterLogGroup" in function
    assert "logs:" not in function and "PrimeRubricLogGroup.Arn" not in TEMPLATE
    assert "  PrimeRubricLogGroup:\n    Type: AWS::Logs::LogGroup" in TEMPLATE
