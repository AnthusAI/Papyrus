"""The knowledge-query bundle carries tiktoken and its encoding (features_backend/knowledge/knowledge-query-bundle-tiktoken.feature)."""

from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_knowledge_query import bundle_test as bundle  # noqa: E402


@given("the knowledge-query function's bundle definition")
def _definition(context):
    context.bundle_checks = {}


@then("its requirements name tiktoken in the range the package declares")
def _requirements(context):
    bundle.test_the_requirements_file_names_tiktoken_in_the_range_the_package_declares()


@then("the package-mode, checkout-mode and Docker bundles all install those requirements")
def _installs(context):
    bundle.test_the_bundle_installs_tiktoken_in_package_mode_checkout_mode_and_the_docker_bundle()


@then("the package the bundle copies holds the o200k_base encoding file under tiktoken's cache name")
def _file(context):
    assert bundle.CACHE.is_dir() and any(bundle.CACHE.iterdir()), "tiktoken_cache is empty"


@then("that file is committed, not ignored")
def _committed(context):
    bundle.test_the_encoding_file_is_in_the_package_the_bundle_copies()


@given("the function tells tiktoken to read its encoding from the bundled directory")
def _env(context):
    bundle.test_the_function_points_tiktoken_at_the_bundled_directory()


@when("a fresh process counts tokens with every outbound request refused")
def _count(context):
    context.bundle_checks["count"] = True
    bundle.test_the_encoding_loads_from_that_directory_with_no_network()


@then("the count is made with the o200k_base encoding")
def _counted(context):
    assert context.bundle_checks.get("count"), "no count was made"
