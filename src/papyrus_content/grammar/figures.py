"""The ``papyrus figures`` commands (PPY-9ee137): design-system charts and diagrams, drawn in light and dark."""
from . import tolerant
from ._flag_types import POSITIVE_COUNT, SWITCH, TEXT
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, Group, Positional, Verb
from ..figures.design_system_bundle import HELP as WITH_DESIGN_SYSTEM

GROUP = Group("figures", "Editorial & Visuals", "Charts and diagrams, in light and dark.", ("Check", "Render", "Design system"), cli_migrated=True, sub_nouns={"rules": "The figure rules.", "primitives": "The shape library.", "directive": "The figure directive.", "variants": "A figure's language variants.", "design": "The site's stored design system."})

FOLDER = Positional("folder", "folder")
POINTER = " Without it, the answer still says in one line whether the site has a design system and how to fetch it."
DESIGN = ("--design-system DIR draws with the design system in that folder; --neutral-default uses the unbranded default and you must say so in your note to the person; with neither, "
          "the site's stored design system is used, and if the site stores none the command stops rather than invent a house style.")

VERBS: tuple[Verb, ...] = (
    Verb("figures:check", "figures", "check", "Check", "Check a figure's source against the site's design system and rules.",
         "Check the text of a figure (figure.svg in the body, figure.json in --metadata as JSON) against the site's stored design system in both themes and against the figure rules. "
         "Nothing is drawn: use figures render on a machine with a browser for the pictures. The answer lists problems, warnings, the ::image directive the Story needs and which rules applied. "
         f"--neutral-default checks against the unbranded default design system when the site stores none. {WITH_DESIGN_SYSTEM}{POINTER}",
         ("papyrus figures check --metadata '{\"slug\":\"flow\",\"kind\":\"diagram\",\"alt\":\"A flow\",\"caption\":\"The flow\",\"layout\":\"wide\"}'",), body="body"),
    Verb("figures:rules-show", "figures", "show", "Check", "Print the figure rules for this site.",
         "Print the figure rules: the site's own text when it saved figure rules (guidelines save-revision --kind figure-rules), otherwise the general rules, where light and dark are both mandatory. "
         f"--packaged prints the general rules only. {WITH_DESIGN_SYSTEM}{POINTER}", ("papyrus figures rules show", "papyrus figures rules show --with-design-system", "papyrus figures rules show --packaged"), local=True, sub_noun="rules"),
    Verb("figures:primitives-show", "figures", "show", "Check", "Print the shape library every figure can use.",
         f"Print the shape library (glyphs, arrowhead, patterns) every figure can use. {WITH_DESIGN_SYSTEM}", ("papyrus figures primitives show", "papyrus figures primitives show --with-design-system"), local=True, sub_noun="primitives"),
    Verb("figures:render", "figures", "render", "Render", "Check figure folders and draw their light and dark pictures.",
         f"Check each figure folder (figure.svg and figure.json) and draw its light and dark pictures next to it. Needs Playwright and Chromium or Chrome on this machine, so it runs on the command line only. "
         f"--out writes to one other folder (one figure only); --check-only draws nothing. Exits 1 when any figure has a problem. {DESIGN} Folder names must not contain spaces.",
         ("papyrus figures render ./flow ./chart --neutral-default", "papyrus figures render ./flow --check-only"), positionals=(Positional("folders", "folders", variadic=True),), local=True),
    Verb("figures:directive-show", "figures", "show", "Render", "Print the ::image line for a figure's Story.",
         "Print the ::image directive to put in the Story, from the figure folder's figure.json (slug, layout, alt and caption are required).",
         ("papyrus figures directive show ./flow",), positionals=(FOLDER,), local=True, sub_noun="directive"),
    Verb("figures:variants-create", "figures", "create", "Render", "Make a language variant of a figure (optional).",
         f"Translate only the figure's <text> content, alt text and caption into --language (the Story's glossary, register notes and Humanus checks advise and never block), draw light and dark "
         f"pictures with the usual checks and, with --save and --reason, store them as the translation's variant. --story names the Story. {DESIGN} Runs on the command line only.",
         ("papyrus figures variants create ./flow --story story-1 --language es-419 --neutral-default",), positionals=(FOLDER,), local=True, sub_noun="variants"),
    Verb("figures:variants-save-revision", "figures", "save-revision", "Render", "Save picture files as a figure's language variant.",
         "The manual path to a language variant of any picture, a raster included: --light (and --dark) become the translation's picture in place of --original, the stored path of the original picture. "
         "--reason is required; --dry-run shows what would be saved. Writes only the translation, never the original Story.",
         ('papyrus figures variants save-revision --story story-1 --language es-419 --original flow.png --light flow-es.png --dark flow-es.dark.png --reason "Spanish labels"',), local=True, sub_noun="variants"),
    # --- operator and session groups (PPY-6326a5): the site's design system ---
    Verb("figures:design-show", "figures", "show", "Design system", "Read the site's stored design system.",
         "Read the design system the site stores: its version, the roles it maps, fonts, worked examples, figure settings and the files of its guide, or that the site has none. Read it before you draw: "
         "figures check and figures render use it. --guide also prints the guide in full (the brand book and the component guidelines of a design system in the native layout); read it before drawing. "
         "--version reads one saved version (the default is the current one). A site with none stops you rather than invent a house style.",
         ("papyrus figures design show", "papyrus figures design show --guide", "papyrus figures design show --version 2"), sub_noun="design"),
    wrapped("figures", "download-design-system", "figures.design_system_cli:download_command", "Design system", "Write the stored design system into a folder.",
         "Write the stored design system into a folder, exactly as it was published: text verbatim, fonts as files and settings.json when set. DIR must be new or empty unless --force; "
         "the folder works as figures render --design-system DIR. --version picks one saved version. Command line only.",
         examples=("papyrus figures download-design-system ./design-system", "papyrus figures download-design-system ./design-system --version 2 --force"),
         lane=CLI_ANY, writes=False, note="", options={"dir": TEXT, "version": POSITIVE_COUNT, "force": SWITCH}, positionals=(Positional("dir", "dir"),), required=("dir",)),
    wrapped("figures", "publish-design-system", "figures.design_system_cli:publish_command", "Design system", "Publish a design system folder as the site's next version.",
         "Publish a design system folder as the site's next design system version; a site repository does this at deploy. The folder holds mapping.json, its tokens file, the fonts it names, "
         "examples/NAME/figure.svg and figure.json, and an optional settings.json (for example one that requires dark figures); a folder with no settings.json keeps the site's settings. "
         "A folder in the native layout (design-system.json, figures.json, tokens.json, README.md and components/NAME/README.md, the fonts and examples, as a Claude design system is kept) is published with its guide. "
         "It is checked first and an unchanged folder makes no version. --reason is required; --dry-run shows what would be saved; --author-label names the author on the operator lane. "
         "Signed in, the author is the person. Command line only.",
         examples=('papyrus figures publish-design-system ./design-system --reason "New display font" --dry-run',),
         lane=CLI_ANY, writes=True, note="", options={"dir": TEXT, "reason": TEXT, "author-label": TEXT, "dry-run": SWITCH}, positionals=(Positional("dir", "dir"),), required=("dir", "reason")),
    # --- end operator and session groups ---
)


