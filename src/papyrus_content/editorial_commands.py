"""The editorial commands of `papyrus guidelines` (``show-policy-pack``, ``list-policies`` and the rest): the site's editorial policies, checked by Humanus from the command line. The draft checks, the rewrite options, the version check and the
language settings are library functions here (``draft_check``, ``suggest_options``, ``version_check``, ``language_edit``) that ``papyrus guidelines`` runs (PPY-9ee137).

    papyrus guidelines show-policy-pack [--section KEY] [--language TAG] [--output FILE]
    papyrus guidelines import-style-profile --profile publications/<pub>/style-profile.yml [--replace]
    papyrus guidelines list-policies | import-starter-policies NAME | ensure-default-policies
    papyrus guidelines add-policies --file PACK [--dry-run] [--publication KEY] [--actor NAME]
    papyrus guidelines export-policies --file PACK [--language TAG] [--pack-id ID] [--pack-version V]
    papyrus guidelines check-unchecked-drafts [--limit N] [--dry-run]

Policies and settings come from the site (EditorialPolicy / EditorialCheckSettings,
read with the authoring role) unless `--pack` names a Humanus policy-pack file.
The newsroom's article editor runs the same checks; this is for agents and scripts.

A draft is checked in its language: `--language`, or the site's primary language (the
editorial settings' `languages.primary`), which is the language every Story is written in
until the multilingual plan's Story language field exists (`editorial_languages`).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

import humanus

from . import editorial_policy_pack as policy_pack
from .editorial_checks import (
    PUBLICATION_SCOPE,
    GraphQLEditorialStore,
    Services,
    StaleLanguageSettings,
    check_draft,
    ensure_default_policies,
    import_starter_pack,
    plan_default_policies,
    policy_identity,
    put_languages,
    record_from_policy,
    settings_from,
    suggest_rewrite,
)
from .editorial_languages import ANY_LANGUAGE, canonical, primary_language, site_language
from .editorial_languages import registers_for
from .language_serving import checked_serving, describe_serving, edit_enabled, edit_serving

STORY_HELP = "The story (lineage id or slug) this draft revises, so its own saved versions are not compared as other stories by the cross-story boilerplate check."
LANGUAGE_HELP = "Language of the draft (en, es-419, zh-Hans ...). Default: the site's primary language, the language its Stories are written in."


class PackFileStore:
    """Serves one policy-pack file's policies, with no settings or decisions."""

    def __init__(self, path: Path) -> None:
        pack = humanus.load_policy_pack(path)
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() == ".json":
            payload = json.loads(text)
        else:
            import yaml

            payload = yaml.safe_load(text)
        self._records = [record_from_policy(policy, scope=PUBLICATION_SCOPE, language=pack.language, source=f"file:{path.name}") for policy in payload["policies"]]
        self._guidance = pack.guidance or ""
        # The file's language is the only language it can check; a language-neutral file checks text in any language the caller names.
        self._languages = None if pack.language == ANY_LANGUAGE else {"primary": pack.language, "enabled": [pack.language]}

    def list_policies(self) -> list[dict[str, Any]]:
        return self._records

    context_mode = 'local'

    def get_editorial_context(self, section: str | None) -> dict[str, Any]:
        from .editorial_context import build_context
        entries = [{'scope': 'publication', 'kind': 'guidance',
                    'text': self._guidance or 'Explicit local policy pack; apply its enabled controls only.',
                    'source': {}}]
        return build_context({'key': 'explicit-policy-file'}, {'sectionId': section}, entries, mode='local',
                             warnings=['Explicit file policy; not current hosted doctrine.'])

    def get_settings(self) -> dict[str, Any] | None:
        return {"settings": {"guidance": self._guidance, **({"languages": self._languages} if self._languages else {})}}

    def list_feedback(self) -> list[dict[str, Any]]:
        return []

    def create_policy(self, record: dict[str, Any]) -> None:
        raise ValueError("A policy-pack file is read-only here.")

    update_policy = create_policy

    def put_settings(self, values: dict[str, Any], *, exists: bool, expected_updated_at: str | None = None) -> None:
        raise ValueError("A policy-pack file is read-only here.")


def _store(pack: str | None):
    return PackFileStore(Path(pack).resolve()) if pack else GraphQLEditorialStore()


