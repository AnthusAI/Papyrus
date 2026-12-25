"""Steps for features_backend/cli/parity-discovery.feature: the parity discovery with its fixture module. No network, login or AWS."""

from behave import given, then, when

from papyrus_content import command_runner
from papyrus_content.command_registry import BY_ROUTE, GRAMMAR, GROUPS, REGISTRY, Group
from papyrus_content.parity import PARITY_PACKAGE, discover, install_handlers, merge
from papyrus_content.parity.audit import audit_captured

FIXTURE_PACKAGE = f"{PARITY_PACKAGE}.fixtures_for_tests"
EXAMPLE_GROUP = Group("parityexample", "Daily & Discovery", "An example group.", ("work",), cli_migrated=True)


def _merged(context):
    if not hasattr(context, "merged"):
        context.merged = merge(discover(FIXTURE_PACKAGE), registry=REGISTRY, grammar=GRAMMAR, groups=(*GROUPS, EXAMPLE_GROUP))
    return context.merged


def _verb(context, words):
    return next(verb for verb in _merged(context).grammar if verb.words == words)


@given("the package of parity modules holds none")
def step_none(context):
    context.found = discover()


@then("the merged registry and grammar are the ones given")
def step_unchanged(context):
    assert context.found == ()
    unchanged = merge(context.found, registry=REGISTRY, grammar=GRAMMAR, groups=GROUPS)
    assert unchanged.registry is REGISTRY and unchanged.grammar is GRAMMAR


@given("a parity module dropped into a package")
def step_dropped(context):
    context.modules = discover(FIXTURE_PACKAGE)
    assert [module.name for module in context.modules] == ["moved_example"]


@when("the parity modules are merged")
def step_merge(context):
    _merged(context)


@then('the grammar has the verb "{words}"')
def step_grammar_has(context, words):
    assert any(verb.words == words for verb in _merged(context).grammar)


@then('the verb "{words}" runs a registered command')
def step_runs_command(context, words):
    assert _verb(context, words).route in {command.route for command in _merged(context).registry}


def _run(context, principal_kind, words, arguments, site_admin):
    merged = _merged(context)
    for command in merged.new_commands:
        BY_ROUTE[command.route] = command
    staff_type = type("ExampleStaff", (command_runner.StaffReads,), {"available_commands": frozenset(verb.words for verb in merged.grammar if verb.noun == "parityexample")})
    install_handlers(staff_type, merged)
    staff = staff_type(client=object())
    staff.site_admin = site_admin
    principal = command_runner.Principal("staff", "agent-1" if principal_kind == "agent" else "ed@example.test", is_agent=principal_kind == "agent", delegated_by="ed@example.test" if principal_kind == "agent" else None)
    context.error, context.result = None, None
    with audit_captured() as records:
        try:
            context.result = command_runner.run_command(principal, _verb(context, words), arguments, staff=staff)
        except Exception as error:   # noqa: BLE001 - the step records the refusal for the next step to check
            context.error = error
    context.records = records
    for command in merged.new_commands:
        BY_ROUTE.pop(command.route, None)


@when('an editor runs "{words}"')
def step_editor_runs(context, words):
    _run(context, "person", words, {"id": "n1"}, site_admin=False)


@when('an agent of an admin runs "{words}" without an instruction')
def step_agent_without(context, words):
    _run(context, "agent", words, {"id": "n1"}, site_admin=True)


@when('an agent of an admin runs "{words}" quoting an instruction')
def step_agent_with(context, words):
    _run(context, "agent", words, {"id": "n1", "onInstructionOf": "Ada", "quote": "purge it"}, site_admin=True)


@then("the run is refused as for the admin group")
def step_refused_admin(context):
    assert isinstance(context.error, command_runner.ToolForbidden) and "admin group" in str(context.error)


@then("the run is refused for the missing instruction")
def step_refused_instruction(context):
    assert isinstance(context.error, command_runner.InvalidArgument) and "--quote" in str(context.error)


@then("the run is done")
def step_done(context):
    assert context.error is None and context.result == {"purged": "n1"}


@then('the audit record says "{outcome}"')
def step_audit(context, outcome):
    assert [record["outcome"] for record in context.records] == [outcome]


@then('on a shared stack "{words}" is withheld')
def step_withheld(context, words):
    assert words in _merged(context).withheld_words(shared_stack=True, tenant="acme", single_publication=True)


@then('on a shared stack "{words}" is offered')
def step_offered(context, words):
    assert words not in _merged(context).withheld_words(shared_stack=True, tenant="acme", single_publication=True)
