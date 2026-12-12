"""The public address of a site behind the shared edge (features_backend/platform/shared-edge-public-url.feature).

The publication is TypeScript (amplify/publication/s3-projection.ts); the probe in scripts/ synthesizes it."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
TSX = str(REPO_ROOT / "node_modules/.bin/tsx")


def _projection(address: str | None) -> dict | None:
    return {"site": {"name": "Example", "productionUrl": address}} if address else {"site": {"name": "Example"}}


@given('a site behind the shared edge that declares the production address "{address}"')
def edge_site_with_address(context, address: str) -> None:
    context.probe = {"projection": _projection(address), "edge": True}


@given("a site behind the shared edge that declares no production address")
def edge_site_without_address(context) -> None:
    context.probe = {"projection": _projection(None), "edge": True}


@given('a site with a distribution of its own for the host "{host}" that declares the production address "{address}"')
def own_distribution_site(context, host: str, address: str) -> None:
    context.probe = {"projection": _projection(address), "edge": False, "distribution": {"aliases": [host]}}


@when("the site's publication is synthesized")
def synthesize_publication(context) -> None:
    done = subprocess.run([TSX, str(REPO_ROOT / "scripts" / "shared-edge-public-url-probe.ts"), json.dumps(context.probe)],
                          capture_output=True, text=True, cwd=REPO_ROOT, check=True)
    context.synth = json.loads(done.stdout.strip().splitlines()[-1])


@then('the functions get the public address "{address}"')
def functions_get_address(context, address: str) -> None:
    assert context.synth["error"] is None, context.synth
    assert context.synth["publicUrl"] == address, context.synth


@then("the functions get no public address")
def functions_get_none(context) -> None:
    assert context.synth["error"] is None, context.synth
    assert context.synth["publicUrl"] is None, context.synth
    assert context.synth["previewDomains"] == [], context.synth


@then('the MCP app may load the draft preview\'s stylesheets from "{address}"')
def preview_domains(context, address: str) -> None:
    assert context.synth["previewDomains"] == [address], context.synth


@then("the synth stops and says the production address must be an https origin")
def synth_stops(context) -> None:
    assert context.synth["error"] and "must be an https origin" in context.synth["error"], context.synth
    assert context.synth["publicUrl"] is None, context.synth
