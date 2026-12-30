"""The ``papyrus guidelines`` commands (PPY-9ee137): guidelines, editorial checks and the site's languages."""
from . import tolerant
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Group, Positional, Verb
from ._wrapped import wrapped
from ..figures.design_system_bundle import HELP as WITH_DESIGN_SYSTEM
from .knowledge import _options

GROUP = Group("guidelines", "Editorial & Visuals", "Writing, image and video guidelines.", ("Read", "Check", "Change", "Languages", "Policies"), cli_migrated=True, sub_nouns={"versions": "Saved versions of a guideline.", "drafts": "Drafts of a guideline.", "checks": "Editorial checks.", "announcements": "Announcement words and their rules.", "findings": "The findings of a saved version's check.", "rewrites": "Suggested rewrites.", "languages": "The site's languages.", "files": "Guidelines kept as files.", "context": "The editorial context an agent reads."})

GUARD = {"expectedCurrentVersionId": "version-id"}
SCOPE = "--section narrows it to one section and --language to one language's overlay."
DOCUMENT = ("Give the document as the body (YAML or JSON; on the command line --body-file PATH, or - for standard input). A writing guideline stored as files takes --files as a JSON object of "
            "path to text instead. An image document is laid over the current style, as images style create produces.")
SAVE_RULES = ("Only an admin saves, or an agent acting for one: in an admin's signed-in session, or with the AWS credentials (--auth iam). --on-instruction-of, --quote and --agent are optional "
              "and recorded: the version records the agent and the person. Adding, changing or removing a binding rule needs an admin, a person or an agent in the admin's session.")
DIR = Positional("dir", "dir")

