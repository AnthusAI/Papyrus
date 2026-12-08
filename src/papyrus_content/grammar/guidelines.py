"""The ``papyrus guidelines`` commands (PPY-9ee137): guidelines, editorial checks and the site's languages."""
from . import tolerant
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Former, Group, Positional, Verb
from ._wrapped import TAKES_ITS_FLAGS, wrapped

GROUP = Group("guidelines", "Editorial & Visuals", "Writing, image and video guidelines.", ("Read", "Check", "Change", "Languages", "Policies"), cli_migrated=True)

GUARD = {"expectedCurrentVersionId": "version-id"}
SCOPE = "--section narrows it to one section and --language to one language's overlay."
DOCUMENT = ("Give the document as the body (YAML or JSON; on the command line --body-file PATH, or - for standard input). A writing guideline stored as files takes --files as a JSON object of "
            "path to text instead. An image document is laid over the current style, as images draft-style produces.")
SAVE_RULES = "Only an admin saves. Adding, changing or removing a binding rule needs an admin who is a person: an agent is refused and nothing is saved."
DIR = Positional("dir", "dir")

VERBS: tuple[Verb, ...] = (
    Verb("guidelines:show", "guidelines", "show", "Read", "Read a kind of guidelines for the site or one section.",
         f"Read a kind of guidelines (--kind writing, image, video or any registered kind): the stored document, its version, and the version-id that save-version must quote. {SCOPE} "
         "--version N reads an older version. A kind with nothing stored answers not found with the version-id none, which the first save-version quotes.",
         ("papyrus guidelines show --kind writing", "papyrus guidelines show --kind image --version 3")),
    Verb("guidelines:resolve", "guidelines", "resolve", "Read", "Show the effective guidelines, with where each field came from.",
         f"Show the guidelines that apply: the site's, a section's laid over them, and one language's overlay on top, with the layer every field came from. {SCOPE[:-1]}; --channel adds the rules written for one channel (x, linkedin, email).",
         ("papyrus guidelines resolve --kind writing --section news --language es-419",)),
    Verb("guidelines:list-versions", "guidelines", "list-versions", "Read", "List the versions of a kind of guidelines.",
         f"List the versions of a kind of guidelines, newest first, with who changed each, when and why. {SCOPE}", ("papyrus guidelines list-versions --kind writing",)),
    Verb("guidelines:diff", "guidelines", "diff", "Change", "Show what saving a guideline document would change.",
         f"Show what saving a document would change, field by field and for binding rules. Nothing is saved. {DOCUMENT} {SCOPE}",
         ("papyrus guidelines diff --kind writing",), body="body"),
    Verb("guidelines:save-version", "guidelines", "save-version", "Change", "Save a guideline document as the next version.",
         f"Save a document (or writing guideline files) as the next version of its kind and scope. {SAVE_RULES} --version-id is the version-id that show printed (none for the first save); a stale one "
         f"is refused, so read it again. --reason says why. {DOCUMENT} {SCOPE}",
         ('papyrus guidelines save-version --kind writing --reason "Narrowed the audience" --version-id v-2',), flags=GUARD, body="body"),
    Verb("guidelines:check-draft", "guidelines", "check-draft", "Check", "Check draft text against the site's guideline files.",
         "Check the draft (the body; on the command line --body-file PATH) against the site's stored guideline files, with no model: listed words, patterns and lengths are decided, and a rule "
         "that needs judgement is listed as not checked offline. The site's guidelines always apply; --section and --channel add theirs; --language says which language's rules apply. --kind defaults to writing.",
         ("papyrus guidelines check-draft --section news",), body="body"),
    Verb("guidelines:run-editorial-checks", "guidelines", "run-editorial-checks", "Check", "Check draft text against the editorial policies.",
         "Check the draft (the body) against the site's editorial policies, the way a saved version is checked: every finding with its id, policy and place. --story names the Story the draft revises, "
         "so its own saved versions are not counted as other Stories. --language defaults to the site's primary language. Read only.",
         ("papyrus guidelines run-editorial-checks --story story-1",), body="body"),
    Verb("guidelines:suggest-rewrite", "guidelines", "suggest-rewrite", "Check", "Suggest rewrites for one finding or passage.",
         "Give rewrite options for one finding of run-editorial-checks (--finding-id) or for an exact passage of the draft (--select). --note steers them ('shorter'). Prints options and never edits the draft. "
         "The draft is the body; give the same draft you checked.", ('papyrus guidelines suggest-rewrite --finding-id f-3 --note "shorter"',), body="body"),
    Verb("guidelines:check-version", "guidelines", "check-version", "Check", "Run the editorial checks on a saved Story version.",
         "Check one saved version of a Story (its item id, such as story-1-v2), store the result with it and return every finding. A finished check updates the Story's checklist.",
         ("papyrus guidelines check-version story-1-v2",), positionals=(Positional("itemId", "item-id"),)),
    Verb("guidelines:list-languages", "guidelines", "list-languages", "Languages", "Show how the site serves its languages.",
         "Show the languages the site writes in: for each, whether it is public, its URL prefix and slug policy, and whether translation on publish is on. revision is what set-languages must quote.",
         ("papyrus guidelines list-languages",)),
    Verb("guidelines:set-languages", "guidelines", "set-languages", "Languages", "Change which languages the site writes in and serves.",
         "Enable or disable languages (--enable, --disable: comma lists of tags such as es-419), choose the public ones (--set-public, a comma list; empty makes only the primary public) and set "
         "each language's URL prefix (--set-prefix TAG=PREFIX), slug policy (--set-slug TAG=POLICY: translated, characters, pinyin or primary) and path segments (--set-segment TAG:SEGMENT=TRANSLATED); "
         "several go in one comma list, and an empty value returns a language to its default. --auto on|off translates every Story on publish (needs --auto-automation); --auto-publish on|off publishes clean "
         "translations. --revision is the revision list-languages printed; if the settings changed since, the write is refused as stale. A language with translations cannot be disabled. --dry-run shows the result and writes nothing.",
         ("papyrus guidelines set-languages --revision 2026-12-07T10:00:00Z --enable es-419", "papyrus guidelines set-languages --revision none --set-public es-419 --dry-run"), flags={"expectedRevision": "revision"}),
    Verb("guidelines:check-files", "guidelines", "check-files", "Check", "Check files on this machine against guideline files in a folder.",
         "Check files against the guideline files in <dir> (one folder per guideline, each holding GUIDELINE.md), with no network and no model. The publication's guidelines always apply; --scopes adds "
         "section/<id> or channel/<name> (comma list); --language picks which language's rules are decided. Exits 1 when an error guideline finds something. Runs on the command line only. File names must not contain spaces.",
         ("papyrus guidelines check-files ./guidelines draft.md notes.md --scopes section/news",), positionals=(DIR, Positional("files", "files", variadic=True)), local=True),
    Verb("guidelines:diff-files", "guidelines", "diff-files", "Change", "Show what saving a folder of guideline files would change.",
         "Show what saving the guideline files in <dir> as writing guidelines would change. Nothing is saved. Runs on the command line only.",
         ("papyrus guidelines diff-files ./guidelines --kind writing",), positionals=(DIR,)),
    Verb("guidelines:save-files", "guidelines", "save-files", "Change", "Save a folder of guideline files as the next version.",
         f"Save the guideline files in <dir> as the next version of the writing guidelines. {SAVE_RULES} --version-id is the version-id show printed (none for the first save). Runs on the command line only.",
         ('papyrus guidelines save-files ./guidelines --kind writing --reason "Plain claims rule" --version-id v-2',), positionals=(DIR,), flags=GUARD),
    Verb("guidelines:export-files", "guidelines", "export-files", "Read", "Write a kind's guideline files to a folder.",
         "Write the guideline files of a kind (writing) to <dir>, byte for byte as they were saved. Reads the site and changes nothing there. --version N exports an older version. Runs on the command line only.",
         ("papyrus guidelines export-files ./guidelines --kind writing",), positionals=(DIR,)),
    # --- guidelines operator commands (legacy-routes slice): the context pack every procedure fetches first ---
    Verb("guidelines:show-editorial-context", "guidelines", "show-editorial-context", "Policies", "Read the editorial context pack for a section, Story or assignment.",
         "Read the editorial context pack: the publication's mission and policy, the section's and the assignment's laid over them, each entry with where it came from, and a pointer "
         "to every writing and image guideline and the design system the site stores. --section, --story and --assignment narrow it to what applies there; --max-characters cuts the text. "
         "The text is what an agent reads; --json prints the whole pack with its hash.",
         ("papyrus guidelines show-editorial-context", "papyrus guidelines show-editorial-context --section news --assignment assignment-7 --max-characters 20000"),
         flags={"maxCharacters": "max-characters"}),
    # --- end guidelines operator commands ---
)

