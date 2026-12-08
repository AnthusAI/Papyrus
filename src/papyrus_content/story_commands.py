"""`papyrus stories ...`: the commands agents and operators use to record reporting work on a story."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from .console_links import story_links
from .audience_lenses import lens_lines, lens_payload
from .graphql_authoring import create_authoring_client
from .newsroom_process import assess, next_lines, print_reminder, step_lines, story_facts
from .options import normalize_positive_integer, normalize_string, parse_boolean_option, parse_options, parse_repeated_option, resolve_mutation_apply
from .story_reporting import (
    STAGE_MOVES_KEY,
    STORY_MESSAGE_KINDS,
    advance_stage,
    published_story_version,
    append_story_message,
    move_story_stage,
    current_story_version,
    repair_story_versions,
    save_story_version,
    story_messages,
    utc_now_iso,
    story_references,
    story_versions,
)


def _required_option(options: dict, name: str) -> str:
    value = normalize_string(options.get(name))
    if not value:
        raise ValueError(f"--{name} is required.")
    return value


def _text_from_option_or_file(options: dict, text_name: str, file_name: str) -> str | None:
    text = options.get(text_name)
    if isinstance(text, str):
        return text
    path = normalize_string(options.get(file_name))
    return Path(path).read_text(encoding="utf-8") if path else None


def _version_author(options: dict, apply: bool, client) -> str:
    """Who a saved version names: the signed-in person (the session's label), or --author-label on the IAM lane, where it is required."""
    from .operator_errors import OperatorError
    from .user_auth_mode import user_auth_requested

    label = normalize_string(options.get("author-label"))
    if not user_auth_requested():
        if not label:
            raise ValueError("--author-label is required on the IAM lane, where there is no sign-in to name the author.")
        return label
    if not apply:
        return label or "the signed-in person"
    if label:
        print("stories\tsave-version\twarning\t--author-label is ignored: the version records the person who signed in.", file=sys.stderr)
    from .cli_user_auth import signed_in_label

    author = signed_in_label(client.endpoint)
    if not author:
        raise OperatorError("The version was not saved: the signed-in session names no one. Run `papyrus whoami` to check it.")
    return author


def _site_requires_dark_figures(client) -> bool:
    """The site's ``requireDarkFigures`` setting (kept with its design system). Read only when a figure has no dark picture and nothing overrides it."""
    from .figures.records import site_requires_dark_figures

    try:
        return site_requires_dark_figures(client)
    except Exception as error:  # noqa: BLE001 - say why instead of saving a light-only figure on a guess
        raise ValueError(
            f"Could not read the site's requireDarkFigures setting ({error}). Set PAPYRUS_REQUIRE_DARK_FIGURES=1 to refuse light-only figures or "
            "PAPYRUS_REQUIRE_DARK_FIGURES=0 to allow them, and run the command again."
        ) from error


def save_version(client, lineage_id: str, *, expected: str, body: str, reason: str, images: str | None = None, front_matter: str | None = None,
                 advance: bool = False, stage: str | None = None, author: str = "papyrus-cli") -> dict:
    """``papyrus stories save-revision-from-files``: save the next version of a Story from a body file and a folder of pictures. Returns what was saved.

    ``expected`` is the id of the current version the caller read; a Story that has changed since is refused (``StaleRevision``) before anything is stored. The check
    is made here, ahead of the save, because this path has no DynamoDB access of its own (a signed-in CLI cannot run the conditional transaction the hosted
    ``save-revision`` uses), so it is not atomic against a save that lands in the same moment.

    A figure (a picture with a ``<name>.figure.json`` beside it, written by ``papyrus figures render``) saved with no dark picture is a ``figure-light-only``
    warning in the answer; the site's ``requireDarkFigures`` setting (``papyrus figures show-design-system``) or PAPYRUS_REQUIRE_DARK_FIGURES=1 refuses it instead, before anything is
    written. PAPYRUS_REQUIRE_DARK_FIGURES=0 saves a light-only figure even where the site refuses it.

    ``images`` is a folder: every local picture the body uses (``::image{src=...}`` and ``![](...)`` whose path resolves under it), plus a matching
    ``<name>.dark.<ext>`` or ``srcDark`` file, is uploaded as the newsroom editor's "Insert image" would (the same MediaAsset rows and S3 objects,
    ``media/assets/<slug>/<file>``), and the body is saved with ``src`` (and ``srcDark``) rewritten to the stored paths. Files over 10 MB, of a type other than
    PNG/JPEG/GIF/WebP/AVIF/SVG, or whose dark version has a different aspect ratio (over 0.5%) are refused by name before anything is written. Running it again
    is safe: a file whose content is already stored for the Story keeps its exact path; a name that holds different content gets -2, -3 (never overwritten).
    MediaAsset rows are keyed by Story VERSION (media-<version id>-<hash of srcPath>), so each saved version has its own rows pointing at the same S3 objects.
    A save without ``images`` carries forward, from the earlier versions, every stored picture the new body and front matter name. The stored path does not move:
    publishing, a new slug and a later section change never rewrite media keys or body references.

    The answer also carries the version's measurements and how much it changed from the version it replaces (``stories measure``'s numbers; guidance from Humanus,
    never a limit), which are stored with the version (metadata.measurements). The version's language (its saved row) is required."""
    from .mcp_tools import InvalidArgument, StaleRevision

    latest = current_story_version(client, lineage_id)
    if latest["id"] != expected:
        raise StaleRevision("The Story changed. Read it again and retry with the new version-id.")
    if front_matter is None:
        metadata = latest.get("metadata")
        front_matter = (json.loads(metadata) if isinstance(metadata, str) and metadata else {}).get("frontMatterYaml")
    next_number = int(latest.get("versionNumber") or 1) + 1
    image_plan, warnings = None, []
    if images:
        from .story_images import REQUIRE_DARK_FIGURES_VARIABLE, dark_figures_required, existing_assets, light_only_figure_error, plan_story_images

        stored = [row for version in story_versions(client, lineage_id) for row in client.list_by_index("mediaAssetsByItemAndSortKey", version["id"])]
        image_plan = plan_story_images(body, Path(images), slug=latest["slug"], existing=existing_assets(stored), front_matter=front_matter)
        body = image_plan.body
        if image_plan.light_only_figures:
            refuse, why = dark_figures_required(False, os.environ.get(REQUIRE_DARK_FIGURES_VARIABLE), lambda: _site_requires_dark_figures(client))
            if refuse:
                raise ValueError(light_only_figure_error(image_plan, why))
            warnings.append("figure-light-only: a figure was saved with no dark picture.")
        if image_plan.front_matter is not None:
            front_matter = image_plan.front_matter
    from .item_language import item_language
    from .story_measure import story_measurements

    measurements = story_measurements(body, front_matter, item_language(latest), latest.get("bodyMarkus") or "", int(latest.get("versionNumber") or 1))
    if advance and stage:
        raise InvalidArgument("Pass stage or advance, not both.")
    target_stage = advance_stage(latest.get("stage")) if advance else stage
    uploaded: list[str] = []
    if image_plan is not None and image_plan.images:
        from .story_images import open_media_store, upload_planned_images

        store = open_media_store(None, None)
        uploaded = [f"{outcome}: {image.storage_path}" for image, outcome in upload_planned_images(image_plan, store)]
    record = save_story_version(
        client, lineage_id, front_matter_yaml=front_matter, body_markus=body, actor=author, change_reason=reason, stage=target_stage,
        media_rows=image_plan.media_rows if image_plan is not None else None, measurements=measurements,
    )
    if target_stage and target_stage != (latest.get("stage") or "idea"):
        from .story_triggers import deliver_from_environment

        deliver_from_environment(client, lineage_id)
    from .editorial_commands import check_saved_version_best_effort
    from .story_next_commands import follow_up

    return {"lineageId": lineage_id, "versionId": record["id"], "versionNumber": next_number, "stage": target_stage or latest.get("stage"), "images": uploaded,
            "measurements": measurements, "check": check_saved_version_best_effort(record["id"]), "warnings": warnings, **follow_up(client, lineage_id)}


def stories_measure(flags: list[str]) -> None:
    """papyrus stories measure [--story <lineage>] [--body-file <file>] [--front-matter-file <file>] [--language <tag>] [--json]

    Plain measurements of a story's text, computed by Humanus (Papyrus counts nothing itself): size (words, or characters in Simplified Chinese; reading
    time), structure (sections, longest paragraph and sentence, the headline, dek and blurb), sourcing (links and citations per 500 units, the share of
    paragraphs with none) and the change from another version (units added, removed and rewritten, the share changed). Read only, and guidance only:
    no limit is applied and nothing is refused.

    --story alone measures the story's current saved version and its change from the version before it. --body-file measures a draft before it is
    saved (with --story, its change from the story's current version, its headline, dek and blurb and its language from the story unless
    --front-matter-file and --language say otherwise). A draft with no --story needs --language, because text is never read as a guessed language.
    """
    options = parse_options(flags)
    story = normalize_string(options.get("story"))
    body = _text_from_option_or_file(options, "body", "body-file")
    front_matter = _text_from_option_or_file(options, "front-matter", "front-matter-file")
    language = normalize_string(options.get("language"))
    if not story and body is None:
        raise ValueError("Give --story (a saved story) or --body-file (a draft).")
    if not story and not language:
        raise ValueError("--language is required for a draft with no --story (a BCP 47 tag such as en, es-419 or zh-Hans).")
    from .item_language import item_language
    from .story_measure import measurement_rows, story_measurements

    previous_body = previous_number = None
    label = "draft"
    if story:
        client, _ = create_authoring_client()
        versions = story_versions(client, story)
        latest = current_story_version(client, story)
        language = language or item_language(latest)
        if body is None:
            earlier = [row for row in versions if int(row.get("versionNumber") or 0) < int(latest.get("versionNumber") or 0)]
            previous = earlier[0] if earlier else None
            body = latest.get("bodyMarkus") or ""
            label = f"version {latest.get('versionNumber')}"
        else:
            previous, label = latest, f"draft of {story}"
        if front_matter is None:
            metadata = latest.get("metadata")
            front_matter = (json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})).get("frontMatterYaml")
        if previous is not None:
            previous_body, previous_number = previous.get("bodyMarkus") or "", int(previous.get("versionNumber") or 1)
        label = f"{story}\t{label}"
    else:
        label = f"draft\t{language}"
    measurements = story_measurements(body, front_matter, language, previous_body, previous_number)
    if options.get("json"):
        print(json.dumps({"ok": True, "story": story, **measurements}, indent=2, ensure_ascii=False))
        return
    for line in measurement_rows("stories", "measure", label, measurements):
        print(line)


