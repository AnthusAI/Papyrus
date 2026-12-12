from pathlib import Path
import sys

from behave import given, then, when

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
import test_agent_runtime_pipeline as checks  # noqa: E402


class RootReplaced:
    def __init__(self, module, root):
        self.module, self.root, self.original = module, root, module.ROOT

    def __enter__(self):
        self.module.ROOT = self.root

    def __exit__(self, *exception):
        self.module.ROOT = self.original


def zip_name_in(context):
    with RootReplaced(checks.build_package, context.runtime_zip_tree):
        return checks.build_package.code_key(["src/a.py"])


@given("the files the runtime zip is built from")
def step_runtime_zip_files(context):
    import tempfile

    context.runtime_zip_tree = Path(tempfile.mkdtemp())
    (context.runtime_zip_tree / "src").mkdir()
    (context.runtime_zip_tree / "src" / "a.py").write_text("one")
    context.runtime_zip_name = zip_name_in(context)


@when("one of those files changes")
def step_runtime_zip_file_changes(context):
    (context.runtime_zip_tree / "src" / "a.py").write_text("two")


@then("the zip's name changes")
def step_runtime_zip_name_changes(context):
    context.runtime_zip_name_after_the_change = zip_name_in(context)
    assert context.runtime_zip_name_after_the_change != context.runtime_zip_name
    assert checks.stack_deploy.CODE_KEY.match(context.runtime_zip_name_after_the_change)


@then("an unchanged tree has the same zip name")
def step_runtime_zip_name_is_stable(context):
    assert zip_name_in(context) == context.runtime_zip_name_after_the_change


@given("the runtime's build script")
def step_runtime_build_script(context):
    assert (checks.ROOT / checks.build_package.SCRIPT).is_file()


@then("it installs the runner image's requirements with the AgentCore adapter of Tactus")
def step_runtime_requirements(context):
    checks.test_the_package_installs_what_the_runner_image_installs_with_the_agentcore_adapter()
    checks.test_a_dockerfile_without_tactus_is_refused()


@then("it installs them for the processor the runtime is declared with")
def step_runtime_processor(context):
    checks.test_the_package_is_built_for_arm64_and_the_runtime_is_arm64()


@then("an upload from another account is refused")
def step_runtime_upload_refused(context):
    checks.test_an_upload_from_another_account_is_refused()


@then("a zip that is already uploaded is not built again")
def step_runtime_upload_once(context):
    import contextlib
    import io

    printed = io.StringIO()
    with contextlib.redirect_stdout(printed):
        commands = checks.commands_of_an_upload_that_is_already_there()
    checks.assert_nothing_was_built_and_one_key_was_printed(commands, printed.getvalue())


@given("the runtime stack template")
def step_runtime_template(context):
    assert checks.RUNTIME_TEMPLATE.is_file()


@then("the runtime runs as the runner's role from the uploaded zip")
def step_runtime_runs_as_runner(context):
    checks.test_the_runtime_runs_as_the_runner_role_from_the_uploaded_zip()


@then("the runner's role may be the runtime, read the switch and send wakes to that runtime only")
def step_runner_role_grants(context):
    checks.test_the_runner_role_may_be_the_runtime_read_the_switch_and_send_wakes_to_that_runtime_only()


@then("the runner reads the runtime and the sites from the parameter the stack writes")
def step_switch_round_trip(context):
    checks.test_the_switch_the_stack_writes_is_the_switch_the_runner_reads()


@given("the pipeline's roles")
def step_pipeline_roles(context):
    assert checks.PIPELINE_ROLES_TEMPLATE.is_file()


@then("CloudFormation may manage the runtime by its name and create one only with the Papyrus tag")
def step_pipeline_manages_runtime(context):
    checks.test_the_pipeline_may_manage_that_one_runtime_and_its_stack()


@then("the role that runs the release's builds may list the asset bucket under the zips' prefix and nowhere else")
def step_build_role_lists_prefix(context):
    checks.test_the_role_that_uploads_the_zips_may_list_their_prefix_and_no_more()


@then("a check that S3 refuses with 403 stops the build instead of counting as a missing zip")
def step_refused_check_is_failure(context):
    checks.test_a_check_that_is_refused_is_never_taken_for_a_missing_zip()


@then("CloudFormation may read any version of the zips")
def step_cloudformation_reads_versions(context):
    checks.test_cloudformation_may_read_any_version_of_the_zips()


@then("every call CloudFormation's runtime handler makes on create, update and delete is allowed, and one on a runtime with no id yet only with the Papyrus tag")
def step_runtime_handler_calls_allowed(context):
    checks.test_every_call_the_runtime_handler_makes_is_allowed_and_a_create_only_with_the_papyrus_tag()


@given("the release configuration for the runtime")
def step_release_configuration_for_the_runtime(context):
    assert (checks.PIPELINE / "stacks.json").is_file()


@then("the runtime stack comes after the runner stack and is fed from the runner and monitoring stacks")
def step_runtime_stack_is_fed(context):
    checks.test_the_release_feeds_the_runtime_from_the_runner_and_monitoring_stacks_and_names_the_first_site()


@then("it is not on hold and names Machines on Machines alone")
def step_runtime_stack_is_held(context):
    checks.test_the_release_feeds_the_runtime_from_the_runner_and_monitoring_stacks_and_names_the_first_site()
