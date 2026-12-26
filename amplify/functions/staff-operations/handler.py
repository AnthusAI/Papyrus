"""The staff-operations function: ``staffOperation``, run in the frame of ``papyrus_content.door_ops.door`` with this function's own narrow role."""

from __future__ import annotations

from typing import Any

from papyrus_content.bundled_settings import load_bundled_environment
from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.tenant_context import acting_for, build_event_tenant_context

load_bundled_environment()


def handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    with acting_for(build_event_tenant_context(event)) as context:
        return run_door(STAFF_DOOR, event, context)