def stories_pull(flags: list[str]) -> None:
    """papyrus stories pull --story <lineage> --body-file <file> --front-matter-file <file> [--version <N>] [--json]

    Read only: writes the two local files and nothing to the Story. They hold the stored text of the current version (the one `stories show` calls
    current), or with --version N of that exact immutable version, exactly as `stories save-revision --body-file --front-matter-file` takes them back.
    A picture path in the body or front matter is the stored path, which a save without --images keeps. Saving the pulled files unchanged still
    makes a new version, whose text equals the one pulled: save-version never skips a save. A Story with no stored front matter gets an empty file.
    An unknown story or version is an error and no file is written."""
    options = parse_options(flags)
    lineage_id = _required_option(options, "story")
    body_file = _required_option(options, "body-file")
    front_matter_file = _required_option(options, "front-matter-file")
    client, _ = create_authoring_client()
    wanted = normalize_string(options.get("version"))
    if wanted:
        if not wanted.isdigit() or int(wanted) < 1:
            raise ValueError(f"--version must be a version number such as 2, not {wanted!r}.")
        versions = story_versions(client, lineage_id)
        if not versions:
            raise ValueError(f"No story found for lineage {lineage_id}.")
        record = next((row for row in versions if int(row.get("versionNumber") or 0) == int(wanted)), None)
        if record is None:
            have = ", ".join(str(row.get("versionNumber")) for row in versions)
            raise ValueError(f"Story {lineage_id} has no version {wanted} (it has {have}). `papyrus stories list-versions {lineage_id}` lists them.")
    else:
        record = current_story_version(client, lineage_id)
    metadata = record.get("metadata")
    front_matter = (json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})).get("frontMatterYaml") or ""
    body = record.get("bodyMarkus") or ""
    for path, text in ((body_file, body), (front_matter_file, front_matter)):
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    if options.get("json"):
        print(json.dumps({"ok": True, "story": lineage_id, "version": record.get("versionNumber"), "id": record["id"], "state": record.get("versionState"),
                          "bodyFile": body_file, "frontMatterFile": front_matter_file}, indent=2))
        return
    print(f"stories\tpull\t{lineage_id}\tversion {record.get('versionNumber')}\t{record['id']}\t{record.get('versionState')}\tbody {body_file}\tfront matter {front_matter_file}")


def stories_repair_versions(flags: list[str]) -> None:
    """papyrus stories repair-versions --story <lineage> [--dry-run]

    Renumbers the lineage's records 1..n by creation order, chains previousVersionId, and leaves exactly one record
    current (the live one if published, else the newest). Content is not changed. Dry run unless applied."""
    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "stories repair-versions")
    lineage_id = _required_option(options, "story")
    client, _ = create_authoring_client()
    updates = repair_story_versions(client, lineage_id, apply=apply)
    for update in updates:
        print("\t".join(["stories", "repair-versions", str(update["id"]), json.dumps({k: v for k, v in update.items() if k != "id"})]))
    print(f"stories\trepair-versions\t{lineage_id}\t{len(updates)} record(s) {'updated' if apply else 'would change (dry run)'}")


def stories_head_index(flags: list[str]) -> None:
    """papyrus stories head-index [--apply] [--dry-run] [--stage <stage> ...] [--rate <writes per second>]

    Fills in, and checks, the head stage key on the site's story rows (docs/plans/story-head-stage-index.md): only the head row of each story
    carries headStageKey, so the head stage index holds one row per story. Reads the old stage index once, stage by stage, picks each story's head
    (the row marked current, else the one not superseded; the newest when a muddled story has several), sets the key on the head where it is
    missing or wrong and removes it from any other row that is not superseded. A superseded row is never written. Only rows that differ are
    written, each with its own updatedAt (no card jumps to the top of its column), at most --rate a second (default 5).

    A DRY RUN unless --apply: it prints one line per row it would change, the muddled stories to fix with `stories repair-versions`, and a summary
    (stories, heads to set, keys to remove, already right, muddled, no head, superseded with key). A dry run that reports 0 heads to set and 0 keys
    to remove is the health check. Run it again after --apply: it writes nothing. On a site whose data API has no headStageKey yet the dry run
    counts every head as needing it and --apply refuses (it needs the deploy that adds the head stage index)."""
    from .story_head_index import DEFAULT_RATE, run_head_index

    options = parse_options(flags)
    apply = parse_boolean_option(options.get("apply"), default=False, label="--apply")
    if apply and parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run"):
        raise ValueError("Pass --apply or --dry-run, not both.")
    rate = float(options.get("rate") or DEFAULT_RATE)
    if rate <= 0 or rate > 25:
        raise ValueError("--rate must be more than 0 and at most 25 writes a second.")
    stages = tuple(parse_repeated_option(flags, "stage")) or None
    client, _ = create_authoring_client()
    run_head_index(client, apply=apply, stages=stages, rate=rate)


def stories_languages(flags: list[str]) -> None:
    """papyrus stories languages [--dry-run] [--rate <writes per second>]

    Writes the language and the language group on every Item row written before those fields existed (src/papyrus_content/item_language.py,
    docs/plans/multilingual-publishing.md): each such row is a primary-language row, so it gets the site's primary language (its editorial check
    settings' languages.primary) and its own lineage as its language group. Reads the version-state index once, state by state (no table scan),
    writes only rows that lack a field, each with its own updatedAt, at most --rate a second (default 5), and never changes a language a row has.

    Writes by default; --dry-run prints one line per row it would write and a summary (rows read, rows to write, already right). A run that reports
    0 rows to write is the health check; a second run writes nothing."""
    from .item_language_backfill import DEFAULT_RATE, run_languages

    options = parse_options(flags)
    dry_run = parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
    rate = float(options.get("rate") or DEFAULT_RATE)
    if rate <= 0 or rate > 25:
        raise ValueError("--rate must be more than 0 and at most 25 writes a second.")
    client, _ = create_authoring_client()
    run_languages(client, primary=client.primary_language(), dry_run=dry_run, rate=rate)


def stories_decks(flags: list[str]) -> None:
    """papyrus stories decks [--dry-run] [--rate <writes per second>]

    Brings the `deck` column of every Item and published row to the dek its own front matter holds (`dek`, else `deck`, `standfirst`, `description`:
    src/papyrus_content/item_front_matter.py). Rows saved before the column was derived from `dek` can serve an older dek. Reads the version-state index
    once (no table scan) and each published row by its id, writes only the derived `deck` of rows that differ (never front matter), each with its own
    updatedAt, at most --rate a second (default 5). A row with no front matter is left alone.

    Writes by default; --dry-run prints one line per row it would write and a summary (rows read, rows to write, already right). A second run writes nothing."""
    from .item_deck_backfill import DEFAULT_RATE, run_decks

    options = parse_options(flags)
    dry_run = parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
    rate = float(options.get("rate") or DEFAULT_RATE)
    if rate <= 0 or rate > 25:
        raise ValueError("--rate must be more than 0 and at most 25 writes a second.")
    client, _ = create_authoring_client()
    run_decks(client, dry_run=dry_run, rate=rate)


