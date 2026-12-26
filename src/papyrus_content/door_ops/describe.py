"""What the two doors can do on this site, for an admin: every operation, the role it needs and whether it is available here. It reads the code and no record."""
from __future__ import annotations

from typing import Any

from .door import ADMIN_DOOR, READ, DoorCall, DoorOperation, unavailable_reason


def describe_doors(call: DoorCall) -> dict[str, Any]:
    from . import discovered_operations

    listed = []
    for operation in sorted(discovered_operations().values(), key=lambda entry: (entry.door, entry.name)):
        reason = unavailable_reason(operation, call.context)
        listed.append({
            "name": operation.name,
            "door": operation.door,
            "summary": operation.summary,
            "leastRole": operation.least_role,
            "effect": operation.effect,
            "personOnly": operation.person_only,
            "input": {name: {"required": rule.required, "maxLength": rule.max_length} for name, rule in operation.input_rule.items()},
            "available": reason is None,
            "unavailableReason": reason,
        })
    return {"tenancyMode": call.context.mode, "operations": listed}


OPERATIONS = (
    DoorOperation(
        name="door.describe",
        door=ADMIN_DOOR,
        summary="List the operations of both doors, their roles and whether each is available on this site.",
        handler=describe_doors,
        effect=READ,
    ),
)
