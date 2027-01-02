"""The operations of the two server doors, ``staffOperation`` and ``adminOperation``.

Each module here other than ``door`` and its fakes holds one work item's operations in a tuple named ``OPERATIONS``, and is found by being in this package, so an item adds its own
file and edits no other. What an operation may reach in AWS is written twice on purpose: declared on the operation, and granted in
``amplify/staff-operations/grants/<item>.json``. A test refuses a difference in either direction.
"""
from __future__ import annotations

import importlib
import pkgutil

from .door import DoorDeclarationError, DoorOperation

FRAME_MODULE = "door"
FAKES_MODULE = "door_fakes"


def operation_module_names() -> list[str]:
    return sorted(found.name for found in pkgutil.iter_modules(__path__) if found.name != FRAME_MODULE and found.name != FAKES_MODULE and not found.name.endswith("_test"))


def discovered_operations() -> dict[str, DoorOperation]:
    operations: dict[str, DoorOperation] = {}
    for module_name in operation_module_names():
        module = importlib.import_module(f"{__name__}.{module_name}")
        for operation in module.OPERATIONS:
            if operation.name in operations:
                raise DoorDeclarationError(f"Two door operations are named {operation.name!r}.")
            operations[operation.name] = operation
    return operations