def stories_backfill_published_dates(flags: list[str]) -> None:
    """papyrus stories backfill-published-dates [--apply] [--rate <writes per second>]

    Gives every published Story the dates it now means (docs/site-hosting.md, "Published and updated dates"): `publishedAt` = the Story's first publication and
    `versionPublishedAt` / `versionPublishedBy` = when and by whom the served version went live, derived only from what its versions recorded. A Story whose first
    publication cannot be derived (a version was taken down, or no version recorded a publish) is printed as an `unclear` line for a person to decide and its
    `publishedAt` is left alone. A DRY RUN unless --apply: it prints one `set` line per row it would change, the `unclear` lines, and a summary (stories, rows to write,
    already right, unclear). --apply writes only rows that differ, keeps each row's own updatedAt, and writes at most --rate a second (default 5); a second run
    writes nothing. It needs the deploy that adds the two fields to Item and PublishedItem."""
    from .story_published_dates import DEFAULT_RATE, run_backfill_published_dates

    options = parse_options(flags)
    apply = parse_boolean_option(options.get("apply"), default=False, label="--apply")
    if apply and parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run"):
        raise ValueError("Pass --apply or --dry-run, not both.")
    client, _ = create_authoring_client()
    run_backfill_published_dates(client, apply=apply, rate=float(options.get("rate") or DEFAULT_RATE))


def stories_repair_image_paths(flags: list[str]) -> None:
    """papyrus stories repair-image-paths --story <lineage> [--write] [--bucket <bucket>] [--identity-pool-id <id>]

    Brings the pictures of a story saved with `save-version --images` before the one-key rule (a tenant site stored them at
    media/<tenant>/assets/<slug>/<file>) to media/assets/<slug>/<file>, the key the renditions are made and looked up under.
    Objects are copied inside the bucket, not uploaded again (a row whose object is already at media/<srcPath> is only re-pointed), and the story's
    MediaAsset and PublishedMediaAsset rows are pointed at the new keys; objects are never deleted. Dry run unless --write is given (the usual --dry-run default does not apply: this command only plans until told).
    Writing to the bucket needs the same access `save-version --images` does (the editor's temporary credentials when signed in).
    The copies make the bucket announce new objects, which is what makes the renditions; `papyrus system pages create-renditions --source
    assets/<slug>/<file>` asks for them again."""
    from .story_image_repair import apply_image_path_repair, plan_image_path_repair, plan_lines, story_media_rows, story_published_media_rows
    from .story_images import open_media_store

    options = parse_options(flags)
    if options.get("apply") is not None or options.get("dry-run") is not None:
        raise ValueError("stories repair-image-paths plans by default and writes only with --write; --apply and --dry-run are not used.")
    write = parse_boolean_option(options.get("write"), default=False, label="--write")
    lineage_id = _required_option(options, "story")
    client, _ = create_authoring_client()
    store = None
    try:
        store = open_media_store(normalize_string(options.get("bucket")), normalize_string(options.get("identity-pool-id")))
    except Exception as error:   # a plan can still be printed without the bucket; --write cannot
        if write:
            raise
        print(f"stories\trepair-image-paths\t{lineage_id}\tnote\tthe bucket was not checked: {error}")
    plan = plan_image_path_repair(
        story_media_rows(client, lineage_id), story_published_media_rows(client, lineage_id), exists=store.exists if store else None
    )
    for line in plan_lines(lineage_id, plan):
        print(line)
    if not plan.needed:
        print(f"stories\trepair-image-paths\t{lineage_id}\tnothing to repair\t{plan.already_canonical} picture row(s) already at media/<srcPath>")
        return
    if not write:
        copies = len(plan.copies) - len(plan.repoint_only)
        print(f"stories\trepair-image-paths\t{lineage_id}\tdry run\t{copies} object(s) to copy, {len(plan.row_updates)} media row(s) and {len(plan.published_row_updates)} published media row(s) to update; pass --write to do it")
        return
    results = apply_image_path_repair(client, store, plan)
    for kind, subject, outcome in results:
        print(f"stories\trepair-image-paths\t{lineage_id}\t{kind}-{outcome}\t{subject}")
    if any(outcome in ("source-missing", "left-alone") for _kind, _subject, outcome in results):
        raise SystemExit(1)


def _one_line(error: BaseException) -> str:
    lines = [line.strip() for line in str(error).splitlines() if line.strip()]
    return lines[0] if lines else error.__class__.__name__


def stories_note(flags: list[str]) -> None:
    """papyrus stories note --story <lineage> --body <text>|--body-file <file> [--summary <text>] [--kind note|research_packet|reporting_context_packet|draft_note|editor_note] [--reference <reference lineage>] [--version <n>] [--author-label <name>]

    A person's note. Signed in, the newsroom stamps the author from your sign-in (``postMessage``); --author-label is ignored there.
    An AI agent never uses this: it records its work with `stories agent-note`. On the IAM lane (an operator's AWS credentials) --author-label
    is required and the message is written as a system message from an operator, not as a person."""
    from .operator_errors import GraphQLRequestError, OperatorError
    from .user_auth_mode import user_auth_requested

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "stories note")
    lineage_id = _required_option(options, "story")
    body = _text_from_option_or_file(options, "body", "body-file")
    if not body:
        raise ValueError("--body (or --body-file) is required.")
    kind = normalize_string(options.get("kind")) or "note"
    if kind not in STORY_MESSAGE_KINDS:
        raise ValueError(f"--kind must be one of {', '.join(STORY_MESSAGE_KINDS)}.")
    as_person = user_auth_requested()
    label = normalize_string(options.get("author-label"))
    if not as_person and not label:
        raise ValueError("--author-label is required on the IAM lane, where there is no sign-in to name the author.")
    summary = normalize_string(options.get("summary")) or body.strip().splitlines()[0][:140]
    version = normalize_string(options.get("version"))
    if not apply:
        print(f"stories\tnote\t{lineage_id}\t{kind}\tdry run")
        return
    if as_person and label:
        print("stories\tnote\twarning\t--author-label is ignored: the newsroom names the author from your sign-in.", file=sys.stderr)
    client, _ = create_authoring_client()
    try:
        message = append_story_message(
            client, lineage_id, body=body, summary=summary, author_label=None if as_person else label, message_kind=kind,
            reference_lineage_id=normalize_string(options.get("reference")), version_number=int(version) if version else None, as_person=as_person,
        )
    except GraphQLRequestError as error:
        raise OperatorError(f"The note was not saved: {_one_line(error)}") from error
    print(f"stories\tnote\t{lineage_id}\t{kind}\twrite")
    print(f"stories\tnote\tposted\t{message['id']}\t#{message['sequenceNumber']}")
    if message.get("threadWarning"):
        print(f"stories\tnote\twarning\tThe note is saved, but the conversation's summary line was not updated: {message['threadWarning']}", file=sys.stderr)


ADD_STORY_AGENT_NOTE_MUTATION = "mutation AddStoryAgentNote($input: AWSJSON!) { addStoryAgentNote(input: $input) }"


def stories_agent_note(flags: list[str]) -> None:
    """papyrus stories agent-note --story <lineage> --agent <name> --body <text>|--body-file <file> [--summary <text>] [--reference <reference lineage>] [--version <n>]

    An AI agent's note on a Story. It is kept as an attachment owned by the Story and shown labelled as AI; it is never a Message (Messages
    come only from people). The newsroom records who ran the agent from the sign-in; --agent is only a label. IAM lane: an operator's credentials."""
    from .operator_errors import GraphQLRequestError, OperatorError
    from .story_agent_notes import clean_agent_name, save_agent_note
    from .user_auth_mode import user_auth_requested

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "stories agent-note")
    lineage_id = _required_option(options, "story")
    agent = clean_agent_name(_required_option(options, "agent"))
    body = _text_from_option_or_file(options, "body", "body-file")
    if not body or not body.strip():
        raise ValueError("--body (or --body-file) is required.")
    summary = normalize_string(options.get("summary"))
    reference = normalize_string(options.get("reference"))
    version = normalize_string(options.get("version"))
    if not apply:
        print(f"stories\tagent-note\t{lineage_id}\t{agent}\tdry run")
        return
    client, _ = create_authoring_client()
    try:
        if user_auth_requested():
            payload = {"lineageId": lineage_id, "agent": agent, "body": body, "summary": summary, "referenceLineageId": reference, "versionNumber": int(version) if version else None}
            answer = client.graphql(ADD_STORY_AGENT_NOTE_MUTATION, {"input": json.dumps({key: value for key, value in payload.items() if value is not None})}).get("addStoryAgentNote")
            result = json.loads(answer) if isinstance(answer, str) else (answer or {})
            if result.get("ok") is not True:
                raise OperatorError("The agent note was not saved: " + "; ".join(str(entry.get("message") or entry) for entry in result.get("errors") or []) if result.get("errors") else "The agent note was not saved.")
        else:
            result = save_agent_note(client, lineage_id, agent=agent, body=body, summary=summary, reference_lineage_id=reference, version_number=int(version) if version else None, by_kind="operator")
    except GraphQLRequestError as error:
        raise OperatorError(f"The agent note was not saved: {_one_line(error)}") from error
    except ValueError as error:
        raise OperatorError(f"The agent note was not saved: {_one_line(error)}") from error
    print(f"stories\tagent-note\t{lineage_id}\t{agent}\twrite")
    print(f"stories\tagent-note\tsaved\t{result['attachmentId']}")


