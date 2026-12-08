"""The registered commands of ``papyrus figures``: check a figure against the site's design system, and draw or localize one on this machine (PPY-9ee137).

None is a named MCP tool. ``check`` and the two ``show-`` commands that read the site run on the hosted tools; the commands that need a browser or a folder
(``staff_visuals.HOSTED_UNAVAILABLE_TOOLS``) run on the command line only.
"""
from __future__ import annotations

from ..command_registry import STAFF, STRING, RegisteredCommand

BOOL = {"type": "boolean"}
DESIGN = {"designSystem": STRING, "neutralDefault": BOOL}


def _command(command: str, handler: str, description: str, required: dict | None = None, optional: dict | None = None, writes: str = "reads") -> RegisteredCommand:
    return RegisteredCommand("figures", command, STAFF, handler, description, required or {}, optional or {}, writes=writes, named_tool=False)


COMMANDS: tuple[RegisteredCommand, ...] = (
    _command("check", "figure_check", "Check a figure's source (figure.svg in body, figure.json in metadata) against the site's design system in both themes and against its figure rules. Draws nothing.",
             {"body": STRING, "metadata": {"type": "object"}}, {"neutralDefault": BOOL}),
    _command("show-rules", "figure_show_rules", "Print the site's figure rules, or the packaged general rules.", {}, {"packaged": BOOL}),
    _command("show-primitives", "figure_show_primitives", "Print the shape library every figure can use."),
    # --- operator and session groups (PPY-6326a5): the design system under figures ---
    _command("show-design-system", "figure_show_design_system", "Read the site's stored design system: version, roles, fonts, worked examples and settings, or that it has none.", {},
             {"version": {"type": "integer", "minimum": 1}}),
    # --- end operator and session groups ---
    _command("render", "figure_render", "Check figure folders and draw their light and dark pictures. Needs a browser on this machine.",
             {"folders": STRING}, {**DESIGN, "out": STRING, "checkOnly": BOOL}),
    _command("show-directive", "figure_show_directive", "Print the ::image line for a figure folder's Story.", {"folder": STRING}),
    _command("localize", "figure_localize", "Make a language variant of a figure folder and optionally save it as the translation's variant.", {"folder": STRING, "story": STRING, "language": STRING},
             {**DESIGN, "out": STRING, "checkOnly": BOOL, "save": BOOL, "reason": STRING, "original": STRING, "authorLabel": STRING, "dryRun": BOOL}, writes="dry-run"),
    _command("save-variant", "figure_save_variant", "Save picture files as the language variant of a picture in a translation.",
             {"story": STRING, "language": STRING, "original": STRING, "light": STRING, "reason": STRING}, {"dark": STRING, "alt": STRING, "caption": STRING, "authorLabel": STRING, "dryRun": BOOL},
             writes="dry-run"),
)
