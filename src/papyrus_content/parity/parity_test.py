from dataclasses import replace

import pytest

from .. import command_registry
from ..command_registry import BY_ROUTE, GRAMMAR, GROUPS, REGISTRY, Group, Verb
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from . import PARITY_PACKAGE, ParityDeclarationError, discover, install_handlers, merge
from .audit import audit_captured
from .fixtures_for_tests import moved_example
from .roles import ADMIN, EDITOR, ParityDeclaration, role_of_caller

FIXTURE_PACKAGE = f"{PARITY_PACKAGE}.fixtures_for_tests"
EXAMPLE_GROUP = Group("parityexample", "Daily & Discovery", "An example group for the tests.", ("work",), cli_migrated=True)
WRAPPED_NOTES_LIST = Verb("", "parityexample", "list", "work", "old", "old help", ("papyrus parityexample notes list",), sub_noun="notes", lane="cli",
                          cli_function="x:y", writes=False, options={}, guide="parity-guide")

EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "purge it"}


class AdminStaff:
    site_admin = True


class EditorStaff:
    site_admin = False


def example_merge(grammar=None):
    return merge(discover(FIXTURE_PACKAGE), registry=REGISTRY, grammar=GRAMMAR if grammar is None else grammar, groups=(*GROUPS, EXAMPLE_GROUP))


@pytest.fixture
def staff_class(monkeypatch):
    merged = example_merge((*GRAMMAR, WRAPPED_NOTES_LIST))
    for command in merged.new_commands:
        monkeypatch.setitem(BY_ROUTE, command.route, command)

    class ExampleStaff(StaffReads):
        available_commands = frozenset(verb.words for verb in merged.grammar if verb.noun == "parityexample")

    install_handlers(ExampleStaff, merged)
    ExampleStaff.merged = merged
    moved_example.HANDLER_CALLS.clear()
    return ExampleStaff


def verb_of(staff_class, words):
    return next(verb for verb in staff_class.merged.grammar if verb.words == words)


def staff_of(staff_class, *, admin):
    staff = staff_class(client=object())
    staff.site_admin = admin
    return staff


def test_with_no_parity_module_in_the_package_the_registry_and_grammar_are_the_ones_given():
    assert discover() == ()
    assert command_registry.PARITY.module_names == () and command_registry.PARITY.handlers == {}
    unchanged = merge((), registry=REGISTRY, grammar=GRAMMAR, groups=GROUPS)
    assert unchanged.registry is REGISTRY and unchanged.grammar is GRAMMAR