def operator_story_show(client, lineage_id: str, bucket: str | None = None) -> dict:
    from datetime import datetime, timezone

    from .console_links import console_row_lines
    from .pod_claims import claim_lines
    from .projection.standard.config import DEFAULT_STORY_BUCKET
    from .quality_ranking import utc_today
    from .story_agent_notes import story_agent_notes
    from .story_links import related_references, related_stories, unofficial_item_relations
    from .story_schedule import BLOCKED, BLOCKED_MESSAGE, OVERDUE, effective_state, scheduled_versions
    from .story_signals import signals

    versions = story_versions(client, lineage_id)
    latest = current_story_version(client, lineage_id) if versions else {}
    metadata = latest.get("metadata")
    metadata = json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})
    result = {"lineageId": lineage_id, "title": latest.get("headline") or latest.get("title"), "type": latest.get("type"), "stage": latest.get("stage"),
              "currentVersion": latest.get("versionNumber"), "versionCount": len(versions), "hasVersions": bool(versions),
              "consoleRows": [], "signals": None, "suggestion": None, "claims": [], "schedule": [], "moves": list(metadata.get(STAGE_MOVES_KEY) or []),
              "references": story_references(client, lineage_id), "related": [], "relatedReferences": [], "unofficialRelations": [],
              "messages": story_messages(client, lineage_id), "agentNotes": []}
    if not versions:
        return result
    result["consoleRows"] = console_row_lines("stories", "show", lambda base: story_links(base, lineage_id, latest["id"], f"editor page of the current version (version {latest.get('versionNumber')})"))
    result["signals"] = signals(latest, bucket or DEFAULT_STORY_BUCKET, utc_today())
    result["suggestion"] = _pending_suggestion(client, latest)
    result["claims"] = list(claim_lines(latest))
    for row in scheduled_versions(client, lineage_id):
        state = effective_state(row, datetime.now(timezone.utc))
        note = BLOCKED_MESSAGE if state == BLOCKED else ("overdue: publish it now or schedule it again" if state == OVERDUE else "")
        result["schedule"].append({"state": state, "versionNumber": row.get("versionNumber"), "scheduledPublishAt": row.get("scheduledPublishAt"), "scheduledBy": row.get("scheduledBy"), "note": note})
    result["related"] = related_stories(client, lineage_id)
    result["relatedReferences"] = related_references(client, lineage_id)
    result["unofficialRelations"] = unofficial_item_relations(client, lineage_id)
    result["agentNotes"] = story_agent_notes(client, lineage_id)
    return result


def _pending_suggestion(client, latest: dict) -> dict | None:
    """The rating agent's suggested stars waiting beside the rating (``starSuggestion`` on the working record), or None. Read by its own query, so a backend
    deployed before the suggestion fields still shows the rest of the Story."""
    from .rating_suggestions import pending_suggestion, read_suggestion_row

    try:
        row = read_suggestion_row(client, latest["id"])
    except Exception:  # noqa: BLE001 - an older backend without the fields, or a fake without the query: the Story shows without a suggestion line
        return None
    return pending_suggestion(row)


def story_show_rows(result: dict) -> list[str]:
    lineage_id = result["lineageId"]
    rows = ["\t".join(["stories", "show", lineage_id, str(result["title"]), f"stage {result['stage']}", f"current version {result['currentVersion']} of {result['versionCount']}"])]
    rows += result["consoleRows"]
    signal = result["signals"]
    if signal:
        rows.append("\t".join(["stories", "show", "signals", f"type {signal['type']}", f"section {signal['section']}", f"bucket {signal['bucket']}",
                               f"stars {signal['stars']}", f"source {signal['source']}", f"votes {signal['votes']}", f"words {signal['words']}", f"published {signal['published']}"]))
        if signal["source"] == "editor":
            rows.append("\t".join(["stories", "show", "rating", f"ratedBy {signal['ratedBy']}", f"ratedAt {signal['ratedAt']}"]))
    suggestion = result.get("suggestion")
    if suggestion:
        stars = "five-star candidate" if suggestion["candidate"] else f"{suggestion['stars']} stars"
        rows.append("\t".join(["stories", "show", "suggestion", f"suggested {stars}", f"by {suggestion['by']}", f"at {suggestion['at']}", f"run {suggestion['run'] or '-'}",
                                f"confirm with: papyrus stories confirm-rating {result['lineageId']}"]))
    rows += ["\t".join(["stories", "show", "claim", line]) for line in result["claims"]]
    for row in result["schedule"]:
        rows.append("\t".join(["stories", "show", "schedule", row["state"], f"version {row['versionNumber']}", f"publish at {row['scheduledPublishAt']} (UTC)", f"by {row['scheduledBy']}", row["note"]]))
    for move in result["moves"]:
        rows.append("\t".join(["stories", "show", "moved", str(move.get("at") or ""), f"{move.get('from')} -> {move.get('to')}", str(move.get("by") or ""), str(move.get("reason") or "")]))
    for reference in result["references"]:
        rows.append(f"stories\tshow\treference\t{reference['referenceLineageId']}\t{reference['role']}\t{reference.get('citationKey') or ''}")
    for linked in result["related"]:
        rows.append("\t".join(["stories", "show", "related", linked["lineageId"], linked["title"], f"type {linked['type']}", f"stage {linked['stage']}", str(linked.get("note") or "")]))
    for linked in result["relatedReferences"]:
        rows.append("\t".join(["stories", "show", "see-also-reference", linked["referenceId"], linked["title"], f"host {linked['host']}", f"status {linked['status']}", str(linked.get("note") or "")]))
    for odd in result["unofficialRelations"]:
        rows.append("\t".join(["stories", "show", "unofficial-relation", odd["relationId"], odd["predicate"], odd["otherLineageId"], "seeded type" if odd["knownType"] else "unknown name",
                               "not shown as a Related story"]))
    for message in result["messages"]:
        summary = " ".join(str(message.get("summary") or message.get("content") or "").split())
        rows.append("\t".join(["stories", "show", "message", str(message.get("createdAt") or ""), f"{message.get('authorLabel') or message.get('role') or 'unknown'} ({message.get('messageKind') or 'message'})", summary]))
    for note in result["agentNotes"]:
        summary = " ".join(str(note.get("summary") or note.get("error") or "").split())
        rows.append("\t".join(["stories", "show", "agent-note", str(note.get("createdAt") or ""), f"AI agent {note.get('agent') or 'unknown'}", summary]))
    return rows


def operator_story_next(client, lineage_id: str) -> dict:
    from .newsroom_process import Procedure, resolve
    from .story_checklist import progress_text, read_steps, steps_for_display, summary_of

    facts = story_facts(client, lineage_id)
    raw = read_steps(client, lineage_id)
    assessment = resolve(assess(facts), raw, facts)
    procedure = Procedure.from_spec(facts.get("procedureSpec"))
    stored = steps_for_display(raw, lineage_id, procedure, current_version=int(facts["versionNumber"]))
    states = {row["key"]: row["state"] for row in assessment["steps"] if row["source"] == "checklist"}
    return {"ok": True, "story": lineage_id, **assessment, "lenses": lens_payload(states, lineage=lineage_id),
            "currentVersion": facts["versionNumber"], "checklist": stored,
            "progress": progress_text(summary_of(stored, procedure), len(assessment["stale"])) if stored else None}


def story_next_rows(result: dict) -> list[str]:
    from .newsroom_process import hint_lines, remaining_lines, status_lines, version_lines
    from .story_checklist import checklist_lines

    lineage_id = result["story"]
    states = {row["key"]: row["state"] for row in result["steps"] if row["source"] == "checklist"}
    return ([f"stories\tnext\t{lineage_id}\tstage {result['stage']}"] + status_lines(result) + step_lines(result) + version_lines(result) + hint_lines(result)
            + checklist_lines(result["checklist"], len(result["stale"])) + remaining_lines(result) + next_lines(result) + lens_lines(states, lineage=lineage_id))