def _emit(payload: Any, output: str | None) -> None:
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if output:
        Path(output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _language(args: argparse.Namespace, settings: dict[str, Any]) -> str:
    return args.language or primary_language(settings)


def editorial_pack(flags: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="papyrus guidelines show-policy-pack", description="Print the site's policy pack for a section and language.")
    parser.add_argument("--section", default=None, help="Desk key whose policies replace publication policies with the same key.")
    parser.add_argument("--language", default=None, help="The language of the text the pack checks. Default: the site's primary language.")
    parser.add_argument("--output", default=None)
    args = parser.parse_args(flags)
    store = GraphQLEditorialStore()
    from .editorial_model_context import editing_pack
    settings = settings_from(store)
    _emit(editing_pack(store, args.section, settings, site_language(_language(args, settings), settings)), args.output)


def import_style_profile(store, profile: Path, *, replace: bool) -> dict[str, int]:
    """Add a style profile's controls to the store as publication policies."""
    existing = {policy_identity(r): r for r in store.list_policies()}
    pack = humanus.policy_pack_from_style_profile(profile)
    counts = {"created": 0, "replaced": 0, "skipped": 0}
    for policy in pack["policies"]:
        record = record_from_policy(policy, scope=PUBLICATION_SCOPE, language=pack["language"], source=f"style-profile:{pack['packId']}")
        current = existing.get(policy_identity(record))
        if current is None:
            store.create_policy(record)
            counts["created"] += 1
        elif replace:
            store.update_policy({**record, "id": current["id"], "version": int(current.get("version") or 1) + 1})
            counts["replaced"] += 1
        else:
            counts["skipped"] += 1
    return counts


def editorial_import(flags: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="papyrus guidelines import-style-profile",
        description="Add a style profile's controls to the site as editorial policies (scope: publication). To keep the checks in step with the writing guidelines "
                    "instead, save them with `papyrus guidelines save-revision --kind writing`.",
    )
    parser.add_argument("--profile", required=True, help="Style profile YAML/JSON, e.g. publications/anthus/style-profile.yml")
    parser.add_argument("--replace", action="store_true", help="Overwrite policies that already exist with the same key.")
    args = parser.parse_args(flags)
    counts = import_style_profile(GraphQLEditorialStore(), Path(args.profile).resolve(), replace=args.replace)
    print(f"{counts['created']} created, {counts['replaced']} replaced, {counts['skipped']} already present (--replace overwrites)")


def draft_check(body: str, services: Services, *, story: str | None = None, section: str | None = None, language: str | None = None) -> dict[str, Any]:
    """Check a draft against the site's editorial policies (read only), in ``language`` or the site's primary language."""
    language = language or primary_language(settings_from(services.store))
    return check_draft({"body": body, "format": "markus", "section": section, "language": language}, services, story=story)


def suggest_options(body: str, services: Services, *, finding_id: str | None = None, select: str | None = None, note: str | None = None, story: str | None = None,
                    section: str | None = None, language: str | None = None) -> dict[str, Any]:
    """Rewrite options for one finding (``finding_id``, from ``draft_check`` on the same draft) or an exact passage of the draft (``select``). Never edits the draft."""
    language = language or primary_language(settings_from(services.store))
    arguments: dict[str, Any] = {"body": body, "format": "markus", "section": section, "language": language, "note": note}
    if finding_id:
        result = check_draft({"body": body, "format": "markus", "section": section, "language": language}, services, story=story)
        finding = next((f for f in result["findings"] if f["id"] == finding_id), None)
        if finding is None:
            raise ValueError(f"No finding {finding_id} in this draft; run the editorial checks again.")
        arguments["finding"] = json.dumps(finding)
    else:
        start = body.find(select)
        if start < 0:
            raise ValueError("The text to rewrite is not in the draft.")
        to_utf16 = lambda index: len(body[:index].encode("utf-16-le")) // 2  # noqa: E731
        arguments["selection"] = json.dumps({"start": to_utf16(start), "end": to_utf16(start + len(select))})
    try:
        return suggest_rewrite(arguments, services)
    except humanus.SuggestUnavailableError as error:
        raise ValueError(str(error)) from error


def _tag_values(pairs: list[str], flag: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for pair in pairs:
        tag, separator, value = pair.partition("=")
        if not separator or not tag.strip():
            raise ValueError(f"{flag} takes TAG=VALUE (for example {flag} es-419=es); an empty VALUE returns the language to its default.")
        values[tag.strip()] = value.strip()
    return values


def format_languages(languages: dict[str, Any]) -> list[str]:
    """One line per enabled language: whether it is public, its URL prefix and its slug policy, each marked when it is the default."""
    description = describe_serving(languages)
    if not description["ok"]:
        return [f"The languages setting is refused: {description['message']}"]
    lines = [f"primary\t{description['primary']}", "language\tpublic\tprefix\tslug policy"]
    for row in description["languages"]:
        if row["primary"]:
            lines.append(f"{row['tag']}\tpublic (the primary: always)\t/ (root)\t-")
            continue
        custom_prefix = row["prefix"] != row["defaultPrefix"]
        custom_slug = row["slugPolicy"] != row["defaultSlugPolicy"]
        lines.append(
            f"{row['tag']}\t{'public' if row['public'] else 'not public (written, translated and checked; no page)'}"
            f"\t/{row['prefix']}/{'' if custom_prefix else ' (default)'}\t{row['slugPolicy']}{'' if custom_slug else ' (default)'}"
        )
    for row in description["languages"]:
        for english, translated in sorted(row.get("segments", {}).items()):
            lines.append(f"segment\t{row['tag']}\t/{english}/ -> /{translated}/")
    auto = description.get("auto")
    lines.append("translate on publish\toff" if auto is None else
                 f"translate on publish\ton, automation {auto['automation']}, {'publishes clean translations' if auto['publish'] else 'saves them for a person to publish'}")
    return lines


def parse_tag_values(entries: str | None, flag: str) -> dict[str, str]:
    """``TAG=VALUE,TAG=VALUE`` from a comma list (an empty VALUE returns the language to its default)."""
    return _tag_values([part.strip() for part in (entries or "").split(",") if part.strip()], flag)


def parse_segment_values(entries: str | None) -> dict[str, dict[str, str]]:
    """``TAG:SEGMENT=TRANSLATED,TAG:SEGMENT=TRANSLATED`` from a comma list."""
    return _segment_values([part.strip() for part in (entries or "").split(",") if part.strip()])


def _segment_values(entries: list[str]) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for entry in entries:
        head, equals, value = entry.partition("=")
        tag, colon, segment = head.partition(":")
        if not equals or not colon or not tag or not segment:
            raise ValueError(f"--set-segment takes TAG:SEGMENT=TRANSLATED, not {entry!r}.")
        found.setdefault(tag, {})[segment] = value
    return found


def settings_revision(store) -> str:
    """The revision of the stored language settings: the settings row's ``updatedAt``, or ``none`` when the site has never stored settings."""
    row = store.get_settings()
    return str((row or {}).get("updatedAt") or "none") if row else "none"


def language_edit(store, edit: dict[str, Any], *, dry_run: bool = False, counts=None, expected_revision: str | None = None) -> dict[str, Any]:
    """Show or change how the site serves its languages (the rules of Administration > Editorial checks, checked before anything is saved).

    ``edit`` holds ``enable`` and ``disable`` (tag lists), ``public`` (a tag list, or None to leave it), ``prefixes``, ``slugs`` (TAG -> value) and ``segments``
    (TAG -> {segment: translated}) and ``auto`` (``enabled``, ``automation``, ``publish``). With ``expected_revision`` the write holds only while the stored
    settings still have that revision (``settings_revision``): a settings row that changed since raises ``StaleRevision``. ``counts`` says how many Stories are
    translated into the languages being disabled (default: read from the site). Returns the resulting settings and what changed; nothing is printed."""
    revision = settings_revision(store)
    if expected_revision is not None and expected_revision != revision:
        raise StaleLanguageSettings("The language settings changed. Read them again and retry.")
    before = settings_from(store)["languages"]
    checked_serving(before)   # a stored setting that breaks a rule is said first; edits are checked on top of it
    enable, disable = list(edit.get("enable") or []), list(edit.get("disable") or [])
    auto_edit = dict(edit.get("auto") or {})
    listing = edit.get("public") is not None or edit.get("prefixes") or edit.get("slugs") or edit.get("segments") or auto_edit
    editing = bool(listing or enable or disable)
    after = before
    if enable or disable:
        after = edit_enabled(after, enable=enable, disable=disable)
    removed = [tag for tag in site_languages_of(before) if tag not in site_languages_of(after)]
    if removed:
        refuse_translated(removed, (counts or translation_counts)(removed))
    if listing:
        after = edit_serving(after, public=edit.get("public"), prefixes=edit.get("prefixes") or None, slugs=edit.get("slugs") or None,
                             segments=edit.get("segments") or None, auto=auto_edit or None)
    packs = plan_default_policies(store, after) if enable else {}
    added = [tag for tag in site_languages_of(after) if tag not in site_languages_of(before)]
    due = {name: step for name, step in packs.items() if not step["alreadyApplied"]}
    changed = bool(editing and (after != before or due))
    if changed and not dry_run:
        if after != before:
            put_languages(store, after, None if revision == "none" else revision)
        if enable:
            ensure_default_policies(store)
    return {"languages": after, "serving": describe_serving(after), "edited": editing, "written": changed and not dry_run, "dryRun": bool(dry_run and editing), "enabled": added,
            "disabled": removed, "starterPacks": packs, "next": next_commands(added), "revision": settings_revision(store) if changed and not dry_run else revision}


def _tags(value: str | None, flag: str) -> list[str]:
    """The tags of a comma-separated flag value; a flag with no tag in it is refused."""
    if value is None:
        return []
    tags = [tag.strip() for tag in value.split(",") if tag.strip()]
    if not tags:
        raise ValueError(f"{flag} takes language tags such as es-419 or zh-Hans, separated by commas.")
    return tags


def site_languages_of(languages: dict[str, Any]) -> list[str]:
    """The enabled languages of a ``languages`` object, in Humanus's spelling."""
    return [canonical(tag) for tag in languages.get("enabled") or []]


def translation_counts(tags: list[str], client=None) -> dict[str, int]:
    """How many Stories the site holds as translations into each of ``tags``: the translations' own rows (language group other than their lineage),
    read through the version-state index, the same read ``papyrus stories backfill-languages`` makes. Only asked before a language is disabled."""
    from .item_language import LANGUAGE_FIELD, localization_original
    from .item_language_backfill import read_rows

    if client is None:
        from .graphql_authoring import create_authoring_client

        client, _ = create_authoring_client()
    tenant = getattr(client, "tenant_id", None)
    lineages: dict[str, set[str]] = {tag: set() for tag in tags}
    for row in read_rows(client):
        language = row.get(LANGUAGE_FIELD)
        if language and canonical(language) in lineages and localization_original(row, tenant):
            lineages[canonical(language)].add(str(row.get("lineageId") or row["id"]))
    return {tag: len(found) for tag, found in lineages.items()}


def refuse_translated(tags: list[str], counts: dict[str, int]) -> None:
    held = {tag: counts.get(tag, 0) for tag in tags if counts.get(tag, 0)}
    if held:
        what = "; ".join(f"{tag} has {count} translated {'Story' if count == 1 else 'Stories'}" for tag, count in held.items())
        raise ValueError(f"Not disabled: {what}. Taking a language out of the site's languages would leave those translations with a language the site does not write in, "
                         "and a published one without its page. Nothing was changed.")


def next_commands(tags: list[str]) -> list[str]:
    """What an editor does after enabling ``tags``: the language's guidelines, the translation, and going public."""
    lines: list[str] = []
    for tag in tags:
        register = registers_for(tag)
        starter = Path(__file__).parent / "data" / "glossary" / f"{tag}.json"
        lines.append(f"papyrus guidelines save-revision --kind writing --language {tag} --body-file OVERLAY.json --reason TEXT --version-id none   # {tag} tone, words to prefer and avoid"
                     + (f", and register ({' or '.join(register)})" if register else "") + "; the translator and the judge both read it")
        lines.append(f"papyrus guidelines save-revision --kind glossary --language {tag} --body-file "
                     + (str(starter) if starter.exists() else "GLOSSARY.json")
                     + f" --reason \"Starter glossary\" --version-id none")
        lines.append(f"papyrus stories localizations create LINEAGE --language {tag}   # ask for one published Story's translation")
        lines.append(f"papyrus guidelines set-languages --revision REVISION --set-public {tag}   # when its interface strings are complete and translations are ready for readers")
    return lines


def editorial_policies_pack(store, args: argparse.Namespace) -> None:
    if args.publication and store.publication_key() != args.publication:
        raise ValueError(f"This site's publication is not {args.publication}; nothing was changed.")
    path = Path(args.file).resolve()
    if args.action == "export":
        language = args.language or primary_language(settings_from(store))
        pack, left_out = policy_pack.export_pack(store, pack_id=args.pack_id, pack_version=args.pack_version, language=language)
        policy_pack.write_pack(path, pack)
        print(f"Exported {len(pack['policies'])} {pack['language']} policies to {path}"
              + (f" ({left_out} left out: a pack has one language and no section scope)" if left_out else ""))
        return
    payload = policy_pack.load_pack_payload(path)
    steps = policy_pack.plan_policies(store, payload, actor=args.actor or policy_pack.DEFAULT_ACTOR, **({"scope": args.scope} if args.scope else {}))
    for step in steps:
        print(policy_pack.describe_step(step, done=not args.dry_run))
    if not args.dry_run:
        policy_pack.apply_plan(store, steps)
    changed = sum(step["action"] != "unchanged" for step in steps)
    print(f"{'Dry run: ' if args.dry_run else ''}{changed} of {len(steps)} policies {'would change' if args.dry_run else 'changed'}")


def editorial_policies(flags: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="papyrus guidelines", description="List or add the site's editorial policies.")
    subcommands = parser.add_subparsers(dest="action", required=True)
    listing = subcommands.add_parser("list", help="The site's policies: key, scope, severity, enabled, source.")
    listing.add_argument("--json", action="store_true")
    starter = subcommands.add_parser("import-starter", help="Add a Humanus starter pack's policies that the site does not have yet.")
    starter.add_argument("name", help="A starter pack Humanus ships: ai-writing-tells, plain-language, asd-ste100, typography-es, ai-writing-tells-zh-hans ...")
    announcement = subcommands.add_parser("check-announcement", help="Dry check: run the site's announcement copy edit on words from a file (posts of a thread separated by a line of ---). Sends and saves nothing.")
    announcement.add_argument("--file", required=True, help="A text file with the post's words, or a thread's posts separated by a line of ---.")
    announcement.add_argument("--section", default=None, help="The Story's section, whose policies apply with the publication's and the announcements'.")
    announcement.add_argument("--language", default=None)
    ensure = subcommands.add_parser("ensure-defaults", help="Write the language of older policies, then import the starter packs of every enabled language once (what a deploy does).")
    add = subcommands.add_parser("add", help="Create or version policies (with classifier questions) from a policy-pack-v1 file.")
    add.add_argument("--file", required=True, help="Humanus policy-pack-v1 file (JSON or YAML).")
    add.add_argument("--dry-run", action="store_true", help="Print the plan; write nothing.")
    add.add_argument("--publication", default=None, help="Refuse unless the site's publication key is this.")
    add.add_argument("--scope", default=None, help="Where the policies apply: the whole publication (default), or a scope such as announcements, whose policies check X and LinkedIn posts only.")
    add.add_argument("--actor", default=None, help=f"Who ran this, recorded in each policy's source (default {policy_pack.DEFAULT_ACTOR}).")
    export = subcommands.add_parser("export", help="Write the site's publication policies as a policy-pack-v1 file.")
    export.add_argument("--file", required=True, help="Output file (.json, .yml or .yaml).")
    export.add_argument("--language", default=None, help="The pack's language: its policies written for exactly this language (or * for the neutral ones). "
                                                         "Default: the site's primary language.")
    export.add_argument("--pack-id", default="site-policies")
    export.add_argument("--pack-version", default=None, help="Default: the highest policy version.")
    export.add_argument("--publication", default=None, help="Refuse unless the site's publication key is this.")
    for subparser, words in ((listing, "list-policies"), (starter, "import-starter-policies"), (ensure, "ensure-default-policies"), (add, "add-policies"), (export, "export-policies")):
        subparser.prog = f"papyrus guidelines {words}"
    args = parser.parse_args(flags)
    store = GraphQLEditorialStore()
    if args.action in ("add", "export"):
        editorial_policies_pack(store, args)
    elif args.action == "list":
        rows = sorted(store.list_policies(), key=lambda row: (row["scope"], row.get("language") or "", row["policyKey"]))
        if args.json:
            _emit([{key: row.get(key) for key in ("policyKey", "scope", "language", "severity", "enabled", "source", "version")} for row in rows], None)
            return
        for row in rows:
            print(f"{row['scope']}\t{row.get('language')}\t{row['policyKey']}\t{row['severity']}\t{'enabled' if row.get('enabled') else 'disabled'}\t{row.get('source')}")
        print(f"{len(rows)} policies")
    elif args.action == "check-announcement":
        from .announcements.copy_edit_gate import CopyEdit
        from .announcements.thread import split_posts

        posts = split_posts(Path(args.file).read_text(encoding="utf-8"))
        problems = CopyEdit(store).problems(posts, args.section, args.language)
        print("\n".join(problems) if problems else f"No problems found in {len(posts)} post{'s' if len(posts) != 1 else ''}.")
        raise SystemExit(1 if problems else 0)
    elif args.action == "import-starter":
        counts = import_starter_pack({"name": args.name}, Services(store=store))
        print(f"{args.name}: {counts['created']} created, {counts['skipped']} already present")
    else:
        _emit(ensure_default_policies(store), None)


LOGGER = logging.getLogger(__name__)
CHECK_ITEM_VERSION = "mutation CheckItemVersion($itemId: ID!) { checkItemVersion(itemId: $itemId) }"
LIST_CHECK_RUNS = "query ListEditorialCheckRuns($nextToken: String) { listEditorialCheckRuns(limit: 1000, nextToken: $nextToken) { items { id contentHash } nextToken } }"
CHECKED_ITEM_TYPES = ("article", "page")


def request_item_check(item_id: str, execute=None) -> dict[str, Any]:
    """Ask the site's editorial-checks function to check one saved version and store the result with it."""
    if execute is None:
        from .graphql_http import execute_graphql

        execute = execute_graphql
    from .editorial_checks import _awsjson_document

    return _awsjson_document(execute(CHECK_ITEM_VERSION, {"itemId": item_id})["checkItemVersion"])


GET_CHECK_RUN = "query GetEditorialCheckRun($id: ID!) { getEditorialCheckRun(id: $id) { id itemId lineageId versionNumber section contentHash packVersion violations reviews findings lanes checkedAt } }"


def read_item_check_run(item_id: str, execute=None) -> dict[str, Any] | None:
    """The stored check of one saved version (counts, findings, lane status), or None if it has none yet."""
    if execute is None:
        from .graphql_http import execute_graphql

        execute = execute_graphql
    from .editorial_checks import _awsjson_document

    run = (execute(GET_CHECK_RUN, {"id": item_id}) or {}).get("getEditorialCheckRun")
    if not run:
        return None
    return {**run, "findings": _awsjson_document(run.get("findings")) or [], "lanes": _awsjson_document(run.get("lanes"))}


def check_saved_version_best_effort(item_id: str, execute=None) -> dict[str, Any]:
    """Check a version that was just saved. Never raises: the save stands, and the next update checks again."""
    try:
        return request_item_check(item_id, execute)
    except Exception as error:
        LOGGER.warning("Editorial check of saved version %s failed: %s", item_id, str(error)[:200])
        return {"itemId": item_id, "notChecked": str(error)[:200]}


def check_summary_line(result: dict[str, Any]) -> str:
    from .editorial_checks import lanes_not_run

    if result.get("skipped") and result.get("skipped") != "unchanged":
        return f"editorial\tcheck\t{result.get('itemId')}\tskipped\t{result['skipped']}"
    counts = f"{result.get('violations', 0)} violations\t{result.get('reviews', 0)} for review"
    if result.get("reused"):
        # Said first, so a reused 0 is never taken for a fresh pass: nothing was checked just now.
        origin = f"reused: not checked again, same text and policies as the check of {result.get('checkedAt') or 'an earlier time'}"
        line = f"editorial\tcheck\t{result.get('itemId')}\t{counts}\t{origin}"
    else:
        line = f"editorial\tcheck\t{result.get('itemId')}\t{counts}\tchecked now"
    notes = lanes_not_run(result.get("lanes"))
    return line + "".join(f"\t{note}" for note in notes)


def check_after_save(item_id: str, execute=None) -> None:
    """Every save path checks the new version; a failed check never undoes the save."""
    try:
        print(check_summary_line(request_item_check(item_id, execute)))
    except Exception as error:
        print(f"editorial\tcheck\t{item_id}\tnot checked\t{str(error)[:200]} (run: papyrus guidelines versions check --item {item_id})")


def format_findings(findings: list[dict[str, Any]]) -> list[str]:
    """One block per finding: violations first, then those for review, then anything else. Each carries what an editor acts on."""
    order = {"violation": 0, "review": 1}
    lines: list[str] = []
    for finding in sorted(findings, key=lambda f: order.get(f.get("status"), 2)):
        probability = finding.get("probability")
        score = "" if probability is None else f"\tp={probability}"
        lines.append(f"{finding.get('status')}\t{finding.get('severity')}\t{finding.get('policyId')}{score}\t{finding.get('id')}")
        lines.append(f"  {finding.get('message')}")
        excerpt = finding.get("excerpt")
        lines.append(f"  excerpt: {excerpt!r}" if excerpt else "  excerpt: (none: the whole story)")
    return lines


def sync_checklist_of_version(item_id: str, client=None) -> None:
    """A finished check is evidence for the Story's copy-edit step: bring its checklist up to date once. Never fails the check."""
    try:
        from .story_checklist import sync_quietly

        if client is None:
            from .graphql_authoring import create_authoring_client

            client, _ = create_authoring_client()
        item = client.get_record("Item", item_id)
        if item is not None:
            sync_quietly(client, item.get("lineageId") or item_id)
    except Exception as error:  # noqa: BLE001
        import sys

        print(f"checklist\tnot updated\t{type(error).__name__}: {str(error)[:160]}", file=sys.stderr)


def version_check(item_id: str, execute=None, client=None) -> dict[str, Any]:
    """Check one saved version, store the result with it and read it back: ``{summary, findings}``. A finished check brings the Story's checklist up to date."""
    summary = request_item_check(item_id, execute)
    run = read_item_check_run(item_id, execute) or {}
    sync_checklist_of_version(item_id, client)
    return {"summary": summary, "summaryLine": check_summary_line(summary), "findings": run.get("findings") or []}


def unchecked_draft_versions(items: list[dict[str, Any]], runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Unpublished draft versions with no stored check, or whose text changed since their check."""
    checked = {run["id"]: run.get("contentHash") for run in runs}
    return [
        item for item in items
        if item.get("type") in CHECKED_ITEM_TYPES
        and item.get("versionState") in ("draft", "current")
        and item.get("status") != "published"
        and (item["id"] not in checked or checked[item["id"]] != item.get("contentHash"))
    ]


def editorial_check_drafts(flags: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="papyrus guidelines check-unchecked-drafts", description="Check every unpublished draft version that has no stored check yet.")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(flags)
    from .graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    check_unchecked_drafts(client, limit=args.limit, dry_run=args.dry_run)


def check_unchecked_drafts(client, *, limit: int = 0, dry_run: bool = False) -> None:
    """Check every unpublished draft version with no stored check (or a stale one), through the given client."""
    runs = GraphQLEditorialStore()._list(LIST_CHECK_RUNS, "listEditorialCheckRuns")
    pending = unchecked_draft_versions(client.list_records("Item"), runs)
    if limit:
        pending = pending[:limit]
    print(f"editorial\tcheck-drafts\t{len(pending)} versions to check\t{'dry run' if dry_run else 'checking'}")
    if dry_run:
        for item in pending:
            print(f"editorial\tcheck-drafts\t{item['id']}\t{item.get('section')}\t{item.get('title')}")
        return
    for item in pending:
        check_after_save(item["id"])


# --- guidelines operator commands (legacy-routes slice): the five policy commands, each one command of its own ---
def editorial_policies_list(flags: list[str]) -> None:
    editorial_policies(["list", *flags])


def editorial_policies_import_starter(flags: list[str]) -> None:
    editorial_policies(["import-starter", *flags])


def editorial_policies_ensure_defaults(flags: list[str]) -> None:
    editorial_policies(["ensure-defaults", *flags])


def editorial_policies_add(flags: list[str]) -> None:
    editorial_policies(["add", *flags])


def editorial_policies_export(flags: list[str]) -> None:
    editorial_policies(["export", *flags])
# --- end guidelines operator commands ---