def test_discovery_finds_each_module_of_a_package_and_skips_packages_support_and_private_modules(tmp_path, monkeypatch):
    package = tmp_path / "paritydrop"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "roles.py").write_text("raise RuntimeError('support modules are not parity modules')")
    (package / "_hidden.py").write_text("raise RuntimeError('private modules are not parity modules')")
    (package / "inner").mkdir()
    (package / "inner" / "__init__.py").write_text("raise RuntimeError('packages are not parity modules')")
    (package / "dropped.py").write_text("MOVED = {}\nCOMMANDS = ()\nVERBS = ()\nHANDLERS = {}\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert [module.name for module in discover("paritydrop")] == ["dropped"]
    assert [module.name for module in discover(FIXTURE_PACKAGE)] == ["moved_example"]


def test_a_module_missing_one_of_the_four_names_is_refused_by_name(tmp_path, monkeypatch):
    package = tmp_path / "paritybad"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "half.py").write_text("MOVED = {}\nCOMMANDS = ()\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    with pytest.raises(ParityDeclarationError, match="half does not export VERBS, HANDLERS"):
        discover("paritybad")


def test_a_dropped_module_adds_its_commands_and_verbs_without_an_edit_elsewhere():
    merged = example_merge()
    assert {command.route for command in merged.new_commands} == {"parityexample:notes-list", "parityexample:notes-purge", "parityexample:notes-secret"}
    assert merged.registry[:len(REGISTRY)] == REGISTRY and len(merged.registry) == len(REGISTRY) + 3
    assert merged.grammar[:len(GRAMMAR)] == GRAMMAR
    assert [verb.words for verb in merged.grammar[len(GRAMMAR):]] == ["parityexample notes list", "parityexample notes purge", "parityexample notes secret"]


def test_a_verb_replaces_a_wrapped_verb_of_the_same_words_in_its_place_and_keeps_its_guide():
    merged = example_merge((WRAPPED_NOTES_LIST, *GRAMMAR))
    assert merged.grammar[0].words == "parityexample notes list" and merged.grammar[0].route == "parityexample:notes-list" and not merged.grammar[0].cli_function
    assert merged.grammar[0].guide == "parity-guide"
    assert [verb.words for verb in merged.grammar].count("parityexample notes list") == 1


def test_a_verb_never_replaces_a_verb_that_already_runs_a_registered_command():
    existing = GRAMMAR[0]
    taken = replace(moved_example.VERBS[0], noun=existing.noun, sub_noun=existing.sub_noun, verb=existing.verb)
    module = discover(FIXTURE_PACKAGE)[0]
    module = replace(module, verbs=(taken, *module.verbs[1:]), moved={})
    with pytest.raises(ParityDeclarationError, match="only a wrapped command-line verb is replaced"):
        merge((module,), registry=REGISTRY, grammar=GRAMMAR, groups=(*GROUPS, EXAMPLE_GROUP))


@pytest.mark.parametrize("damage, message", [
    (lambda module: replace(module, handlers={}), "HANDLERS does not hold"),
    (lambda module: replace(module, handlers={**module.handlers, "stray": lambda staff, principal: {}}), "no command of the module runs"),
    (lambda module: replace(module, moved={**module.moved, "parityexample notes typo": ParityDeclaration()}), "not the words of one of its verbs"),
    (lambda module: replace(module, verbs=module.verbs[:2], moved={}), "has no verb in VERBS"),
    (lambda module: replace(module, verbs=(*module.verbs, module.verbs[0])), "already moved by"),
    (lambda module: replace(module, moved={**module.moved, "parityexample notes list": {"least_rule": "admin"}}), "does not have"),
])
def test_a_module_that_contradicts_itself_or_the_registry_is_refused(damage, message):
    module = damage(discover(FIXTURE_PACKAGE)[0])
    with pytest.raises(ParityDeclarationError, match=message):
        merge((module,), registry=REGISTRY, grammar=GRAMMAR, groups=(*GROUPS, EXAMPLE_GROUP))


def test_a_verb_in_a_group_that_does_not_exist_and_a_command_already_registered_are_refused():
    module = discover(FIXTURE_PACKAGE)[0]
    with pytest.raises(ParityDeclarationError, match="group 'parityexample', which does not exist"):
        merge((module,), registry=REGISTRY, grammar=GRAMMAR, groups=GROUPS)
    with pytest.raises(ParityDeclarationError, match="already registered"):
        merge((module,), registry=(*REGISTRY, module.commands[0]), grammar=GRAMMAR, groups=(*GROUPS, EXAMPLE_GROUP))


def test_a_verb_that_is_not_editorial_is_refused():
    module = discover(FIXTURE_PACKAGE)[0]
    module = replace(module, verbs=(replace(module.verbs[0], lane="operator-write"), *module.verbs[1:]))
    with pytest.raises(ParityDeclarationError, match="editorial verb"):
        merge((module,), registry=REGISTRY, grammar=GRAMMAR, groups=(*GROUPS, EXAMPLE_GROUP))


def test_a_declaration_defaults_to_the_cautious_choice_and_refuses_an_unknown_role():
    declaration = ParityDeclaration()
    assert declaration.least_role == ADMIN and declaration.offered_on_hosted_tools and not declaration.offered_on_shared_stack
    assert not declaration.offered_on_tenant_backend_without_owned_rows and not declaration.person_only
    with pytest.raises(ParityDeclarationError):
        ParityDeclaration(least_role="owner")


def test_a_verb_with_no_moved_entry_is_admin_only():
    module = replace(discover(FIXTURE_PACKAGE)[0], moved={})
    merged = merge((module,), registry=REGISTRY, grammar=GRAMMAR, groups=(*GROUPS, EXAMPLE_GROUP))
    assert {declaration.least_role for declaration in merged.declarations.values()} == {ADMIN}


def test_an_admin_write_gets_the_instruction_arguments_and_an_editor_read_does_not():
    by_route = {command.route: command for command in example_merge().new_commands}
    assert {"onInstructionOf", "quote"} <= set(by_route["parityexample:notes-purge"].optional)
    assert not {"onInstructionOf", "quote"} & set(by_route["parityexample:notes-list"].optional)


def test_a_file_input_and_a_file_output_become_the_command_lines_own_files():
    purge = next(verb for verb in example_merge().grammar if verb.words == "parityexample notes purge")
    assert purge.cli_flags["manifestFile"] == "manifest-file" and "manifestFile" in purge.local_inputs
    assert purge.local_outputs == {"reportFile": "report.text"} and "reportFile" in purge.local_inputs


def test_an_editor_runs_an_editor_verb_and_is_refused_an_admin_verb(staff_class):
    editor = staff_of(staff_class, admin=False)
    assert run_command(EDITOR_PERSON, verb_of(staff_class, "parityexample notes list"), {}, staff=editor) == {"notes": []}
    with pytest.raises(ToolForbidden, match="admin group"):
        run_command(EDITOR_PERSON, verb_of(staff_class, "parityexample notes purge"), {"id": "n1"}, staff=editor)
    assert [call["words"] for call in moved_example.HANDLER_CALLS] == ["parityexample notes list"]


def test_an_admin_person_runs_an_admin_write_with_no_instruction(staff_class):
    result = run_command(EDITOR_PERSON, verb_of(staff_class, "parityexample notes purge"), {"id": "n1"}, staff=staff_of(staff_class, admin=True))
    assert result == {"purged": "n1"}


def test_an_agent_inherits_its_persons_role_and_an_admin_write_by_it_quotes_an_instruction(staff_class):
    purge = verb_of(staff_class, "parityexample notes purge")
    admin = staff_of(staff_class, admin=True)
    with pytest.raises(InvalidArgument, match="--on-instruction-of and --quote") as refused:
        run_command(EDITOR_AGENT, purge, {"id": "n1"}, staff=admin)
    assert refused.value.field == "onInstructionOf"
    with pytest.raises(InvalidArgument):
        run_command(EDITOR_AGENT, purge, {"id": "n1", "onInstructionOf": "Ada", "quote": "   "}, staff=admin)
    assert run_command(EDITOR_AGENT, purge, {"id": "n1", **INSTRUCTION}, staff=admin) == {"purged": "n1"}
    with pytest.raises(ToolForbidden, match="admin group"):
        run_command(EDITOR_AGENT, purge, {"id": "n1", **INSTRUCTION}, staff=staff_of(staff_class, admin=False))
    assert run_command(EDITOR_AGENT, verb_of(staff_class, "parityexample notes list"), {}, staff=staff_of(staff_class, admin=False)) == {"notes": []}


def test_a_person_only_verb_refuses_an_agent_even_an_admins(staff_class):
    secret = verb_of(staff_class, "parityexample notes secret")
    with pytest.raises(ToolForbidden, match="only by a person"):
        run_command(EDITOR_AGENT, secret, {"id": "k", **INSTRUCTION}, staff=staff_of(staff_class, admin=True))
    assert run_command(EDITOR_PERSON, secret, {"id": "k"}, staff=staff_of(staff_class, admin=True)) == {"set": True}


def test_the_role_of_a_caller_is_admin_for_an_operator_or_an_admin_token_and_editor_otherwise():
    assert role_of_caller(Principal("staff", "op", is_operator=True), EditorStaff()) == ADMIN
    assert role_of_caller(EDITOR_PERSON, AdminStaff()) == ADMIN
    assert role_of_caller(EDITOR_AGENT, EditorStaff()) == EDITOR


def test_every_parity_call_leaves_an_audit_record_of_the_person_and_the_agent_without_argument_values(staff_class):
    purge = verb_of(staff_class, "parityexample notes purge")
    admin, editor = staff_of(staff_class, admin=True), staff_of(staff_class, admin=False)
    with audit_captured() as records:
        run_command(EDITOR_AGENT, purge, {"id": "secret-looking-value", **INSTRUCTION}, staff=admin)
        with pytest.raises(ToolForbidden):
            run_command(EDITOR_PERSON, purge, {"id": "n1"}, staff=editor)
        with pytest.raises(InvalidArgument):
            run_command(EDITOR_AGENT, purge, {"id": "n1"}, staff=admin)
    assert [record["outcome"] for record in records] == ["done", "refused", "refused"]
    done = records[0]
    assert done["words"] == "parityexample notes purge" and done["writes"] and done["role"] == ADMIN
    assert done["person"] == "ed@example.test" and done["actorKind"] == "agent" and done["agentSubject"] == "agent-1"
    assert done["onInstructionOf"] == "Ada" and done["quote"] == "purge it" and done["argumentNames"] == ["id", "onInstructionOf", "quote"]
    assert "secret-looking-value" not in repr(done)
    assert records[1]["actorKind"] == "person" and records[1]["role"] == EDITOR


def test_a_handler_that_fails_is_audited_as_failed_and_the_failure_is_raised(monkeypatch):
    def broken(staff, principal, **arguments):
        raise RuntimeError("site down")

    module = replace(discover(FIXTURE_PACKAGE)[0], handlers={**moved_example.HANDLERS, "parity_example_notes_list": broken})
    merged = merge((module,), registry=REGISTRY, grammar=GRAMMAR, groups=(*GROUPS, EXAMPLE_GROUP))
    staff_type = type("BrokenStaff", (StaffReads,), {"available_commands": frozenset({"parityexample notes list"})})
    install_handlers(staff_type, merged)
    for command in merged.new_commands:
        monkeypatch.setitem(BY_ROUTE, command.route, command)
    with audit_captured() as records, pytest.raises(RuntimeError, match="site down"):
        run_command(EDITOR_PERSON, next(verb for verb in merged.grammar if verb.words == "parityexample notes list"), {}, staff=staff_type(client=object()))
    assert [record["outcome"] for record in records] == ["failed"]


def test_installing_a_handler_over_an_existing_one_is_refused():
    merged = example_merge()
    existing = type("Taken", (), {"parity_example_notes_list": lambda self, principal: {}})
    with pytest.raises(ParityDeclarationError, match="already exists"):
        install_handlers(existing, merged)


def test_the_hosted_tools_withhold_a_moved_verb_unless_its_declaration_offers_it():
    merged = example_merge()
    everywhere = dict(shared_stack=False, tenant=None, single_publication=False)
    assert merged.withheld_words(**everywhere) == {"parityexample notes secret"}
    shared = merged.withheld_words(shared_stack=True, tenant="acme", single_publication=True)
    assert shared == {"parityexample notes purge", "parityexample notes secret"}
    unowned = merged.withheld_words(shared_stack=False, tenant="acme", single_publication=False)
    assert unowned == {"parityexample notes purge", "parityexample notes secret"}
    assert "parityexample notes list" not in merged.withheld_words(shared_stack=True, tenant="acme", single_publication=False)


def test_hosted_commands_applies_the_declared_availability(monkeypatch):
    from .. import hosted_commands

    merged = example_merge()
    monkeypatch.setattr(hosted_commands, "PARITY", merged)
    monkeypatch.setattr(hosted_commands, "STAFF_COMMAND_WORDS", hosted_commands.STAFF_COMMAND_WORDS | {verb.words for verb in merged.grammar[len(GRAMMAR):]})
    dedicated = hosted_commands.hosted_commands({}, tenant=None, single_publication=False, shared_stack=False)
    assert {"parityexample notes list", "parityexample notes purge"} <= dedicated and "parityexample notes secret" not in dedicated
    shared = hosted_commands.hosted_commands({}, tenant="acme", single_publication=True, shared_stack=True)
    assert "parityexample notes list" in shared and "parityexample notes purge" not in shared