def stories_checklist_backfill(flags: list[str]) -> None:
    """papyrus stories checklist-backfill [--dry-run] [--stage STAGE ...] [--page-size N]

    The one-time sweep that gives every existing Story a checklist, published ones included (docs/story-procedure.md). Steps are marked done where a
    record proves them (including the publish step of a published Story) and left open otherwise; the four review lenses start open. A Story that
    already has a full checklist is left alone, so running it again is safe. Paged by stage, newest first. With --dry-run nothing is written and the
    counts say what would be."""
    from .story_checklist import backfill

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "stories checklist-backfill")
    stages = tuple(parse_repeated_option(flags, "stage")) or None
    client, _ = create_authoring_client()
    from . import request_meter

    with request_meter.sweep("stories-checklist-backfill"):   # a declared sweep: every Story, one stage at a time, in pages
        counts = backfill(client, apply=apply, stages=stages, page_size=int(options.get("page-size") or 50))
    print(f"stories\tchecklist-backfill\t{'write' if apply else 'dry run'}\t" + "\t".join(f"{name} {value}" for name, value in counts.items()))

def stories_lens_check(flags: list[str]) -> None:
    """papyrus stories lens-check --story <lineage> [--lens people|agents|search|social] [--static <web directory>] [--no-network] [--json]

    Read only; it writes nothing. Runs the checks of the four review lenses that code can run on the Story's current version and prints each finding
    with its state (Looks fine, Needs a look, Problem, Could not check), plain words and where to look. Four problems must be fixed before a lens
    step can close as done: an image with no alt text, a third-party image with no credit, a video with no title or no credit and a Markdown copy that differs from the source.
    --static names the site's web directory (it holds projection.json; default PAPYRUS_SITE_STATIC_DIR); without it the checks that need the site's
    settings say they could not be checked (docs/four-lens-review.md). The social lens fetches the planned share picture (status, type, format, size);
    --no-network skips that fetch and the check reports the picture as not verified."""
    from .audience_lenses import LENS_VERSION, STATE_LABELS
    from .lens_evidence import blockers, load_site, not_run, run_checks, story_from_row, summarize
    from .story_reporting import current_story_version
    from .story_types import SITE_STATIC_DIRECTORY_ENV

    options = parse_options(flags)
    lineage_id = _required_option(options, "story")
    lens = normalize_string(options.get("lens"))
    static = normalize_string(options.get("static")) or os.environ.get(SITE_STATIC_DIRECTORY_ENV, "").strip() or None
    client, _ = create_authoring_client()
    story = story_from_row(current_story_version(client, lineage_id))
    site = load_site(static)
    from .share_image_check import fetch_over_http

    findings = run_checks(story, site, lens=lens, fetch_image=None if options.get("no-network") else fetch_over_http)
    counts, problems, skipped = summarize(findings), blockers(findings), not_run(lens)
    if options.get("json"):
        print(json.dumps({"ok": True, "story": lineage_id, "versionId": story.version_id, "versionNumber": story.version_number, "lensVersion": LENS_VERSION,
                          "siteSettingsRead": site is not None, "findings": findings, "counts": counts, "problems": [row["check"] for row in problems], "notRun": skipped}, indent=2))
        return
    print(f"stories\tlens-check\t{lineage_id}\tversion {story.version_number}\t{story.version_id}\tlens definition {LENS_VERSION}")
    labels = dict(STATE_LABELS)
    labels["not_applicable"] = "Not applicable"
    for row in findings:
        print("\t".join(["finding", row["step"], row["check"], labels[row["state"]], row["severity"] or "n/a", row["message"]]))
    for step, found in counts.items():
        print("\t".join(["summary", step, *(f"{label}: {found.get(state, 0)}" for state, label in STATE_LABELS)]))
    for row in problems:
        print("\t".join(["blocked", row["step"], row["check"], "fix this before the step can close as done", row["message"]]))
    print(f"notrun\t{len(skipped)} checks were not run (they need a model, the rest of the site or a person): " + ", ".join(row["check"] for row in skipped))


def _withdrawal_options(flags: list[str], label: str) -> tuple[dict, bool]:
    from .page_refresh.cli import _explicit

    options = parse_options(_explicit(flags))
    return options, resolve_mutation_apply(options, label)


def _run_withdrawal(flags: list[str], label: str, function) -> None:
    from .story_withdrawal import render_lines

    options, apply = _withdrawal_options(flags, label)
    lineage_id = _required_option(options, "story")
    allowed = normalize_string(options.get("force-paths"))
    if allowed and (not allowed.isdigit() or int(allowed) < 1):
        raise ValueError("--force-paths needs a whole number of paths you accept for this one call, for example --force-paths 40.")
    client, claims = create_authoring_client()
    actor = normalize_string(options.get("author-label")) or normalize_string((claims or {}).get("sub")) or "papyrus-cli"
    extra = {"reason": normalize_string(options.get("reason"))} if label == "stories withdraw" else {}
    result = function(
        client, lineage_id, actor=actor, dry_run=not apply, run=parse_boolean_option(options.get("run"), default=False, label="--run"),
        force_paths=int(allowed) if allowed else None, **extra,
    )
    for line in render_lines(result):
        print(line)
    if result["status"] == "refused":
        raise SystemExit(2)
    if result.get("ok") is False:
        raise SystemExit(1)


def stories_restore(flags: list[str]) -> None:
    """papyrus stories restore --story <lineage> [--author-label <name>] [--run] [--force-paths N] [--dry-run]

    Republishes the version `stories unpublish` took down, puts the stage back to published, clears the withdrawal record, projects the
    pages again and purges the same kind of exact plan. Refuses when nothing was withdrawn."""
    from .story_withdrawal import restore_story

    _run_withdrawal(flags, "stories restore", restore_story)


def _moved_forward(result: dict) -> bool:
    from .content_item_lifecycle import CONTENT_ITEM_STAGES

    ordered = [name for name in CONTENT_ITEM_STAGES if name not in ("held", "spiked")]
    return result["from"] in ordered and result["stage"] in ordered and ordered.index(result["stage"]) > ordered.index(result["from"])


def research_assignment_options(story: dict, lineage_id: str, direction: str, section: dict | None, *, actor: str, title: Any = None, kind: Any = None) -> dict:
    return {
        "title": normalize_string(title) or story.get("headline") or story.get("title"),
        "type": normalize_string(kind) or "research.multi",
        "content-item": lineage_id,
        "section": section["id"] if section else None,
        "instructions": direction.strip(),
        "direction": direction.strip(),
        "context-profile": "reporter",
        "actor-label": actor,
    }


RESEARCH_RUN_NOTE = ("The run searches the web, opens the sources it finds and reads as much of each as fits, then checks its claims against that text. "
                     "It cannot open pages behind a login or paywall; the packet lists them.")


def stories_assign_research(flags: list[str]) -> None:
    """papyrus stories assign-research --story <lineage> --direction TEXT|--direction-file FILE [--type research.multi] [--title TEXT] [--actor-label NAME] [--dry-run]

    An editor's research assignment on a Story: an Assignment working on the Story's lineage, in the Story's section, with the direction as its
    instructions. The run searches the web, opens the sources it finds and reads as much of each as fits the model's input; its packet says which it read. Its context profile is ``reporter`` (``papyrus assignments context-pack`` shows what the reporting agent is given). A Story at the
    idea stage moves to the assignment stage through the recorded stage move; a Story at any other stage stays where it is."""
    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "stories assign-research")
    lineage_id = _required_option(options, "story")
    direction = _text_from_option_or_file(options, "direction", "direction-file")
    if not direction or not direction.strip():
        raise ValueError("--direction (or --direction-file) is required.")
    client, _ = create_authoring_client()
    story = current_story_version(client, lineage_id)
    from .editorial_context import find_section
    from .section_ids import is_type_shaped
    from .assignments_workflow import create_research_assignment

    section_value = normalize_string(story.get("section"))
    section = find_section(client, section_value) if section_value and not is_type_shaped(section_value, story.get("type")) else None
    actor = normalize_string(options.get("actor-label")) or "papyrus-cli"
    result = create_research_assignment(client, {
        **options,
        **research_assignment_options(story, lineage_id, direction, section, actor=actor, title=options.get("title"), kind=options.get("type")),
    })
    print(f"stories\tassign-research\tnote\t{RESEARCH_RUN_NOTE}")
    moves = story.get("stage") == "idea"
    print(f"stories\tassign-research\t{lineage_id}\t{result['assignmentId']}\t{'moves the Story to assignment' if moves else 'Story stays at ' + str(story.get('stage'))}\t{'write' if apply else 'dry run'}")
    if apply and moves:
        moved = move_story_stage(client, lineage_id, "assignment", actor=actor, reason=f"Research assignment {result['assignmentId']} created")
        print(f"stories\tassign-research\tmoved\t{moved['from']}\t{moved['stage']}")
    if apply:
        print_reminder(client, lineage_id)


