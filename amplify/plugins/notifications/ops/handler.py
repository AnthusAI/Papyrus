"""Bundle entry for the notifications plugin's newsroom operation (AppSync): forwards to the plugin's email function.

The logic is ``papyrus_content.notifications.ops_proxy`` (src/papyrus_content/notifications/ops_proxy.py).
"""

from typing import Any

from papyrus_content.notifications.ops_proxy import handle


def handler(event: dict[str, Any], _context: Any = None) -> Any:
    return handle(event)
