"""Which workflow guide teaches each main command (the ``Recipe: papyrus guide NAME`` line at the end of a command's or a group's help).

A guide's main commands are listed here, one place, so a guide and its commands are read side by side. ``command_registry`` stamps each name into the ``guide`` field of the
verb that has none of its own (a verb that sets ``guide`` itself, the announcements thread commands, keeps it). A test checks that every name is a guide, every command is a
grammar command, and every command is taught in the fenced examples of the guide it points to, because a site lists a guide where it runs a command the guide teaches.
This module imports nothing from the registry.
"""
from __future__ import annotations

#: guide name -> the words of its main commands.
GUIDE_COMMANDS: dict[str, tuple[str, ...]] = {
    "monitors": ("monitors list", "monitors status", "monitors create", "monitors update", "monitors enable", "monitors run"),
    "x-news-monitors": ("monitors create", "monitors update", "monitors enable", "monitors status", "monitors run"),
    "getting-started": ("today", "sites list", "login", "whoami"),
    "curate-references": (
        "references create", "references text show", "references approve", "references reject", "references set-section", "references concepts link",
        "references concepts unlink", "references related link", "references create-concept", "references make-catalog", "references create-from-catalog",
        "stories references link", "stories related link", "stories concepts link", "knowledge concepts link", "knowledge concepts create", "knowledge concepts merge",
    ),
    "ratings": (
        "stories set-rating", "stories clear-rating", "stories rating suggest", "stories rating confirm", "stories raise-rating-review",
        "references set-rating", "references clear-rating",
    ),
    "check-a-draft": (
        "guidelines drafts check", "guidelines checks run", "guidelines rewrites suggest", "guidelines versions check", "guidelines show", "guidelines resolve",
        "guidelines versions diff", "guidelines versions list", "guidelines save-revision",
    ),
    "check-a-figure": (
        "figures check", "figures render", "figures rules show", "figures primitives show", "figures directive show", "figures variants create", "figures variants save-revision",
        "figures design show", "figures download-design-system", "figures publish-design-system",
    ),
    "revise-story": ("stories save-revision", "stories procedure show", "stories publish"),
    "answer-reviews": ("reviews list", "reviews show", "reviews answer"),
    "make-a-cover-image": (
        "images capabilities show", "images prompt preview", "images generate", "images candidates list", "images candidates show", "images candidates select", "images apply",
        "images candidates discard",
    ),
    "add-a-picture": ("images uploads create", "images candidates create"),
    "find": ("references search", "references list", "stories search", "stories links suggest"),
    "write-story": ("stories create", "stories update", "stories set-stage", "stories export-files", "stories citations convert", "links"),
    "publish": ("stories publish", "stories schedule", "stories clear-schedule", "stories scheduled list", "stories times suggest", "stories page refresh", "stories page status", "stories retire",
                "system pages update-live", "system pages rerender"),
    "checks": ("stories check-lenses", "stories citations worklist", "stories citations record", "stories measure-text", "stories list-link-problems", "references list-link-problems", "stories steps complete",
               "stories localizations create", "stories localize-all", "guidelines languages list", "guidelines set-languages"),
    "ideas": ("ideas write-digest", "ideas generate-from-digest"),
    "announcement-commands": ("announcements budget show", "announcements connection show", "announcements settings check"),
    "inspect-the-system": ("system deployments show", "system costs show", "system corpora show", "system config show"),
    "curate-knowledge": (
        "knowledge proposals list", "knowledge proposals show", "knowledge proposals approve", "knowledge proposals reject", "knowledge concepts search",
        "knowledge related list", "knowledge relations list", "knowledge sections list", "knowledge sections show", "knowledge sections create",
        "knowledge sections update", "knowledge sections list-concepts", "knowledge sections link-concept", "knowledge sections unlink-concept",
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