def stories_fire_triggers(flags: list[str]) -> None:
    """papyrus stories fire-triggers --story <lineage>: deliver the stage-entry triggers for the story's current stage and version.

    Safe to repeat: a story, stage and version that already started a run starts nothing. Use it after a move made in the console,
    or to retry a start that was deferred."""
    options = parse_options(flags)
    from .story_triggers import deliver_from_environment

    client, _ = create_authoring_client()
    deliver_from_environment(client, _required_option(options, "story"))


def stories_localize_all(options: dict) -> None:
    """``papyrus stories localize --all``: the whole-site backfill (``localize/backfill.py``). One tab-separated row per Story and language, then a totals row."""
    from .editorial_checks import GraphQLEditorialStore, settings_from
    from .editorial_languages import site_language
    from .language_serving import serving_languages
    from . import request_meter
    from .localize import backfill
    from .localize.record import collect
    from .localize.start import default_procedure_key, openai_key, run_from_cli
    from .projection_trigger import item_task, trigger_projection
    from .site_selection import host_for
    from .user_auth_mode import iam_requested

    dry_run = parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
    publish_clean = parse_boolean_option(options.get("publish-clean"), default=False, label="--publish-clean")
    as_json = parse_boolean_option(options.get("json"), default=False, label="--json")
    every_language = parse_boolean_option(options.get("all-languages"), default=False, label="--all-languages")
    if options.get("story"):
        raise ValueError("--all translates every Story; to translate one, leave --all out.")
    if bool(every_language) == bool(normalize_string(options.get("language"))):
        raise ValueError("--all needs exactly one of --language TAG and --all-languages.")
    ceiling = float(options["ceiling-usd"]) if options.get("ceiling-usd") else None
    concurrency = normalize_positive_integer(options.get("concurrency"), "--concurrency") or backfill.DEFAULT_CONCURRENCY
    automation = normalize_string(options.get("automation"))
    window = backfill.UpdatedWindow.parse(options.get("updated-since"), options.get("updated-before"))
    client, _ = create_authoring_client()
    settings = settings_from(GraphQLEditorialStore(execute=client.graphql, tenant_id=getattr(client, "tenant_id", None)))
    serving = serving_languages(settings)
    languages = [tag for tag in serving.enabled if tag != serving.primary] if every_language else [site_language(options["language"], settings)]
    if not languages:
        raise ValueError(f"The site writes only in {serving.primary}: there is no language to translate into.")
    if serving.primary in languages:
        raise ValueError(f"{serving.primary} is the site's primary language; Stories are written in it.")
    procedure = normalize_string(options.get("procedure"))
    if not automation:
        procedure = procedure or default_procedure_key(host_for(client.endpoint))
    jobs = backfill.survey(client, settings, languages, window=window, automation_id=automation)
    if window is not None and not jobs:
        if as_json:
            print(json.dumps({"dryRun": dry_run, "languages": languages, "updated": window.describe(), "undated": window.undated, "rows": [], "message": window.empty_message()}, ensure_ascii=False))
        else:
            print("\t".join(["stories", "localize", "none", window.empty_message()]))
        return
    todo = [job for job in jobs if job.status == backfill.PLANNED]
    request_meter.add_units(len(todo))   # each Story and language still to do is a unit of work the request budget allows for
    summary: dict = {}
    if dry_run:
        procedure = procedure or (backfill_procedure_of(client, automation) if automation else None)
        summary = backfill.plan_cost(client, jobs, procedure_key=procedure, ceiling_usd=ceiling, collect=collect)
    elif todo or publish_clean:
        if not iam_requested() and (publish_clean or not automation):
            raise ValueError("This runs or publishes as the operator: use `papyrus --auth iam` (AWS credentials for the site)."
                             + (" To only queue the runs for the site's runner, name it with --automation." if not automation else ""))
        project = lambda worker, version_id, published_id: trigger_projection(item_task(version_id, unpublished=False, published_item_id=published_id))  # noqa: E731
        if automation:
            backfill.queue_all(client, jobs, automation_id=automation, publish=publish_clean)
            if publish_clean:
                backfill.publish_saved(client, jobs, settings, project=project)
        else:
            backfill.run_all(client, jobs, client_factory=lambda: create_authoring_client()[0], run=run_from_cli, settings=settings,
                             publish_clean_results=publish_clean, concurrency=concurrency, ceiling_usd=ceiling, procedure_key=procedure,
                             key=openai_key(options.get("openai-key-parameter")), project=project)
    if as_json:
        print(json.dumps({"dryRun": dry_run, "languages": languages, **({"updated": window.describe(), "undated": window.undated} if window else {}), "rows": [job.row() for job in jobs], **summary}, ensure_ascii=False))
    else:
        if window is not None:
            print("\t".join(["stories", "localize", "window", f"Stories updated {window.describe()}" + (f"; {window.undated} with no publish time left out" if window.undated else "")]))
        for line in backfill.table(jobs):
            print("\t".join(["stories", "localize", line]))
        if dry_run:
            print("\t".join(["stories", "localize", "plan", f"{len(todo)} to do, predicted ${summary['predictedUsd']:.4f}"
                            + (f", {summary['withoutPrediction']} with no measured run of their language to predict from" if summary["withoutPrediction"] else "")]))
    failed = [job for job in jobs if job.status == backfill.FAILED]
    if failed:
        raise ValueError(f"{len(failed)} of {len(jobs)} translations failed. Run the same command again: it does only what remains, and a failed run continues from its finished stages.")


def backfill_procedure_of(client, automation_id: str) -> str | None:
    from .localize.record import automation_procedure_key

    return automation_procedure_key(client, automation_id)


def stories_correct_translation(flags: list[str]) -> None:
    """papyrus stories correct-translation --story LINEAGE --language TAG --edits-file FILE --edited-by PERSON --reason TEXT [--author-kind person|agent] [--approved-by PERSON] [--publish [--verify]] [--dry-run] [--json]

    Saves a person's correction of a translation as a new version of ``<story>--<language>``. FILE is JSON: ``[{"from": "old wording", "to": "new wording"}]``
    (add ``"every": true`` to change every occurrence; otherwise the old wording must occur exactly once). Each block an edit changes becomes the person's:
    owner human, pinned, so a later translation run keeps it exactly while its English is unchanged (when the English changes, the translator agent translates the new
    English and the person's replaced wording is recorded). With --author-kind agent the blocks are not pinned: they stay the machine's, and a later run may rewrite
    them when the English under them changes. The provenance of the new version records who edited (--edited-by, also the version's
    author), who applied it (the signed-in session), the reason, each changed block before and after and, when given, who approved it (--approved-by).
    The approver is metadata only: it is never written into the page. A correction never changes a link target, a credit or another fixed part of a block.

    Writes by default; --dry-run prints each changed block before and after and writes nothing. --publish then publishes the new version exactly as
    ``papyrus stories publish --id VERSION_ID`` does; --verify, with --publish, waits for
    the public page. Without --publish the version stays a draft. See docs/story-translation-procedure.md, "A person's correction"."""
    from .localize.correct import correct_translation, edits_from

    options = parse_options(flags)
    story = _required_option(options, "story")
    language = _required_option(options, "language")
    edits_file = _required_option(options, "edits-file")
    edited_by = _required_option(options, "edited-by")
    reason = _required_option(options, "reason")
    approved_by = normalize_string(options.get("approved-by"))
    author_kind = normalize_string(options.get("author-kind")) or "person"
    dry_run = parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
    publish = parse_boolean_option(options.get("publish"), default=False, label="--publish")
    verify = parse_boolean_option(options.get("verify"), default=False, label="--verify")
    as_json = parse_boolean_option(options.get("json"), default=False, label="--json")
    if verify and not publish:
        raise ValueError("--verify waits for the public page, so it goes with --publish.")
    if publish and dry_run:
        raise ValueError("--publish and --dry-run together would publish nothing; drop one.")
    edits = edits_from(json.loads(Path(edits_file).read_text(encoding="utf-8")))
    client, claims = create_authoring_client()
    applied_by = normalize_string((claims or {}).get("sub")) or "papyrus-cli"
    correction = correct_translation(client, story=story, language=language, edits=edits, edited_by=edited_by, applied_by=applied_by, reason=reason,
                                     approved_by=approved_by, author_kind=author_kind, apply=not dry_run)
    record = correction.record
    if as_json:
        print(json.dumps({"dryRun": dry_run, "lineage": correction.lineage, "changed": correction.changed, "versionId": record["id"] if record else None,
                          "published": False}, ensure_ascii=False))
    else:
        for item in correction.changed:
            print("\t".join(["stories", "correct-translation", correction.lineage, f"block {item['block']}", item["kind"], "before", item["before"]]))
            print("\t".join(["stories", "correct-translation", correction.lineage, f"block {item['block']}", item["kind"], "after", item["after"]]))
        print("\t".join(["stories", "correct-translation", correction.lineage, "dry run" if dry_run else f"saved {record['id']}", f"{len(correction.changed)} block(s) " + (f"pinned to {edited_by}" if author_kind == "person" else f"corrected by {edited_by}, machine-owned")]))
    if publish and record:
        from .publish_commands import content_publish

        content_publish(["--id", record["id"], *(["--verify"] if verify else []), *(["--json"] if as_json else [])])


