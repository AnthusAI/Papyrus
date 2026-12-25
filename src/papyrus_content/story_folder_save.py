"""``papyrus stories save-revision-from-files``: save a Story's next version from a body file and a folder of pictures, with sign-in only (PPY-beea64; design: PPY-83bba1).

The command line plans locally (``story_images.plan_story_images``): which files the body and the front matter use, their dark twins, the size, type and shape checks, and a figure with
no dark picture, which is refused where the site requires one. A stale version is refused before any upload. A picture whose content the Story already holds keeps its stored path
and is not uploaded again; each new picture gets an upload slot and its bytes are put there, and its planned path in the text is replaced by the upload id. Then one call,
``image_story_save``, goes to the site's image door: the image function checks the uploads from the stored bytes, copies them into the site's media, puts the stored addresses in the
text and saves one version with the pictures' rows in one transaction. There is no other way this command writes: no bucket upload from this machine, no direct save.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _tools():
    from . import command_runner

    return command_runner


def _front_matter_of(row: dict) -> str | None:
    metadata = row.get("metadata")
    return (json.loads(metadata) if isinstance(metadata, str) and metadata else (metadata or {})).get("frontMatterYaml")


def _stored_rows(client, lineage: str) -> list[dict]:
    from .story_reporting import story_versions

    return [row for version in story_versions(client, lineage) for row in client.list_by_index("mediaAssetsByItemAndSortKey", version["id"])]


def _light_name(dark) -> str:
    """``cover.dark.png`` -> ``cover.png``: the light picture a front matter dark picture (``imageDark``) goes with."""
    name = dark.local_path.name
    stem, dot, extension = name.rpartition(".")
    return f"{stem.removesuffix('.dark')}{dot}{extension}" if dot else name


def _groups(plan) -> list[list]:
    """The planned pictures as they are sent: each light picture with the dark picture paired to it (by the body's image line, or for the front matter by name), and a
    picture paired with none on its own."""
    def light_of(dark):
        if dark.paired_with:
            return next((image for image in plan.images if image.ref == dark.paired_with and image.role == "light"), None)
        if dark.role == "dark":
            return next((image for image in plan.images if image.role == "light" and image.local_path.name == _light_name(dark)), None)
        return None

    darks = {image.local_path: light_of(image) for image in plan.images if light_of(image) is not None}
    groups = []
    for image in plan.images:
        if image.local_path in darks:
            continue
        pair = [dark for dark in plan.images if dark.local_path in darks and darks[dark.local_path].local_path == image.local_path]
        groups.append([image, *pair[:1]])
    named = {image.local_path for group in groups for image in group}
    groups += [[image] for image in plan.images if image.local_path not in named]
    return groups


def save_from_folder(staff, principal, lineage: str, *, expected: str, body: str, reason: str, images: str | None = None, front_matter: str | None = None,
                     advance: bool = False, stage: str | None = None, dry_run: bool = False, rewrite: bool = False) -> dict:
    """Plan, upload the new pictures through slots and save once through the image door. Returns what was saved (or, with ``dry_run``, what would be)."""
    from .story_reporting import advance_stage, current_story_version, next_version_record_id, story_versions

    tools = _tools()
    client = staff.client
    if advance and stage:
        raise tools.InvalidArgument("Pass stage or advance, not both.")
    latest = current_story_version(client, lineage)
    if latest["id"] != expected:
        raise tools.StaleRevision("The Story changed. Read it again and retry with the new version-id.")
    target_stage = advance_stage(latest.get("stage")) if advance else stage
    planned_front = front_matter if front_matter is not None else _front_matter_of(latest)
    plan, warnings, lines = None, [], []
    if images:
        from .story_commands import _site_requires_dark_figures
        from .story_public_id import story_asset_folder
        from .story_images import REQUIRE_DARK_FIGURES_VARIABLE, dark_figures_required, existing_assets, light_only_figure_error, plan_lines, plan_story_images

        try:
            plan = plan_story_images(body, Path(images), asset_folder=story_asset_folder(latest), existing=existing_assets(_stored_rows(client, lineage)), front_matter=planned_front)
        except ValueError as problem:
            raise tools.InvalidArgument(f"Nothing was uploaded or saved. {problem}", field="images") from None
        if plan.light_only_figures:
            refuse, why = dark_figures_required(False, os.environ.get(REQUIRE_DARK_FIGURES_VARIABLE), lambda: _site_requires_dark_figures(client))
            if refuse:
                raise tools.InvalidArgument(f"Nothing was uploaded or saved. {light_only_figure_error(plan, why)}", field="images")
            warnings.append("figure-light-only: a figure was saved with no dark picture.")
        body = plan.body
        if plan.front_matter is not None:
            front_matter = plan.front_matter
        if dry_run:
            versions = story_versions(client, lineage)
            next_id = next_version_record_id(lineage, max(int(row.get("versionNumber") or 1) for row in versions) + 1, {row["id"] for row in versions})
            return {"lineageId": lineage, "dryRun": True, "lines": plan_lines(plan, next_id), "warnings": warnings}
    elif dry_run:
        return {"lineageId": lineage, "dryRun": True, "lines": [], "warnings": warnings}

    target = {"kind": "story", "lineageId": lineage}
    pictures, sent, named = [], [], {}
    if plan is not None:
        from .story_images import existing_assets

        stored = existing_assets(_stored_rows(client, lineage))
        for group in _groups(plan):
            if all(stored.get(image.src_path) == image.sha256 for image in group):
                continue   # already stored for this Story at that path: the text names the stored path and nothing is uploaded
            uploads = [staff._put_picture_file(principal, target, str(image.local_path), "images") for image in group]
            named.update((image.src_path, upload) for image, upload in zip(group, uploads))
            picture = {"upload": uploads[0], **({"darkUpload": uploads[1]} if len(uploads) > 1 else {}), **({"figure": group[0].figure} if group[0].figure else {})}
            pictures.append(picture)
            sent.append(group)
    if named:   # each new picture's planned path in the text becomes its upload id, in one pass; the site puts the stored path there
        import re

        paths = re.compile("|".join(re.escape(path) for path in sorted(named, key=len, reverse=True)))
        body = paths.sub(lambda found: named[found.group(0)], body)
        if front_matter is not None:
            front_matter = paths.sub(lambda found: named[found.group(0)], front_matter)
    arguments = {"target": target, "expectedCurrentVersionId": expected, "body": body, "reason": reason, "pictures": pictures,
                 **({"frontMatter": front_matter} if front_matter is not None else {}), **({"stage": target_stage} if target_stage else {}), **({"rewrite": True} if rewrite else {})}
    saved = staff._run(principal, "image_story_save", arguments)

    outcomes: list[str] = []
    if plan is not None:
        answered = iter(saved.get("pictures") or [])
        for group in sent:
            for image in group:
                entry = next(answered)
                image.src_path, image.storage_path = entry["srcPath"], _media_key(entry["srcPath"])
                outcomes.append(f"{entry['outcome']}: {image.storage_path}")
        stored_now = {image.local_path for group in sent for image in group}
        outcomes += [f"kept: {image.storage_path}" for image in plan.images if image.local_path not in stored_now]
        from .story_images import plan_lines

        lines = plan_lines(plan, saved["versionId"])
    if target_stage and target_stage != (latest.get("stage") or "idea"):
        from .story_triggers import deliver_from_environment

        deliver_from_environment(client, lineage)
    if "::tweet{" in body:   # an embedded X post with no card, or cut short: the snapshot is in the version the site saved
        from .tweet_snapshot import saved_post_warnings

        warnings += [f"{warning['code']}: {warning['message']}" for warning in saved_post_warnings(current_story_version(client, lineage))]
    from .editorial_commands import check_saved_version_best_effort
    from .story_next_commands import follow_up

    from .console_links import story_newsroom_path

    return {"lineageId": lineage, "versionId": saved["versionId"], "versionNumber": saved["versionNumber"],
            "newsroomPath": saved.get("newsroomPath") or story_newsroom_path(latest),   # the Story's link: its id does not change with a version
            "stage": saved.get("stage") or target_stage or latest.get("stage"),
            "images": outcomes, "lines": lines, "measurements": saved.get("measurements"), "check": check_saved_version_best_effort(saved["versionId"]), "warnings": warnings,
            **follow_up(client, lineage)}


def _media_key(src_path: str) -> str:
    from .renditions import media_key_for_source

    return media_key_for_source(src_path)
