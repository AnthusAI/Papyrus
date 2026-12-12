"""The registered command of ``papyrus files``: ask a person for a file the agent could not fetch (PPY-c08b0b)."""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand

COMMANDS: tuple[RegisteredCommand, ...] = (
    RegisteredCommand("files", "request", STAFF, "files_request", {"purpose": STRING, "accept": STRING, "imageType": STRING}, {"story": STRING, "reference": STRING}),
)
