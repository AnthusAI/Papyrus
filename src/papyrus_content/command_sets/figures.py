"""The registered commands of ``papyrus figures``: check a figure against the site's design system, and draw or localize one on this machine (PPY-9ee137).

They are reached by their words. ``check`` and the two ``show-`` commands that read the site run on the hosted tools; the commands that need a browser or a folder
(``staff_visuals.HOSTED_UNAVAILABLE_COMMANDS``) run on the command line only.
"""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand
from ..hints.receipts import FLAG_RULE as GUIDANCE   # a picture write quotes the guidance receipts it holds (PPY-66fe84)

BOOL = {"type": "boolean"}
DESIGN = {"designSystem": STRING, "neutralDefault": BOOL}
#: The figure-guidance option (PPY-f28b43): the site's design system handed back with the answer (figures/design_system_bundle.py).
WITH_DESIGN_SYSTEM = {"withDesignSystem": BOOL}


def _command(command: str, handler: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand("figures", command, STAFF, handler, required or {}, optional or {}, writes=writes)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("check", "figure_check", {"body": STRING, "metadata": {"type": "object"}}, {"neutralDefault": BOOL, **WITH_DESIGN_SYSTEM}),
    _command("rules-show", "figure_show_rules", {}, {"packaged": BOOL, **WITH_DESIGN_SYSTEM}),
    _command("primitives-show", "figure_show_primitives", {}, WITH_DESIGN_SYSTEM),
    # --- operator and session groups (PPY-6326a5): the design system under figures ---
    _command("design-show", "figure_show_design_system", {},
             {"version": {"type": "integer", "minimum": 1}, "guide": BOOL}),
    # --- end operator and session groups ---
    _command("render", "figure_render", {"folders": STRING}, {**DESIGN, "out": STRING, "checkOnly": BOOL}),
    _command("directive-show", "figure_show_directive", {"folder": STRING}),
    _command("variants-create", "figure_localize", {"folder": STRING, "story": STRING, "language": STRING},
             {**DESIGN, "out": STRING, "checkOnly": BOOL, "save": BOOL, "reason": STRING, "original": STRING, "authorLabel": STRING, "dryRun": BOOL}, writes="dry-run"),
    _command("variants-save-revision", "figure_save_variant", {"story": STRING, "language": STRING, "original": STRING, "light": STRING, "reason": STRING}, {"dark": STRING, "alt": STRING, "caption": STRING, "authorLabel": STRING, "dryRun": BOOL,
                                                                                                                                                         "guidance": GUIDANCE},
             writes="dry-run"),
)
