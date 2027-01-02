"""Every command of the shared registry that runs a row of the operation table has a handler on the operator path as well as in the operation table's own handlers.

The operator path (``StaffReads._operation_handlers``, used by ``papyrus --auth iam`` and the hosted tools) builds its own table from the handler modules, so a module left out of
it answers "described but not built yet" for a command that works signed in (PPY-e705a8)."""
from .command_registry import REGISTRY
from .command_runner import StaffReads
from .images.handlers import HANDLERS

OPERATIONS_MEANT_FOR_ONE_PATH_ONLY: frozenset[str] = frozenset()


class SiteWithNothing:
    tenant_id = None


def operations_the_registry_runs() -> list[str]:
    return sorted({command.operation for command in REGISTRY if command.operation})


def built_in_operation_table(name: str) -> bool:
    return name in HANDLERS and not getattr(HANDLERS[name], "not_implemented", False)


def test_every_registered_operation_has_a_handler_on_both_paths_unless_it_is_meant_for_one():
    operator_handlers = StaffReads(SiteWithNothing())._operation_handlers()
    one_sided = {name: ("operation table only" if built_in_operation_table(name) else "operator path only")
                 for name in operations_the_registry_runs() if built_in_operation_table(name) != (name in operator_handlers) and name not in OPERATIONS_MEANT_FOR_ONE_PATH_ONLY}
    assert one_sided == {}


def test_the_list_of_one_sided_operations_names_only_operations_the_registry_runs():
    assert OPERATIONS_MEANT_FOR_ONE_PATH_ONLY <= set(operations_the_registry_runs())