VERBS: tuple[Verb, ...] = (
    Verb("guidelines:show", "guidelines", "show", "Read", "Read a kind of guidelines for the site or one section.",
         f"Read a kind of guidelines (--kind writing, image, video or any registered kind): the stored document, its version, and the version-id that save-version must quote. {SCOPE} "
         "--version N reads an older version. A kind with nothing stored answers not found with the version-id none, which the first save-version quotes.",
         ("papyrus guidelines show --kind writing", "papyrus guidelines show --kind image --version 3")),
    Verb("guidelines:resolve", "guidelines", "resolve", "Read", "Show the effective guidelines, with where each field came from.",
         f"Show the guidelines that apply: the site's, a section's laid over them, and one language's overlay on top, with the layer every field came from. {SCOPE[:-1]}; --channel adds the rules written for one channel (x, linkedin, email).",
         ("papyrus guidelines resolve --kind writing --section news --language es-419",)),
    Verb("guidelines:versions-list", "guidelines", "list", "Read", "List the versions of a kind of guidelines.",
         f"List the versions of a kind of guidelines, newest first, with who changed each, when and why. {SCOPE}", ("papyrus guidelines versions list --kind writing",), sub_noun="versions"),
    Verb("guidelines:versions-diff", "guidelines", "diff", "Change", "Show what saving a guideline document would change.",
         f"Show what saving a document would change, field by field and for binding rules. Nothing is saved. {DOCUMENT} {SCOPE}",
         ("papyrus guidelines versions diff --kind writing",), body="body", sub_noun="versions"),
    Verb("guidelines:save-revision", "guidelines", "save-revision", "Change", "Save a guideline document as the next version.",
         f"Save a document (or writing guideline files) as the next version of its kind and scope. {SAVE_RULES} --version-id is the version-id that show printed (none for the first save); a stale one "
         f"is refused, so read it again. --reason says why. {DOCUMENT} {SCOPE}",
         ('papyrus guidelines save-revision --kind writing --reason "Narrowed the audience" --version-id v-2',), flags=GUARD, body="body"),
    Verb("guidelines:drafts-check", "guidelines", "check", "Check", "Check draft text against the site's guideline files.",
         "Check the draft (the body; on the command line --body-file PATH) against the site's stored guideline files, with no model: listed words, patterns and lengths are decided, and a rule "
         "that needs judgement is listed as not checked offline. The site's guidelines always apply; --section and --channel add theirs; --language says which language's rules apply. --kind defaults to writing.",
         ("papyrus guidelines drafts check --section news",), body="body", sub_noun="drafts"),
    Verb("guidelines:checks-run", "guidelines", "run", "Check", "Check draft text against the editorial policies.",
         "Check the draft (the body) against the site's editorial policies, the way a saved version is checked: every finding with its id, policy and place. --story names the Story the draft revises, "
         "so its own saved versions are not counted as other Stories. --language defaults to the site's primary language. Read only.",
         ("papyrus guidelines checks run --story story-1",), body="body", sub_noun="checks"),
    Verb("guidelines:announcements-check", "guidelines", "check", "Check", "Check announcement words against the site's announcement rules.",
         "Run the site's announcement copy edit over the words (the body; a thread's posts separated by a line of ---), as the sender runs it before anything goes to X or LinkedIn: every problem in plain words, "
         "the number of announcement rules applied, and whether the words are clean. --section adds the Story's section policies and --language says which language's rules apply. A site with no announcement rules "
         "is refused and told to add them (guidelines add-policies --scope announcements). Sends and saves nothing.",
         ("papyrus guidelines announcements check --section news",), body="body", sub_noun="announcements"),
    Verb("guidelines:rewrites-suggest", "guidelines", "suggest", "Check", "Suggest rewrites for one finding or passage.",
         "Give rewrite options for one finding of run-editorial-checks (--finding-id) or for an exact passage of the draft (--select). --note steers them ('shorter'). Prints options and never edits the draft. "
         "The draft is the body; give the same draft you checked.", ('papyrus guidelines rewrites suggest --finding-id f-3 --note "shorter"',), body="body", sub_noun="rewrites"),
    Verb("guidelines:versions-check", "guidelines", "check", "Check", "Run the editorial checks on a saved Story version.",
         "Check one saved version of a Story (its item id, such as story-1-v2), store the result with it and return every finding. A finished check updates the Story's checklist.",
         ("papyrus guidelines versions check story-1-v2",), positionals=(Positional("itemId", "item-id"),), sub_noun="versions"),
    Verb("guidelines:findings-dismiss", "guidelines", "dismiss", "Check", "Dismiss one finding of a saved version's check, with a reason.",
         "Dismiss a finding of the stored check of one saved Story version (its item id, such as story-1-v2; the finding id is in versions check's output) because the text is right as it stands. "
         "The reason is required and is recorded with who dismissed it. The copy-edit step closes only when every violation and review finding is fixed in a newer checked version or dismissed here. "
         "A dismissal belongs to that version's text.",
         ('papyrus guidelines findings dismiss story-1-v2 --finding-id f-3 --reason "The closing is quoted from the agency feed on purpose."',),
         positionals=(Positional("itemId", "item-id"),), sub_noun="findings"),
    Verb("guidelines:languages-list", "guidelines", "list", "Languages", "Show how the site serves its languages.",
         "Show the languages the site writes in: for each, whether it is public, its URL prefix and slug policy, and whether translation on publish is on. revision is what set-languages must quote.",
         ("papyrus guidelines languages list",), sub_noun="languages"),
    Verb("guidelines:set-languages", "guidelines", "set-languages", "Languages", "Change which languages the site writes in and serves.",
         "Enable or disable languages (--enable, --disable: comma lists of tags such as es-419), choose the public ones (--set-public, a comma list; empty makes only the primary public) and set "
         "each language's URL prefix (--set-prefix TAG=PREFIX), slug policy (--set-slug TAG=POLICY: translated, characters, pinyin or primary) and path segments (--set-segment TAG:SEGMENT=TRANSLATED); "
         "several go in one comma list, and an empty value returns a language to its default. --auto on|off translates every Story on publish (needs --auto-automation); --auto-publish on|off publishes clean "
         "translations. --revision is the revision list-languages printed; if the settings changed since, the write is refused as stale. A language with translations cannot be disabled. --dry-run shows the result and writes nothing.",
         ("papyrus guidelines set-languages --revision 2026-12-07T10:00:00Z --enable es-419", "papyrus guidelines set-languages --revision none --set-public es-419 --dry-run"), flags={"expectedRevision": "revision"}),
    Verb("guidelines:files-check", "guidelines", "check", "Check", "Check files on this machine against guideline files in a folder.",
         "Check files against the guideline files in <dir> (one folder per guideline, each holding GUIDELINE.md), with no network and no model. The publication's guidelines always apply; --scopes adds "
         "section/<id> or channel/<name> (comma list); --language picks which language's rules are decided. Exits 1 when an error guideline finds something. Runs on the command line only. File names must not contain spaces.",
         ("papyrus guidelines files check ./guidelines draft.md notes.md --scopes section/news",), positionals=(DIR, Positional("files", "files", variadic=True)), local=True, sub_noun="files"),
    Verb("guidelines:files-diff", "guidelines", "diff", "Change", "Show what saving a folder of guideline files would change.",
         "Show what saving the guideline files in <dir> as writing guidelines would change. Nothing is saved. Runs on the command line only.",
         ("papyrus guidelines files diff ./guidelines --kind writing",), positionals=(DIR,), sub_noun="files"),
    Verb("guidelines:files-save-revision", "guidelines", "save-revision", "Change", "Save a folder of guideline files as the next version.",
         f"Save the guideline files in <dir> as the next version of the writing guidelines. {SAVE_RULES} --version-id is the version-id show printed (none for the first save). Runs on the command line only.",
         ('papyrus guidelines files save-revision ./guidelines --kind writing --reason "Plain claims rule" --version-id v-2',), positionals=(DIR,), flags=GUARD, sub_noun="files"),
    Verb("guidelines:files-export", "guidelines", "export", "Read", "Write a kind's guideline files to a folder.",
         "Write the guideline files of a kind (writing) to <dir>, byte for byte as they were saved. Reads the site and changes nothing there. --version N exports an older version. Runs on the command line only.",
         ("papyrus guidelines files export ./guidelines --kind writing",), positionals=(DIR,), sub_noun="files"),
    # --- guidelines operator commands (legacy-routes slice): the context pack every procedure fetches first ---
    Verb("guidelines:context-show", "guidelines", "show", "Policies", "Read the editorial context pack for a section, Story or assignment.",
         "Read the editorial context pack: the publication's mission and policy, the section's and the assignment's laid over them, each entry with where it came from, and a pointer "
         "to every writing and image guideline and the design system the site stores. --section, --story and --assignment narrow it to what applies there; --max-characters cuts the text. "
         f"The text is what an agent reads; --json prints the whole pack with its hash. {WITH_DESIGN_SYSTEM} Use it when the work includes a figure.",
         ("papyrus guidelines context show", "papyrus guidelines context show --section news --assignment assignment-7 --max-characters 20000", "papyrus guidelines context show --story story-1 --with-design-system"),
         flags={"maxCharacters": "max-characters"}, sub_noun="context"),
    # --- end guidelines operator commands ---
)

