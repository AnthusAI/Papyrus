"""The post-deploy render runs only when it could write different pages (features_backend/platform/deploy-render-on-change.feature).

The fingerprint and the custom resource are TypeScript (amplify/publication/render-fingerprint.ts, reproject-on-deploy.ts); the probes in scripts/ run them."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
TSX = str(REPO_ROOT / "node_modules/.bin/tsx")

BASE = {
    "files": {"projection.json": '{"site": {"name": "Example"}}', "css/site.css": "body { color: black; }"},
    "code": "checkout:code-1",
    "publication": {"kind": "s3-projection", "reprojectOnDeploy": True, "cache": {"htmlSMaxAgeSeconds": 300}},
    "plugins": [],
    "environment": {"PAPYRUS_SITE_PUBLIC_URL": "https://example.org"},
}
CHANGES = {
    "the site's stylesheet": lambda inputs: inputs["files"].update({"css/site.css": "body { color: red; }"}),
    "the site's projection.json": lambda inputs: inputs["files"].update({"projection.json": '{"site": {"name": "Renamed"}}'}),
    "a new template file": lambda inputs: inputs["files"].update({"templates/card.html": "<article></article>"}),
    "the code of the content actions": lambda inputs: inputs.update({"code": "checkout:code-2"}),
    "the publication's cache settings": lambda inputs: inputs["publication"]["cache"].update({"htmlSMaxAgeSeconds": 60}),
    "the public origin of the site": lambda inputs: inputs["environment"].update({"PAPYRUS_SITE_PUBLIC_URL": "https://example.net"}),
    "an enabled plugin": lambda inputs: inputs["plugins"].append({"name": "newsletter", "settings": {}}),
}


def run_probe(script: str, argument: dict) -> dict:
    done = subprocess.run([TSX, str(REPO_ROOT / "scripts" / script), json.dumps(argument)], capture_output=True, text=True, cwd=REPO_ROOT, check=True)
    return json.loads(done.stdout.strip().splitlines()[-1])


def fingerprinted(inputs: dict, build_id: int) -> dict:
    return run_probe("render-fingerprint-probe.ts", {**inputs, "buildId": build_id})


@given('a site whose static directory holds "projection.json" and "css/site.css"')
def site_files(context) -> None:
    context.inputs = json.loads(json.dumps(BASE))


@when("build {first:d} and build {second:d} are fingerprinted with the same inputs")
def same_inputs(context, first: int, second: int) -> None:
    context.results = [fingerprinted(context.inputs, first), fingerprinted(context.inputs, second)]


@then("the resource properties of both builds are identical")
def identical(context) -> None:
    first, second = context.results
    assert first["properties"] == second["properties"], context.results


@then('the deploy token starts with "{prefix}" and holds no build id')
def token_form(context, prefix: str) -> None:
    token = context.results[0]["token"]
    assert token.startswith(prefix), token
    assert "job-" not in token and "time-" not in token, token


@when("build {first:d} is fingerprinted, then the inputs change by {change} and build {second:d} is fingerprinted")
def changed_inputs(context, first: int, change: str, second: int) -> None:
    context.results = [fingerprinted(context.inputs, first)]
    changed = json.loads(json.dumps(context.inputs))
    CHANGES[change](changed)
    context.results.append(fingerprinted(changed, second))


@then("the deploy tokens differ")
def tokens_differ(context) -> None:
    first, second = context.results
    assert first["token"] != second["token"], context.results
    assert first["properties"] != second["properties"], context.results


@given('Papyrus {version} whose render code is "{code}"')
def papyrus_release(context, version: str, code: str) -> None:
    context.release = {"version": version, "code": code}


def built_on(context, version: str, code: str, *, ship_hash: bool = True, files: dict | None = None) -> dict:
    release = {"version": version, "code": code, "shipHash": ship_hash, "files": files or {}}
    return fingerprinted({**context.inputs, "release": release}, 1)


@when("a site built on Papyrus {first} and a site built on Papyrus {second} with the same render code are fingerprinted")
def release_bump_same_code(context, first: str, second: str) -> None:
    code = context.release["code"]
    context.results = [built_on(context, first, code), built_on(context, second, code)]


@when('a site built on Papyrus {first} and a site built on Papyrus {second} whose render code is "{code}" are fingerprinted')
def release_bump_new_code(context, first: str, second: str, code: str) -> None:
    context.results = [built_on(context, first, context.release["code"]), built_on(context, second, code)]


@when('a site built on Papyrus {first} and a site built on Papyrus {second} in which "{module}" differs are fingerprinted')
def release_bump_other_module(context, first: str, second: str, module: str) -> None:
    code = context.release["code"]
    context.results = [built_on(context, first, code), built_on(context, second, code, files={module: "def changed():\n    return 2\n"})]


@when('a site built on Papyrus {first} and a site built on Papyrus {second} in which "{module}" also holds the function "{name}" are fingerprinted')
def release_bump_new_function(context, first: str, second: str, module: str, name: str) -> None:
    """The module the render loads gains a function nothing calls (the shape of a release that adds a command's helper next to code the render runs)."""
    code = context.release["code"]
    gained = f"def render(client):\n    return 1\n\n\ndef {name}():\n    return 2\n"
    context.results = [built_on(context, first, code), built_on(context, second, code, files={module: gained})]


@when("a site built on Papyrus {first} and a site built on Papyrus {second} with the same render code are fingerprinted, and neither package ships the hash")
def release_bump_without_hash(context, first: str, second: str) -> None:
    code = context.release["code"]
    context.results = [built_on(context, first, code, ship_hash=False), built_on(context, second, code, ship_hash=False)]


# The handler of the resource: the stack status it reads, and the render function it calls


@given('the stack that runs the update is "{status}"')
def stack_status(context, status: str) -> None:
    context.stack_status = status


@given("the stack status cannot be read")
def stack_status_unreadable(context) -> None:
    context.stack_status_error = True


@then("the render function was invoked once")
def invoked_once(context) -> None:
    assert context.outcome["ok"] and context.outcome["invoked"] == 1, context.outcome
