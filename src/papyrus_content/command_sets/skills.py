"""The registered commands of ``papyrus skills``: list the packaged skills and read one (PPY-41bb26)."""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand
from .figures import WITH_DESIGN_SYSTEM

COMMANDS: tuple[RegisteredCommand, ...] = (
    RegisteredCommand("skills", "list", STAFF, "skills_list"),
    RegisteredCommand("skills", "show", STAFF, "skills_show", {"name": STRING}, {"file": STRING, **WITH_DESIGN_SYSTEM}),
)
