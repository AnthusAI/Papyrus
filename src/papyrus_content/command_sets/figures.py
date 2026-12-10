"""The registered commands of ``papyrus figures``: check a figure against the site's design system, and draw or localize one on this machine (PPY-9ee137).

They are reached by their words. ``check`` and the two ``show-`` commands that read the site run on the hosted tools; the commands that need a browser or a folder
(``staff_visuals.HOSTED_UNAVAILABLE_COMMANDS``) run on the command line only.
"""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand

BOOL = {"type": "boolean"}
DESIGN = {"designSystem": STRING, "neutralDefault": BOOL}


def _command(command: str, handler: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand("figures", command, STAFF, handler, required or {}, optional or {}, writes=writes)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("check", "figure_check", {"body": STRING, "metadata": {"type": "object"}}, {"neutralDefault": BOOL}),
    _command("show-rules", "figure_show_rules", {}, {"packaged": BOOL}),
    _command("show-primitives", "figure_show_primitives"),
    # --- operator and session groups (PPY-6326a5): the design system under figures ---
    _command("show-design-system", "figure_show_design_system", {},
             {"version": {"type": "integer", "minimum": 1}, "guide": BOOL}),
    # --- end operator and session groups ---
    _command("render", "figure_render", {"folders": STRING}, {**DESIGN, "out": STRING, "checkOnly": BOOL}),
    _command("show-directive", "figure_show_directive", {"folder": STRING}),
    _command("localize", "figure_localize", {"folder": STRING, "story": STRING, "language": STRING},
             {**DESIGN, "out": STRING, "checkOnly": BOOL, "save": BOOL, "reason": STRING, "original": STRING, "authorLabel": STRING, "dryRun": BOOL}, writes="dry-run"),
    _command("save-variant", "figure_save_variant", {"story": STRING, "language": STRING, "original": STRING, "light": STRING, "reason": STRING}, {"dark": STRING, "alt": STRING, "caption": STRING, "authorLabel": STRING, "dryRun": BOOL},
             writes="dry-run"),
)
