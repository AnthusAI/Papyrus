"""Steps for features_backend/platform/lambda-environment-budget.feature.

The site backend is synthesized by scripts/synth-backend-with-options.mts (no bundling, no deploy); a single function by
scripts/lambda-environment-budget-probe.mts, which also measures synthesized templates. Both print what the steps check.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
BUDGET = 3800
SNAPSHOT_SETTINGS_VARIABLE = "PAPYRUS_READER_SNAPSHOT_SETTINGS"


def run_tsx(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["npx", "tsx", *arguments], cwd=REPO_ROOT, capture_output=True, text=True)


def last_json_line(run: subprocess.CompletedProcess):
    lines = [line for line in run.stdout.splitlines() if line.startswith(("{", "["))]
    assert lines, f"no JSON from the probe (exit {run.returncode}): {run.stderr[-3000:] or run.stdout[-3000:]}"
    return json.loads(lines[-1])


@given('a site backend config with the reader-steering plugin and the live page prefix "{prefix}"')
def site_config_with_reader_and_live_prefix(context, prefix):
    context.live_prefix = prefix
    context.site_backend_config = {
        "brandId": "budget-site",
        "plugins": [{"name": "reader-steering", "dimensions": ["real"], "computeRoleArn": "arn:aws:iam::123456789012:role/compute"}],
        "publication": {"kind": "s3-projection", "cache": {"livePrefixes": [prefix]}},
    }


@when("that site backend is synthesized without bundling")
def synthesize_site_backend(context):
    folder = tempfile.TemporaryDirectory()
    context.add_cleanup(folder.cleanup)
    out = Path(folder.name) / "cdk.out"
    run = run_tsx("scripts/synth-backend-with-options.mts", str(out), json.dumps(context.site_backend_config))
    assert run.returncode == 0, f"the site backend did not synthesize: {run.stderr[-4000:] or run.stdout[-4000:]}"
    context.synth_out = out
    context.synth_facts = json.loads((out / "synth-facts.json").read_text())
    context.templates = [json.loads(path.read_text()) for path in out.glob("*.template.json")]


def function_environments(context):
    for template in context.templates:
        for logical_id, resource in (template.get("Resources") or {}).items():
            if resource.get("Type") == "AWS::Lambda::Function":
                yield logical_id, (resource.get("Properties", {}).get("Environment") or {}).get("Variables") or {}


@then("the content-actions bundle gets papyrus_settings.json with the reader-steering snapshot settings and the live page prefix")
def bundle_holds_settings(context):
    generated = [entry for entry in context.synth_facts["contentActionsSiteFiles"] or [] if entry.get("to") == "papyrus_settings.json"]
    assert len(generated) == 1, context.synth_facts["contentActionsSiteFiles"]
    document = json.loads(generated[0]["content"])
    snapshot = document["plugins"]["reader-steering"]
    assert snapshot["dimensions"] == ["real"], snapshot
    assert "karma" in snapshot and "ranking" in snapshot, snapshot
    assert document["publication"] == {"livePrefixes": [context.live_prefix]}, document


@then("no function's environment holds the snapshot settings or the live page prefixes")
def no_environment_holds_settings(context):
    seen = 0
    for logical_id, variables in function_environments(context):
        seen += 1
        assert SNAPSHOT_SETTINGS_VARIABLE not in variables, logical_id
        assert "PAPYRUS_HTML_LIVE_PREFIXES" not in variables, logical_id
        assert not any(isinstance(value, str) and context.live_prefix in value for value in variables.values()), (logical_id, variables)
    assert seen > 10, f"only {seen} functions were synthesized"


@then("every function's environment in that backend is under the environment budget")
def every_function_under_budget(context):
    measured = last_json_line(run_tsx("scripts/lambda-environment-budget-probe.mts", "--templates", str(context.synth_out)))
    assert measured, "no functions measured"
    over = [(entry["function"], entry["total"]) for entry in measured if entry["total"] > BUDGET]
    assert not over, over
    content_actions = [entry for entry in measured if entry["function"].startswith("papyruscontentactions")]
    assert len(content_actions) == 1 and content_actions[0]["total"] > 0, content_actions


@then("the search document consumer is in that backend")
def search_document_consumer_present(context):
    names = [variables for _, variables in function_environments(context) if "PAPYRUS_SEARCH_DOCUMENT_BUCKET" in variables]
    assert names, "no function holds the search document's bucket: the backend was synthesized without the search document"


@then("the content-actions environment names the storage bucket only as PAPYRUS_MEDIA_BUCKET_NAME")
def content_actions_names_bucket_once(context):
    found = [(logical_id, variables) for logical_id, variables in function_environments(context) if logical_id.startswith("papyruscontentactions")]
    assert len(found) == 1, [logical_id for logical_id, _ in found]
    logical_id, variables = found[0]
    assert "PAPYRUS_MEDIA_BUCKET_NAME" in variables, (logical_id, sorted(variables))
    for duplicate in ("papyrusMedia_BUCKET_NAME", "PAPYRUS_SEARCH_DOCUMENT_BUCKET"):
        assert duplicate not in variables, (logical_id, duplicate)


def probe(context, spec):
    context.probe = last_json_line(run_tsx("scripts/lambda-environment-budget-probe.mts", json.dumps(spec)))


@given("a function whose environment holds two short names")
def function_with_short_names(context):
    context.spec = {"variables": {"PAPYRUS_SITE_BUCKET": "site-bucket", "PAPYRUS_TABLE": "Item-abc-NONE"}}


@given("a function whose environment holds a 4,000-byte settings blob, a table ARN and a one-letter flag")
def function_with_blob(context):
    context.blob = "x" * 4000
    context.spec = {"variables": {"PAPYRUS_FLAG": "y", "PAPYRUS_SETTINGS_BLOB": context.blob, "PAPYRUS_TABLE_ARN": {"arn": "Table"}}}


@given("a function whose environment Amplify replaces by a property override holding a 4,000-byte value")
def function_with_override(context):
    context.spec = {"variables": {"PAPYRUS_FLAG": "y"}, "override": {"PAPYRUS_FLAG": "y", "AMPLIFY_SSM_ENV_CONFIG": "z" * 4000}}


@when("its stack is synthesized with the environment budget check")
def synthesize_probe(context):
    probe(context, context.spec)


@then("the stack synthesizes")
def stack_synthesizes(context):
    assert context.probe["synthesized"] is True, context.probe
    assert context.probe["errors"] == [], context.probe["errors"]


@then("the environment measures exactly the bytes of its names and values")
def measures_exactly(context):
    expected = sum(len(name.encode()) + len(value.encode()) for name, value in context.spec["variables"].items())
    assert context.probe["size"]["total"] == expected, (context.probe["size"], expected)
    assert not any(entry["estimated"] for entry in context.probe["size"]["entries"])


@then("the synth fails before anything is deployed")
def synth_fails(context):
    assert context.probe["synthesized"] is False, context.probe
    assert "Validation failed" in context.probe["synthError"], context.probe["synthError"][:500]
    assert len(context.probe["errors"]) == 1, context.probe["errors"]


@then("the error names the function and the 3,800-byte budget")
def error_names_function_and_budget(context):
    error = context.probe["errors"][0]
    assert "Site/ContentActions/Resource" in error, error
    assert f"over the {BUDGET}-byte budget" in error, error
    assert context.probe["budget"] == BUDGET and context.probe["limit"] == 4096


@then("the error lists the blob, then the ARN marked as estimated, then the flag, each with its size")
def error_lists_variables(context):
    listing = context.probe["errors"][0].split("Variables, largest first: ", 1)[1]
    blob_bytes = len("PAPYRUS_SETTINGS_BLOB") + len(context.blob)
    pattern = rf"^PAPYRUS_SETTINGS_BLOB {blob_bytes}, PAPYRUS_TABLE_ARN (\d+) \(estimated\), PAPYRUS_FLAG 13\.$"
    match = re.match(pattern, listing)
    assert match, listing
    assert int(match.group(1)) > len("PAPYRUS_TABLE_ARN") + 100, "an ARN is counted at an ARN's size"


@then("the error names the variable the override set")
def error_names_override_variable(context):
    assert "AMPLIFY_SSM_ENV_CONFIG 4022" in context.probe["errors"][0], context.probe["errors"][0]


@given("a newsletter site with {count:d} URL types in its urls settings")
def newsletter_site_with_large_urls(context, count):
    context.newsletter_urls = {"style": "directory", "types": {f"type-{n}": {"base": f"base-{n}", "label": f"Label number {n}"} for n in range(count)}}
    context.newsletter_lists = [{"id": "weekly", "name": "Weekly roundup", "description": "The week.", "kind": "roundup", "issueType": "post", "types": ["article"], "archivePath": "/roundup/", "schedule": {"timezone": "America/New_York"}}]
    context.newsletter_theme = {"accent": "#C6F432", "font": "Georgia"}
    context.newsletter_config = {
        "siteId": "shipped", "siteOrigin": "https://shipped.example", "basePath": "", "sendingDomain": "shipped.example", "fromAddress": "news@shipped.example",
        "fromName": "Shipped", "configurationSet": "shipped", "siteUrls": context.newsletter_urls, "lists": context.newsletter_lists, "theme": context.newsletter_theme,
    }


@when("the newsletter function's environment and bundle are made")
def newsletter_environment_made(context):
    run = run_tsx("scripts/newsletter-environment-probe.mts", json.dumps(context.newsletter_config))
    assert run.returncode == 0, run.stderr[-3000:] or run.stdout[-3000:]
    context.newsletter_probe = last_json_line(run)


@then("the environment holds names and ids only and is under the environment budget")
def newsletter_environment_small(context):
    probe = context.newsletter_probe
    assert not {"SITE_URLS_JSON", "LISTS_JSON", "THEME_JSON"} & set(probe["environment"]), probe["environment"].keys()
    assert probe["environmentBytes"] < BUDGET, probe["environmentBytes"]


@then("the settings as variables would have been over Lambda's 4,096-byte limit")
def newsletter_settings_would_not_fit(context):
    assert context.newsletter_probe["asVariablesBytes"] > 4096, context.newsletter_probe["asVariablesBytes"]


@then("the function loads the bundle and reads the same urls, lists and theme")
def newsletter_function_reads_same(context):
    from papyrus_content.bundled_settings import ENVIRONMENT_FILE, load_bundled_environment
    from papyrus_content.newsletter.handler import Settings
    from papyrus_content.story_address import SiteAddresses

    file = context.newsletter_probe["file"]
    assert file["name"] == ENVIRONMENT_FILE
    folder = tempfile.TemporaryDirectory()
    context.add_cleanup(folder.cleanup)
    (Path(folder.name) / ENVIRONMENT_FILE).write_text(json.dumps(file["variables"]), encoding="utf-8")
    environment = dict(context.newsletter_probe["environment"])
    load_bundled_environment(environment, Path(folder.name))
    settings = Settings.from_environment(environment)
    assert settings.addresses == SiteAddresses.from_urls(context.newsletter_urls)
    assert settings.theme == context.newsletter_theme
    assert [entry["id"] for entry in settings.lists] == ["weekly"]
