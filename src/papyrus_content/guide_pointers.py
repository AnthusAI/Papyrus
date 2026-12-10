"""Which workflow guide teaches each main command (the ``Recipe: papyrus guide NAME`` line at the end of a command's or a group's help).

A guide's main commands are listed here, one place, so a guide and its commands are read side by side. ``command_registry`` stamps each name into the ``guide`` field of the
verb that has none of its own (a verb that sets ``guide`` itself, the announcements thread commands, keeps it). A test checks that every name is a guide, every command is a
grammar command, and every command is taught in the fenced examples of the guide it points to, because a site lists a guide where it runs a command the guide teaches.
This module imports nothing from the registry.
"""
from __future__ import annotations

#: guide name -> the words of its main commands.
GUIDE_COMMANDS: dict[str, tuple[str, ...]] = {
    "getting-started": ("today", "sites list", "login", "whoami"),
    "curate-references": (
        "references add", "references read-text", "references approve", "references reject", "references set-section", "references link-concept",
        "references unlink-concept", "references link-reference", "references create-concept", "references make-catalog", "references create-from-catalog",
        "stories link-reference", "stories link-story", "stories link-concept", "knowledge concepts link", "knowledge concepts create", "knowledge concepts merge",
    ),
    "ratings": (
        "stories set-rating", "stories clear-rating", "stories suggest-rating", "stories confirm-rating", "stories raise-rating-review",
        "references set-rating", "references clear-rating",
    ),
    "check-a-draft": (
        "guidelines check-draft", "guidelines run-editorial-checks", "guidelines suggest-rewrite", "guidelines check-version", "guidelines show", "guidelines resolve",
        "guidelines diff", "guidelines list-versions", "guidelines save-version",
    ),
    "check-a-figure": (
        "figures check", "figures render", "figures show-rules", "figures show-primitives", "figures show-directive", "figures localize", "figures save-variant",
        "figures show-design-system", "figures download-design-system", "figures publish-design-system",
    ),
    "revise-story": ("stories save-revision", "stories next-steps", "stories request-publish"),
    "answer-reviews": ("reviews list", "reviews show", "reviews answer"),
    "make-a-cover-image": (
        "images show-capabilities", "images preview-prompt", "images generate", "images list-candidates", "images show-candidate", "images select", "images apply",
        "images discard",
    ),
    "inspect-the-system": ("system deployments status", "system costs summary", "system corpora status", "system config show"),
    "curate-knowledge": (
        "knowledge proposals list", "knowledge proposals show", "knowledge proposals approve", "knowledge proposals reject", "knowledge concepts search",
        "knowledge concepts related", "knowledge relations list", "knowledge sections list", "knowledge sections show", "knowledge sections create",
    ),
}

#: group name -> the guide that explains the whole group, printed at the end of the group's help.
GUIDE_GROUPS: dict[str, str] = {
    "references": "curate-references",
    "figures": "check-a-figure",
    "guidelines": "check-a-draft",
    "images": "make-a-cover-image",
    "reviews": "answer-reviews",
    "knowledge": "curate-knowledge",
}

GUIDE_OF_COMMAND: dict[str, str] = {words: guide for guide, commands in GUIDE_COMMANDS.items() for words in commands}
