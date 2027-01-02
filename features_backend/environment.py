from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
from pathlib import Path

REQUIRES_CYCLOTRON_TAG = "requires-cyclotron"
CYCLOTRON_MODULE = "decision_flywheel"
OPERATOR_TAG = "operator"
ISOLATION_PENDING_TAG = "isolation-pending"
CHECKLIST_GATE_TAG = "checklist-gate"
DEVELOPMENT_GATE_TAG = "development-gate"
REPO_ROOT = Path(__file__).resolve().parents[1]
OPERATOR_FIXTURE_ROOT = REPO_ROOT / "features_backend" / "fixtures" / "operator-cli"


def _look_steps_up_by_opening_words() -> None:
    """behave loads this file before the step files, so every definition is registered through the faster registry."""
    module_path = Path(__file__).resolve().parent / "step_registry_indexed_by_opening_words.py"
    module_spec = importlib.util.spec_from_file_location("step_registry_indexed_by_opening_words", module_path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    module.look_steps_up_by_opening_words()


_look_steps_up_by_opening_words()


def before_all(context):
    context.repo_root = REPO_ROOT
    context.fixture_root = OPERATOR_FIXTURE_ROOT
    context.tmp_dirs = []
    context.last_result = None


def after_all(context):
    for tmp_dir in getattr(context, "tmp_dirs", []):
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _fake_client_modules():
    """The shared in-memory fake, under every name the step files import it by (`fake_client`, `procedures.newsroom.tests.fake_client`)."""
    return [module for name, module in list(sys.modules.items()) if name.endswith("fake_client") and hasattr(module, "head_stage_key_violations")]


def _check_head_stage_keys(scenario) -> None:
    """After every backend scenario: each story lineage written through the shared fake has at most one head row, and it carries its stage
    (features_backend/platform/story-head-stage-index.feature). A writer that sets a stage or a version state without the head stage key fails here."""
    problems = []
    for module in _fake_client_modules():
        for client in module.INSTANCES:
            problems += module.head_stage_key_violations(client)
        module.INSTANCES.clear()
    if problems and scenario.status != "failed":
        raise AssertionError("head stage key invariant broken in '" + scenario.name + "':\n  " + "\n  ".join(problems))


# Variables that choose a GraphQL lane or a signed-in site. A developer's machine often has a real `papyrus login` session in
# ~/.config/papyrus and a lane in the shell; CI has neither. Every scenario starts like CI: signed out, in an empty sign-in
# directory, with no lane named (the signed-in lane is the default). A scenario that wants a lane or a session sets it (PPY-5f119a).
SIGN_IN_ENVIRONMENT = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_CLI_AUTH_CONFIG", "PAPYRUS_SITE", "PAPYRUS_CLI_STATE_DIR")


def _start_signed_out(context):
    context.sign_in_saved = {name: os.environ.pop(name, None) for name in SIGN_IN_ENVIRONMENT}
    context.sign_in_state_dir = tempfile.mkdtemp(prefix="papyrus-behave-state-")
    os.environ["PAPYRUS_CLI_STATE_DIR"] = context.sign_in_state_dir


def _restore_sign_in(context):
    shutil.rmtree(getattr(context, "sign_in_state_dir", ""), ignore_errors=True)
    for name, value in getattr(context, "sign_in_saved", {}).items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def _start_as_a_person_at_a_terminal():
    from papyrus_content import actor_identity

    os.environ["PAPYRUS_PROVENANCE"] = '{"actorKind":"person"}'
    actor_identity.terminal_is_interactive = lambda: True
    for name in (actor_identity.ACTOR_KIND_VARIABLE, *actor_identity.AGENT_RUNTIME_MARKERS):
        os.environ.pop(name, None)


def before_scenario(context, scenario):
    from papyrus_content.announcements import public_paths

    def offline(url):
        raise OSError("offline in specs")

    public_paths.fetch_text = offline   # a spec never reads a real site's sitemap; one that needs the live address gives its own fetch
    public_paths._cache.clear()
    _start_signed_out(context)
    _start_as_a_person_at_a_terminal()
    for module in _fake_client_modules():
        module.INSTANCES.clear()
    from papyrus_content import cli_user_auth

    context.real_site_enrolls = cli_user_auth.site_enrolls
    cli_user_auth.site_enrolls = lambda config, **kwargs: False
    from papyrus_content import multi_search_research

    multi_search_research.fetch_source = lambda url: None     # no scenario reaches the network; one that reads pages passes its own reader
    if CHECKLIST_GATE_TAG not in scenario.effective_tags:
        # Publishing refuses while a required checklist step is open (docs/story-procedure.md). Scenarios about something else publish Stories freely;
        # only the features tagged @checklist-gate exercise the rule, with the real checklist.
        from unittest import mock

        mock.patch("papyrus_content.story_checklist.require_checklist_closed", lambda client, item: None).start()
    if DEVELOPMENT_GATE_TAG not in scenario.effective_tags:
        # A Story enters review only once its development steps are closed (docs/story-procedure.md). Scenarios about something else move Stories into review
        # freely; only the features tagged @development-gate exercise the rule, with the real checklist.
        from unittest import mock

        mock.patch("papyrus_content.story_checklist.require_development_complete", lambda client, lineage: None).start()
    from unittest import mock
    from papyrus_content import site_tenancy

    mock.patch.object(site_tenancy, "declared_by_the_site_document",
                      lambda client: site_tenancy.DeclaredTenancy(True, client.tenant_id, "the site the scenario runs on") if getattr(client, "tenant_id", None) else site_tenancy.UNKNOWN).start()
    if ISOLATION_PENDING_TAG in scenario.effective_tags:
        scenario.skip("pending: needs the shared stack with two seeded tenants (features_backend/tenancy/tenant-isolation-adversarial.feature)")
        return
    if REQUIRES_CYCLOTRON_TAG in scenario.effective_tags and importlib.util.find_spec(CYCLOTRON_MODULE) is None:
        scenario.skip("decision_flywheel not installed (poetry install --with cyclotron)")
    if OPERATOR_TAG in scenario.effective_tags:
        context.env = os.environ.copy()
        context.config_path = None
        context.last_command = ""
        context.last_result = None
        context.content_store_reads = []
        context.fixture_root_active = True
        context.graphql_stub_endpoint = None


def after_scenario(context, scenario):
    from unittest import mock

    try:
        _check_head_stage_keys(scenario)
    finally:
        _after_scenario_cleanup(context, scenario, mock)


def _after_scenario_cleanup(context, scenario, mock):

    from papyrus_content import cli_user_auth

    mock.patch.stopall()   # patches a scenario started and did not stop (the router's idea sink double)

    cli_user_auth.site_enrolls = context.real_site_enrolls
    if OPERATOR_TAG in scenario.effective_tags:
        graphql_stub_server = getattr(context, "graphql_stub_server", None)
        if graphql_stub_server is not None:
            graphql_stub_server.shutdown()
            graphql_stub_server.server_close()
            context.graphql_stub_server = None
            context.graphql_stub_endpoint = None
        os.environ.clear()
        os.environ.update(context.env)
    _restore_sign_in(context)