# --- guidelines operator commands (legacy-routes slice): the old editorial commands, now words of guidelines --------------------------------------------
_EDITORIAL = "editorial_commands:"
VERBS += (
    wrapped("guidelines", "show-policy-pack", _EDITORIAL + "editorial_pack", "Policies", "Print the site's effective policy pack for a desk.",
            "Print the site's effective policy pack: --section narrows it to one section (its policies replace the publication's with the same key), --language names the language of the text the pack checks "
            "(the default is the site's primary language), and --output writes it to a file instead of printing it. It reads only.",
            "--section news --language es-419", lane=CLI_ANY, writes=False, options=_options(text="section language output"), note=""),
    wrapped("guidelines", "import-style-profile", _EDITORIAL + "editorial_import", "Policies", "Add a style profile's controls as editorial policies.",
            "Add a style profile's controls to the site as editorial policies. --profile is a style profile file (YAML or JSON); --replace overwrites policies that already exist with the same key. "
            "To keep the checks in step with the writing guidelines instead, save them with guidelines save-revision --kind writing. It writes at once: it has no --dry-run.",
            "--profile publications/anthus/style-profile.yml", lane=CLI_ANY, writes=True, options=_options(text="profile", switch="replace"), required=("profile",), note=""),
    wrapped("guidelines", "list-policies", _EDITORIAL + "editorial_policies_list", "Policies", "List the site's editorial policies.",
            "List the site's editorial policies: scope, language, key, severity, whether enabled and source. --json prints them as JSON. It reads only.",
            "--json", lane=CLI_ANY, writes=False, options=_options(switch="json"), note=""),
    wrapped("guidelines", "import-starter-policies", _EDITORIAL + "editorial_policies_import_starter", "Policies", "Add a starter pack's policies the site does not have.",
            "Add a starter pack's policies that the site does not have yet. Name the pack: ai-writing-tells, plain-language, asd-ste100, typography-es, ai-writing-tells-zh-hans and the others Humanus ships. It writes at once.",
            "plain-language", lane=CLI_ANY, writes=True, options=_options(text="name"), positionals=(Positional("name", "pack"),), required=("name",), note=""),
    wrapped("guidelines", "ensure-default-policies", _EDITORIAL + "editorial_policies_ensure_defaults", "Policies", "Import the starter packs of every enabled language once.",
            "Write the language of older policies, then import the starter packs of every enabled language once (what a deploy does). It takes no flags and writes at once.",
            "", lane=CLI_ANY, writes=True, options={}, note=""),
    wrapped("guidelines", "add-policies", _EDITORIAL + "editorial_policies_add", "Policies", "Create or version policies from a policy pack file.",
            "Create or version policies (with classifier questions) from a policy-pack-v1 file (--file, JSON or YAML). --dry-run prints the plan and writes nothing. --publication refuses unless the site's "
            "publication key is that one. --actor says who ran it, recorded in each policy's source. --scope says where the policies apply: the whole publication (the default), or a scope such as announcements, whose policies check X and LinkedIn posts only.",
            "--file pack.yml --dry-run", lane=CLI_ANY, writes=True, options=_options(text="file publication actor scope", switch="dry-run"), required=("file",), note=""),
    wrapped("guidelines", "export-policies", _EDITORIAL + "editorial_policies_export", "Policies", "Write the site's policies as a policy pack file.",
            "Write the site's publication policies as a policy-pack-v1 file (--file, ending .json, .yml or .yaml). --language is the pack's language (the policies written for exactly it, or * for the neutral ones; "
            "the default is the site's primary language). --pack-id names the pack (site-policies by default), --pack-version its version (the highest policy version by default), and --publication refuses unless "
            "the site's publication key is that one. It reads only.",
            "--file policies.yml --language es-419", lane=CLI_ANY, writes=False, options=_options(text="file language pack-id pack-version publication"), required=("file",), note=""),
    wrapped("guidelines", "apply-copy-edits", "copy_edit:run_command", "Policies", "Apply a policy's mechanical fixes to a Story version.",
            "Apply a policy's mechanical fixes to a Story version as a new version by AI, attach rewrite options for the rest, and raise a review request when an error finding survives. It never publishes. "
            "--story is the Story's lineage id and --version a version id (the newest by default). --no-suggest skips the rewrite options (no model call). --dry-run prints the mechanical fixes and writes nothing.",
            "--story story-1 --dry-run", lane=CLI_ANY, writes=True, options=_options(text="story version", switch="no-suggest dry-run json"), required=("story",), note=""),
    wrapped("guidelines", "check-unchecked-drafts", _EDITORIAL + "editorial_check_drafts", "Policies", "Check every unpublished draft that has no stored check.",
            "Check every unpublished draft version that has no stored check yet. --limit stops after that many (0, the default, is all of them); --dry-run lists what would be checked and writes nothing.",
            "--limit 20 --dry-run", lane=OPERATOR_WRITE, writes=True, options=_options(whole="limit", switch="dry-run"), note=""),
)
# --- end guidelines operator commands ---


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
    """The pack's text, which is what an agent reads, then the design system when --with-design-system asked for it."""
    from ..figures.design_system_bundle import bundle_lines, KEY

    return str(result["text"]).splitlines() + bundle_lines(result.get(KEY))


TEXT_RENDERERS = {"guidelines context show": _editorial_context, "guidelines versions check": _version_check, "guidelines languages list": _languages, "guidelines set-languages": _language_edit}