def stories_import_translation(flags: list[str]) -> None:
    """papyrus stories import-translation --story LINEAGE --language TAG --body-file FILE [--front-matter-file FILE] --written-by NAME [--drafting-by-ai] --reason TEXT [--dry-run] [--json]

    Attaches finished copy, written separately by people or other agents, as the translation of a published Story. It saves the copy as the next version of
    ``<story>--<language>`` the way the translation procedure saves one (unpublished, paired with the English version it translates, the original's
    pictures carried, its address drafted by the language's slug policy), with the writer as its author and a provenance that says the copy was written,
    not machine-generated. The version's front matter gets ``author: NAME`` (--written-by) and, only with --drafting-by-ai (bots helped write the copy),
    ``drafting: {by: AI}``, in place of the English's; the site's standard byline reads from those two keys ("By NAME", or "By various bots and NAME") and is
    translated into the page's language like every byline. The page of an imported translation says nothing of who translated it, only where the original is. Every block is the writer's: owner human, pinned, so a later translation run keeps the copy exactly.

    FILE is the body in Markdown. The front matter is YAML with the Story's own reader-facing texts (title, dek or deck, and blurb and imageAlt when the
    English has them), in its own file or as a leading --- block of the body file. The copy must have the English's blocks in the same order (blocks are
    separated by blank lines), the same link targets, web addresses, citations, credits and figure settings, and the English's code blocks and rules; a copy
    that does not line up, or changes one of those, is refused and nothing is saved. No model is called: the parity and glossary rules and the language's
    copy-edit policies check each block and the whole body. An error-severity faithfulness finding is printed and leaves the version's "checked against the
    original" step open, so it does not publish until you fix the copy and import it again or record that step skipped with a reason (papyrus stories complete-step);
    nothing is held and no review request is raised. Other findings are printed as advice.

    The Story must be published, in a language the site writes in, and not itself a translation. The command also writes the Story's translation request
    finished, so ``papyrus stories localize --all`` counts the language up to date. It never publishes: use ``papyrus stories publish --id VERSION_ID``.

    Writes by default; --dry-run prints the alignment and the findings and writes nothing. See docs/story-translation-procedure.md, "Finished copy"."""
    from .localize.import_copy import import_translation

    options = parse_options(flags)
    story = _required_option(options, "story")
    language = _required_option(options, "language")
    body_file = _required_option(options, "body-file")
    front_matter_file = normalize_string(options.get("front-matter-file"))
    written_by = _required_option(options, "written-by")
    reason = _required_option(options, "reason")
    drafting_by_ai = parse_boolean_option(options.get("drafting-by-ai"), default=False, label="--drafting-by-ai")
    dry_run = parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
    as_json = parse_boolean_option(options.get("json"), default=False, label="--json")

    def read(path: str, flag: str) -> str:
        if not Path(path).is_file():
            raise ValueError(f"{flag} {path} is not a file.")
        return Path(path).read_text(encoding="utf-8")

    body = read(body_file, "--body-file")
    front_matter = read(front_matter_file, "--front-matter-file") if front_matter_file else None
    client, claims = create_authoring_client()
    applied_by = normalize_string((claims or {}).get("sub")) or "papyrus-cli"
    done = import_translation(client, story=story, language=language, body=body, front_matter=front_matter, written_by=written_by, applied_by=applied_by,
                              reason=reason, drafting_by_ai=drafting_by_ai, apply=not dry_run)
    record = done.record
    if as_json:
        print(json.dumps({"dryRun": dry_run, "lineage": done.lineage, "language": done.language, "blocks": done.pairs, "findings": done.findings,
                          "unresolved": done.unresolved, "reason": done.reason, "replaces": done.replaces,
                          "unchanged": done.unchanged, "versionId": record["id"] if record else None, "published": False}, ensure_ascii=False))
        return
    row = lambda *cells: print("\t".join(["stories", "import-translation", done.lineage, *cells]))  # noqa: E731
    for pair in done.pairs:
        row(f"block {pair['block']}", pair["kind"], "aligned", pair["english"].replace("\n", " ")[:80], "->", pair["copy"].replace("\n", " ")[:80])
    for finding in done.findings:
        row(f"block {finding['block']}" if finding["block"] else "body", finding["kind"], f"{finding['severity']} {finding['category']}", finding["policy"],
            finding["message"], finding["excerpt"])
    if done.replaces:
        row("replaces", f"version {done.replaces['versionNumber']}", f"{done.replaces['translation']} copy, {done.replaces['status']}", "kept in the version history")
    status = "error findings left (the checked-against-the-original step stays open): " + done.reason if done.unresolved else "no error findings"
    if dry_run:
        row("dry run", f"{len(done.pairs)} block(s) aligned", status)
    else:
        row("unchanged" if done.unchanged else f"saved {record['id']}", f"{len(done.pairs)} block(s) pinned to {written_by}", status)


#: The flags of ``stories localize`` (one Story and ``--all``) that take a value, and what the value is: a bare one is refused when the flags are parsed.
LOCALIZE_VALUE_FLAGS = {
    "story": "the Story's lineage id", "language": "a language tag", "procedure": "the procedure key", "automation": "an automation ID, for example SITE.story-localize",
    "openai-key-parameter": "the SSM parameter that holds the model key", "ceiling-usd": "a dollar amount", "concurrency": "a number of runs at a time",
    "updated-since": "a date or a duration such as 7d", "updated-before": "a date or a duration such as 7d"}


def stories_import_edition(flags: list[str]) -> None:
    """Save independent original-language copy; no translation or publication."""
    from .authored_editions import import_edition
    options = parse_options(flags)
    arguments = {name.replace("-", "_"): _required_option(options, name)
                 for name in ("story", "language", "written-by", "author-kind", "reason")}
    body = Path(_required_option(options, "body-file")).read_text(encoding="utf-8")
    front = Path(_required_option(options, "front-matter-file")).read_text(encoding="utf-8")
    client, claims = create_authoring_client()
    dry_run = parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
    result = import_edition(client, **arguments, body=body, front_matter=front,
                            applied_by=normalize_string((claims or {}).get("sub")) or "papyrus-cli", apply=not dry_run)
    print(json.dumps({**result, "dryRun": dry_run}, ensure_ascii=False))


def _story_version_to_check(client, lineage_id: str, version_number: int | None) -> dict:
    from .story_reporting import current_story_version, story_versions

    if version_number is None:
        return current_story_version(client, lineage_id)
    found = next((row for row in story_versions(client, lineage_id) if int(row.get("versionNumber") or 0) == version_number), None)
    if found is None:
        raise ValueError(f"Story {lineage_id} has no version {version_number}.")
    return found