def _text(result: dict, arguments: dict) -> list[str]:
    from ..figures.design_system_bundle import added_lines

    return result["text"].splitlines() + added_lines(result)


@tolerant
def _rules(result: dict, arguments: dict) -> list[str]:
    return _text(result, arguments)


@tolerant
def _directive(result: dict, arguments: dict) -> list[str]:
    return [result["directive"]]


@tolerant
def _drawn(result: dict, arguments: dict) -> list[str]:
    """One block per figure, as the figure commands have always printed them: notes, problems, then ok or FAILED."""
    lines: list[str] = []
    for figure in result["figures"]:
        lines += [f"{figure['slug']}: note: {note}" for note in figure["notes"]]
        lines += [f"{figure['slug']}: PROBLEM: {problem}" for problem in figure["problems"]]
        lines.append(f"{figure['slug']}: {'ok' if figure['ok'] else 'FAILED'}")
    return lines


@tolerant
def _checked(result: dict, arguments: dict) -> list[str]:
    lines = [f"note: {note}" for note in result["warnings"]] + [f"PROBLEM: {problem}" for problem in result["problems"]]
    lines.append(f"{'ok' if result['ok'] else 'FAILED'} against {result['designSystem']}, with the {result['rules']['source']} figure rules")
    from ..figures.design_system_bundle import added_lines

    return lines + ([result["directive"]] if result.get("directive") else []) + added_lines(result)


@tolerant
def _output(result: dict, arguments: dict) -> list[str]:
    return result["output"]


@tolerant
def _design_system(result: dict, arguments: dict) -> list[str]:
    from ..figures.design_system_cli import show_lines

    return show_lines(result["designSystem"])


TEXT_RENDERERS = {"figures design show": _design_system, "figures rules show": _rules, "figures primitives show": _rules, "figures directive show": _directive, "figures render": _drawn, "figures check": _checked,
                  "figures variants create": _output, "figures variants save-revision": _output}