# --- guidelines operator commands (legacy-routes slice): the old editorial commands, now words of guidelines --------------------------------------------
_EDITORIAL = "editorial_commands:"
VERBS += (
    wrapped("guidelines", "show-policy-pack", _EDITORIAL + "editorial_pack", "Policies", "Print the site's effective policy pack for a desk.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=False),
    wrapped("guidelines", "import-style-profile", _EDITORIAL + "editorial_import", "Policies", "Add a style profile's controls as editorial policies.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=True),
    wrapped("guidelines", "list-policies", _EDITORIAL + "editorial_policies_list", "Policies", "List the site's editorial policies.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=False),
    wrapped("guidelines", "import-starter-policies", _EDITORIAL + "editorial_policies_import_starter", "Policies", "Add a starter pack's policies the site does not have.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=True),
    wrapped("guidelines", "ensure-default-policies", _EDITORIAL + "editorial_policies_ensure_defaults", "Policies", "Import the starter packs of every enabled language once.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=True),
    wrapped("guidelines", "add-policies", _EDITORIAL + "editorial_policies_add", "Policies", "Create or version policies from a policy pack file.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=True),
    wrapped("guidelines", "export-policies", _EDITORIAL + "editorial_policies_export", "Policies", "Write the site's policies as a policy pack file.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=False),
    wrapped("guidelines", "apply-copy-edits", "copy_edit:run_command", "Policies", "Apply a policy's mechanical fixes to a Story version.", TAKES_ITS_FLAGS, "--help", lane=CLI_ANY, writes=True),
    wrapped("guidelines", "check-unchecked-drafts", _EDITORIAL + "editorial_check_drafts", "Policies", "Check every unpublished draft that has no stored check.", TAKES_ITS_FLAGS, "--help", lane=OPERATOR_WRITE, writes=True),
)
# --- end guidelines operator commands ---

FORMER: tuple[Former, ...] = (
    Former("guidelines history", ("guidelines list-versions",)), Former("guidelines save", ("guidelines save-version", "guidelines save-files")),
    Former("guidelines check", ("guidelines check-files", "guidelines check-draft")), Former("guidelines export", ("guidelines export-files",)),
    Former("guidelines convert", ("system content convert-guideline-files",)),
    Former("editorial check", ("guidelines run-editorial-checks",)), Former("editorial suggest", ("guidelines suggest-rewrite",)),
    Former("editorial check-version", ("guidelines check-version",)), Former("editorial languages", ("guidelines list-languages", "guidelines set-languages")),
    # --- guidelines operator commands (legacy-routes slice) ---
    Former("editorial context", ("guidelines show-editorial-context",)), Former("editorial pack", ("guidelines show-policy-pack",)),
    Former("editorial import", ("guidelines import-style-profile",)), Former("editorial copy-edit", ("guidelines apply-copy-edits",)),
    Former("editorial check-drafts", ("guidelines check-unchecked-drafts",)),
    Former("editorial policies list", ("guidelines list-policies",)), Former("editorial policies import-starter", ("guidelines import-starter-policies",)),
    Former("editorial policies ensure-defaults", ("guidelines ensure-default-policies",)), Former("editorial policies add", ("guidelines add-policies",)),
    Former("editorial policies export", ("guidelines export-policies",)),
    Former("editorial", (), "is gone. Its commands moved to papyrus guidelines; run papyrus guidelines --help."),
    # --- end guidelines operator commands ---
)


@tolerant
def _languages(result: dict, arguments: dict) -> list[str]:
    from ..editorial_commands import format_languages

    lines = format_languages(result["languages"])
    lines.append(f"revision\t{result['revision']}")
    return lines


@tolerant
def _language_edit(result: dict, arguments: dict) -> list[str]:
    """The listing, then what was done and what to run next, in the words the console's languages form and the old command used."""
    lines = _languages(result, arguments)
    if not result["edited"]:
        return lines
    verb = "Would" if result["dryRun"] else "Did"
    due = {name: step for name, step in result["starterPacks"].items() if not step["alreadyApplied"]}
    lines += [f"{verb} enable {tag}: written, translated and checked, not public (no page until --set-public {tag})." for tag in result["enabled"]]
    lines += [f"{verb} disable {tag}: its public flag, prefix, slug policy and segments go with it; its policies stay." for tag in result["disabled"]]
    lines += [f"{verb} import the starter pack {name}: {step['policies']} policies not on the site yet." for name, step in due.items()]
    if not (result["written"] or result["dryRun"]):
        lines.append("Nothing to change: the setting already says this.")
    else:
        lines.append("Dry run: nothing was written." if result["dryRun"] else "Saved. The next projection serves the languages as above.")
    if result["enabled"]:
        lines += ["Next:" if result["written"] else "After it is written, the next steps are:", *(f"  {line}" for line in result["next"])]
    return lines


@tolerant
def _version_check(result: dict, arguments: dict) -> list[str]:
    from ..editorial_commands import format_findings

    return [result["summaryLine"], *format_findings(result["findings"])]


@tolerant
def _editorial_context(result: dict, arguments: dict) -> list[str]:
    """The pack's text, which is what an agent reads."""
    return str(result["text"]).splitlines()


TEXT_RENDERERS = {"guidelines show-editorial-context": _editorial_context, "guidelines check-version": _version_check, "guidelines list-languages": _languages, "guidelines set-languages": _language_edit}