def stories_fact_check(flags: list[str]) -> None:
    """papyrus stories fact-check --story <lineage> [--version N] [--worklist-file FILE] [--json]
       papyrus stories fact-check --story <lineage> [--version N] --record ANSWERS.yaml [--agent NAME] [--actor-label NAME] [--dry-run] [--json]

    The Fact-check step (docs/story-procedure.md). Without --record it prints the worklist as YAML: each cited source and each cited passage of the version,
    every answer empty. The checker (an agent or a person) opens each source, confirms it exists, quotes the line that supports each passage citing it, says what
    kind of source it is and whether it is the most primary one available, and writes the answers into the file. Unverifiable claims are fixed or cut first, and a
    better source is swapped into the draft, which makes a new version and so a new worklist. With --record the answers are checked against the version's text
    and against each source as fetched (or as a saved text file for a site that refuses programs); every failure is listed, and only a check with none is recorded
    on the version and closes the step, with the supporting lines in the step's note. --dry-run checks and records nothing."""
    import yaml

    from .record_helpers import to_aws_json
    from .story_checklist import ACTOR_AGENT, ACTOR_PERSON, ChecklistError, set_step
    from .story_citation_check import CITATION_CHECK_METADATA_KEY, CitationCheckError, citation_entries_of_metadata, step_note, verify_citation_check, worklist
    from .story_reporting import current_story_version

    options = parse_options(flags)
    lineage_id = _required_option(options, "story")
    version_number = normalize_positive_integer(options.get("version"), "--version") if options.get("version") is not None else None
    as_json = parse_boolean_option(options.get("json"), default=False, label="--json")
    answers_path = normalize_string(options.get("record"))
    client, _ = create_authoring_client()
    version = _story_version_to_check(client, lineage_id, version_number)
    metadata = json.loads(version.get("metadata") or "{}") if isinstance(version.get("metadata"), str) else dict(version.get("metadata") or {})
    entries = citation_entries_of_metadata(metadata)
    body = version.get("bodyMarkus") or ""
    number = int(version.get("versionNumber") or 1)

    if answers_path is None:
        work = worklist(lineage=lineage_id, version_id=version["id"], version_number=number, body=body, entries=entries)
        rendered = json.dumps(work, indent=2, ensure_ascii=False) if as_json else yaml.safe_dump(work, sort_keys=False, allow_unicode=True, width=200)
        target = normalize_string(options.get("worklist-file"))
        if target:
            Path(target).write_text(rendered, encoding="utf-8")
            print(f"stories\tfact-check\t{lineage_id}\tversion {number}\tworklist\t{len(work['sources'])} sources\t{len(work['passages'])} cited passages\t{target}")
        else:
            print(rendered)
        return

    apply = resolve_mutation_apply(options, "stories fact-check")
    path = Path(answers_path)
    try:
        answers = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        raise ValueError(f"The answers file {answers_path} cannot be read: {error}") from error
    if not isinstance(answers, dict):
        raise ValueError(f"The answers file {answers_path} must be the worklist with its answers filled in.")
    agent = normalize_string(options.get("agent"))
    actor = {"kind": ACTOR_AGENT if agent else ACTOR_PERSON, "label": agent or normalize_string(options.get("actor-label")) or "papyrus-cli"}
    try:
        outcome = verify_citation_check(answers, version_id=version["id"], version_number=number, body=body, entries=entries,
                                        answers_directory=path.resolve().parent, checked_by=actor["label"], checked_at=utc_now_iso())
    except CitationCheckError as error:
        raise ValueError(str(error)) from error
    if as_json:
        print(json.dumps({"story": lineage_id, "versionNumber": number, "passed": outcome.passed, "findings": outcome.findings, "record": outcome.record,
                          "applied": bool(apply and outcome.passed)}, indent=2, ensure_ascii=False))
    else:
        for finding in outcome.findings:
            print("\t".join(["finding", finding["scope"], finding["check"], finding["message"]]))
    if not outcome.passed:
        raise ValueError(f"The citation check of version {number} did not pass: {len(outcome.findings)} findings, nothing recorded. "
                         "Fix or cut each claim named, or answer what is missing, and run the check again.")
    if not apply:
        if not as_json:
            print(f"stories\tfact-check\t{lineage_id}\tversion {number}\tpassed\tdry run: nothing recorded")
        return
    stored = client.get_record("Item", version["id"]) or version
    stored_metadata = json.loads(stored.get("metadata") or "{}") if isinstance(stored.get("metadata"), str) else dict(stored.get("metadata") or {})
    stored_metadata[CITATION_CHECK_METADATA_KEY] = outcome.record
    client.update_record("Item", {"id": version["id"], "metadata": to_aws_json(stored_metadata)})
    step_state = "recorded on the version"
    if current_story_version(client, lineage_id)["id"] == version["id"]:
        try:
            set_step(client, lineage_id, "fact_check", "done", actor=actor, note=step_note(outcome.record))
            step_state = "step done"
        except ChecklistError as error:
            step_state = f"step not changed: {error}"
    if not as_json:
        counts = outcome.record["counts"]
        print(f"stories\tfact-check\t{lineage_id}\tversion {number}\tpassed\t{counts['passages']} cited passages\t{counts['sources']} sources\t"
              f"{counts['primarySources']} primary\twrite\t{step_state}")


def stories_localize_all_command(flags: list[str]) -> None:
    """papyrus stories localize-all (--language TAG | --all-languages) [--publish-clean] [--dry-run] [--concurrency N] [--ceiling-usd N] [--updated-since DATE|7d|1w]
    [--updated-before DATE|7d|1w] [--procedure KEY] [--automation ID] [--openai-key-parameter SSM_PARAMETER] [--json]

    Finds every published primary-language Story with no up-to-date translation in the language (or in every enabled language) and runs them all, printing one row
    per Story and language (saved, failed, up to date, cost). ``--updated-since`` / ``--updated-before`` (an ISO date or datetime in UTC, or a duration such as 7d,
    36h, 1w before now) keep only the Stories whose current published version was published in the range (inclusive start, exclusive end), for every mode including
    ``--publish-clean``. One Story is asked for with ``papyrus stories localize ID --language TAG``. See ``localize/backfill.py``."""
    options = parse_options(flags, values=LOCALIZE_VALUE_FLAGS)
    options["all"] = True
    stories_localize_all(options)


SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


# Kept as a library function for the Tactus tool papyrus_set_story_slug (an operator-lane agent tool); the command line sets a slug with `stories update --slug`.
def stories_set_slug(flags: list[str]) -> None:
    """Library function behind the Tactus tool papyrus_set_story_slug: set-slug --story <lineage|id> --slug <new> [--force] [--no-trigger] [--dry-run]"""
    from .projection_trigger import SKIP_LINE, item_task, projection_requested, trigger_projection
    from .publishing import ItemFields, publish_item, published_item_id_for, save_item

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, "stories set-slug")
    story = _required_option(options, "story")
    slug = _required_option(options, "slug")
    if not SLUG_PATTERN.match(slug):
        raise ValueError("--slug must be lowercase letters, digits and single hyphens (for example my-story-title).")
    client, _ = create_authoring_client()
    item = client.get_record("Item", story)
    lineage_id = (item.get("lineageId") or item["id"]) if item is not None else story
    if client.list_by_index("itemsByLineageAndVersion", lineage_id):
        # Always the live text (or, if never published, the working draft), never a superseded record.
        item = published_story_version(client, lineage_id) or current_story_version(client, lineage_id)
    if item is None:
        raise ValueError(f"No story found for {story}.")
    item_id = item["id"]
    if item.get("slug") == slug:
        print(f"stories\tset-slug\tunchanged\t{item_id}\t{slug}")
        return
    clashes = [
        row for row in client.list_by_index("itemBySlug", slug)
        if row.get("section") == item.get("section") and (row.get("lineageId") or row["id"]) != lineage_id
    ]
    if clashes:
        raise ValueError(f"Slug {slug!r} is already used by {clashes[0]['id']} in this publication section.")
    published = item.get("status") == "published" or client.get_record("PublishedItem", published_item_id_for(lineage_id)) is not None
    if published and not options.get("force"):
        raise ValueError(
            f"{item_id} is already published; changing its address needs --force "
            "(the old address is kept as a redirect)."
        )
    if published and apply:
        from .publish_gate import REQUIRED, publish_approval

        if publish_approval(client) == REQUIRED:
            raise ValueError("This site needs a person's approval to publish, and a new address republishes the story: change the address in the newsroom console.")
    if not apply:
        print(f"stories\tset-slug\t{item_id}\t{item.get('slug')} -> {slug}\tdry run")
        return
    metadata = item.get("metadata")
    metadata = json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})
    aliases = list(item.get("aliases") or [])
    if published and item.get("slug") and item["slug"] not in aliases:
        aliases.append(item["slug"])
    fields = ItemFields(
        type=item["type"], slug=slug, section=item.get("section"), front_matter_yaml=metadata.get("frontMatterYaml"),
        body_markus=item.get("bodyMarkus") or "", aliases=aliases, id=item_id,
    )
    actor = normalize_string(options.get("author-label")) or "papyrus-cli"
    save_item(client, fields, actor=actor, allow_published_slug_change=published)
    print(f"stories\tset-slug\t{item_id}\t{item.get('slug')} -> {slug}\twrite")
    for sibling in client.list_by_index("itemsByLineageAndVersion", lineage_id):
        if sibling["id"] != item_id:  # a later draft must not publish under the old address
            client.update_record("Item", {"id": sibling["id"], "slug": slug, "aliases": aliases})
    print(f"stories\tset-slug\tsaved\t{item_id}\t{slug}")
    if not published:
        return
    publish_item(client, item_id, actor=actor)
    if not projection_requested():
        return
    if options.get("no-trigger"):
        print(SKIP_LINE)
    else:
        from .projection_trigger import trigger_projection_as_user
        from .user_auth_mode import user_auth_requested

        task = item_task(item_id, unpublished=False)
        outcome = trigger_projection_as_user(client, task) if user_auth_requested() else trigger_projection(task)
        print(f"stories\tset-slug\tprojection\t{json.dumps(outcome)}")
