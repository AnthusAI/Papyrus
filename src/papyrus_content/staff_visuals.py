"""The handlers of ``papyrus images`` and ``papyrus figures`` (PPY-9ee137), mixed into ``command_runner.StaffReads``.

An images command runs one operation of the image operation table (``images/operations.py``) through ``images.handlers.execute``, so the checks, the
agent gate and the answer are the ones the old command and the image service already had. The handlers are bound to the staff client: in the tools
function that is the person's own user-pool client, so the site applies their rights to every read and write.

Nothing here declares a schema (the registered commands in ``command_sets`` do). The commands in ``HOSTED_UNAVAILABLE_COMMANDS`` (grammar words) cannot run in the hosted tools
function (they call models, write the media bucket from the caller's machine or need a browser and local folders) and are removed from the site's available commands there.
"""
from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from .command_registry import GRAMMAR, verb_words

#: Offered only where the site hands rounds to its background runner (``images/round_wake.py``; ``hosted_commands`` removes it where that is not wired).
IMAGE_ROUND_COMMANDS = verb_words("images generate")
HOSTED_UNAVAILABLE_COMMANDS = verb_words(
    "images pictures create",
    "figures render", "figures directive show", "figures variants create", "figures variants save-revision",
    "guidelines files check", "guidelines files diff", "guidelines files save-revision", "guidelines files export",
    "guidelines checks run", "guidelines rewrites suggest",   # they may call models: the tools function holds no model credentials and times out at 25 seconds
)
#: Guideline and candidate rows live in a one-publication backend; a tenant backend that serves several publications offers none of them (PPY-9ee137).
#: The quality rubric is a guideline document (PPY-d1e586), so a stories command that reads or writes it is withheld in the same backends.
GUIDELINE_BACKED_STORY_COMMANDS = frozenset({"stories quality show", "stories quality set-rubric"})
VISUAL_COMMANDS = frozenset(verb.words for verb in GRAMMAR if verb.route and (verb.noun in ("images", "figures", "guidelines", "files") or verb.words in GUIDELINE_BACKED_STORY_COMMANDS))


def _errors():
    from . import command_runner

    return command_runner


def _with_details(message: str, details: dict) -> str:
    """The message with what the operation put in ``details`` that a caller acts on (the version to pass for a first save, the image types to choose from), kept short."""
    import json

    shown = {key: value for key, value in (details or {}).items() if key not in ("path", "problems", "gate")}
    text = json.dumps(shown, sort_keys=True, ensure_ascii=False, default=str) if shown else ""
    problems = "; ".join(f"{item.get('guideline') or item.get('path') or '?'} ({item.get('code') or '?'})" for item in (details or {}).get("problems") or [] if isinstance(item, dict))
    return message + (f" Details: {text[:400]}" if text else "") + (f" Problems: {problems[:600]}." if problems else "")


def raise_refusal(envelope: dict) -> None:
    """Turn an operation's error envelope into the tool error with the same meaning. The message is the operation's own, written for a person, with its details."""
    tools = _errors()
    error = envelope["error"]
    code, details = error["code"], error.get("details") or {}
    message = _with_details(error["message"], details)
    field = details.get("path")
    if code == "stale_version":
        raise tools.StaleRevision(error["message"])
    if code == "not_found":
        raise tools.NotFound(message, field=field)
    if code == "invalid_input":
        raise tools.InvalidArgument(message, field=field)
    if code in ("not_authorized", "human_required", "blocked"):
        raise tools.ToolForbidden(error["message"])
    refusal = tools.ToolError(message, field)
    refusal.code = code
    raise refusal


def split_list(value: str | None) -> list[str] | None:
    """A comma list from a flag: ``a,b`` is ``["a", "b"]``; an empty or missing value is None."""
    parts = [part.strip() for part in (value or "").split(",") if part.strip()]
    return parts or None


def target_of(story: str | None, reference: str | None, *, required: bool = False) -> dict | None:
    if story and reference:
        raise _errors().InvalidArgument("Give --story or --reference, not both.", field="story")
    if story or reference:
        return {"kind": "story" if story else "reference", "lineageId": story or reference}
    if required:
        raise _errors().InvalidArgument("Give --story or --reference.", field="story")
    return None


def exactly_one(first: tuple[str, Any], second: tuple[str, Any]) -> None:
    if (first[1] is None) == (second[1] is None):
        raise _errors().InvalidArgument(f"Give --{first[0]} or --{second[0]}, one of them.", field=first[0])


class _Operations:
    """Runs image and guideline operations bound to the staff client."""

    through = "mcp"
    local_inputs: dict = {}
    image_rounds = None   # the hosted tools' queue to the site's background runner (images/round_wake.py); None on the command line, which makes the pictures itself
    image_store_factory = None   # tests hand in a store; the site's own is built from the client
    image_providers = None
    document_files = None   # where guideline and candidate files live; None means ModelAttachments read and written through the staff client (tests hand in fakes)

    def _caller(self, principal):
        from .actor_identity import actor_kind
        from .command_runner import caller_from_principal

        caller = caller_from_principal(principal)
        if actor_kind() == "agent":   # an agent's shell on the command line says so in its environment (PAPYRUS_ACTOR_KIND); the hosted tools know it from the principal
            caller = replace(caller, kind="agent")
        return replace(caller, is_admin=bool(getattr(self, "site_admin", False)) or bool(getattr(principal, "is_operator", False)), through=self.through)

    def _bound(self) -> dict:
        from .guidelines.handlers import with_client as guideline_handlers
        from .images.generation_binding import signed_in_generation_handlers
        from .images.profile_handlers import SECTION_STYLE_FIELD, with_client

        return {**with_client(self.client, section_fields=SECTION_STYLE_FIELD), **signed_in_generation_handlers(client_factory=lambda: self.client, rounds=self.image_rounds, store_factory=self.image_store_factory,
                                                                                    providers=self.image_providers),
                **guideline_handlers(self.client, self.document_files)}

    def _run(self, principal, operation: str, arguments: dict) -> dict:
        from .images.handlers import execute

        envelope = execute(operation, {key: value for key, value in arguments.items() if value is not None}, self._caller(principal), self._bound())
        if not envelope["ok"]:
            raise_refusal(envelope)
        return {**envelope["result"], **({"warnings": envelope["warnings"]} if envelope.get("warnings") else {})}


class StaffImageCommands(_Operations):
    def image_show_capabilities(self, principal) -> dict:
        return self._run(principal, "image_capabilities", {})

    def _generation_input(self, story, reference, sectionId, use, brief, imageType, count, spread, imageTypes, model, acceptFallback, references, speed) -> dict:
        return {"target": target_of(story, reference), "sectionId": sectionId, "use": use, "brief": brief, "imageType": imageType, "count": count, "spread": spread,
                "imageTypes": split_list(imageTypes), "model": model, "acceptFallback": acceptFallback, "references": split_list(references), "speed": speed}

    def image_preview_prompt(self, principal, *, use: str, brief: str, story: str | None = None, reference: str | None = None, sectionId: str | None = None,
                             imageType: str | None = None, count: int | None = None, spread: str | None = None, imageTypes: str | None = None,
                             model: str | None = None, acceptFallback: str | None = None, references: str | None = None, speed: str | None = None) -> dict:
        return self._run(principal, "image_prompt_preview", self._generation_input(story, reference, sectionId, use, brief, imageType, count, spread, imageTypes, model,
                                                                                  acceptFallback, references, speed))

    def image_generate(self, principal, *, use: str, brief: str, story: str | None = None, reference: str | None = None, sectionId: str | None = None,
                       imageType: str | None = None, count: int | None = None, spread: str | None = None, imageTypes: str | None = None,
                       model: str | None = None, acceptFallback: str | None = None, references: str | None = None, speed: str | None = None, requestId: str | None = None) -> dict:
        return self._run(principal, "image_generate", {**self._generation_input(story, reference, sectionId, use, brief, imageType, count, spread, imageTypes, model,
                                                                              acceptFallback, references, speed), "requestId": requestId})

    def image_list_candidates(self, principal, *, roundId: str) -> dict:
        return self._run(principal, "image_round_get", {"roundId": roundId})

    def image_show_candidate(self, principal, *, candidateId: str) -> dict:
        return self._run(principal, "image_candidate_get", {"candidateId": candidateId})

    def image_select(self, principal, *, candidateId: str, reason: str) -> dict:
        return self._run(principal, "image_select", {"candidateId": candidateId, "reason": reason})

    def image_apply(self, principal, *, candidateId: str, use: str, alt: str, expectedCurrentVersionId: str, story: str | None = None, reference: str | None = None,
                    imageType: str | None = None, caption: str | None = None, reviewed: bool | None = None, afterHeading: str | None = None,
                    afterParagraph: int | None = None) -> dict:
        return self._run(principal, "image_apply", {"candidateId": candidateId, "target": target_of(story, reference, required=True), "use": use, "alt": alt,
                                                    "expectedCurrentVersionId": expectedCurrentVersionId, "imageType": imageType, "caption": caption, "reviewed": reviewed,
                                                    "afterHeading": afterHeading, "afterParagraph": afterParagraph})

    def image_unapply(self, principal, *, mediaAssetId: str, reason: str, expectedCurrentVersionId: str, story: str | None = None, reference: str | None = None) -> dict:
        return self._run(principal, "image_unapply", {"mediaAssetId": mediaAssetId, "target": target_of(story, reference, required=True), "reason": reason,
                                                      "expectedCurrentVersionId": expectedCurrentVersionId})

    def image_discard(self, principal, *, reason: str, candidateId: str | None = None, roundId: str | None = None) -> dict:
        exactly_one(("candidate", candidateId), ("round", roundId))
        return self._run(principal, "image_discard", {"candidateId": candidateId, "roundId": roundId, "reason": reason})

    def image_resolve_style(self, principal, *, use: str, story: str | None = None, reference: str | None = None, sectionId: str | None = None,
                            imageType: str | None = None) -> dict:
        return self._run(principal, "image_profile_resolve", {"target": target_of(story, reference), "sectionId": sectionId, "use": use, "imageType": imageType})

    def image_draft_style(self, principal) -> dict:
        return self._run(principal, "image_profile_init", {})

    def image_add_style_example(self, principal, *, attachmentId: str, kind: str, imageType: str, note: str, reason: str, expectedCurrentVersionId: str,
                                sendToProvider: bool | None = None) -> dict:
        return self._run(principal, "image_profile_example_add", {"attachmentId": attachmentId, "kind": kind, "imageType": imageType, "note": note, "reason": reason,
                                                                  "expectedCurrentVersionId": expectedCurrentVersionId, "sendToProvider": sendToProvider})

    def image_remove_style_example(self, principal, *, attachmentId: str, reason: str, expectedCurrentVersionId: str, imageType: str | None = None) -> dict:
        return self._run(principal, "image_profile_example_remove", {"attachmentId": attachmentId, "imageType": imageType, "reason": reason,
                                                                     "expectedCurrentVersionId": expectedCurrentVersionId})

    @staticmethod
    def put_picture(url: str, data: bytes, headers: dict) -> None:
        """The PUT of a file from this machine to the address the slot gave (tests replace it)."""
        from .images.upload import put_bytes

        put_bytes(url, data, headers)

    def image_create_upload(self, principal, *, filename: str, mediaType: str, byteSize: int, sha256: str, story: str | None = None, reference: str | None = None,
                            imageType: str | None = None, forFigure: bool | None = None) -> dict:
        return self._run(principal, "image_upload_create", {"target": target_of(story, reference, required=True), "filename": filename, "mediaType": mediaType, "byteSize": byteSize,
                                                            "sha256": sha256, "imageType": imageType, "forFigure": forFigure})

    def _put_picture_file(self, principal, target: dict, path: str, field: str, imageType: str | None = None, forFigure: bool = False) -> str:
        """Ask for an upload address for a picture on this machine, put its bytes there and return the upload id: the command line's one-command form of the slot (PPY-99b0d1).
        An image type given goes with the request, so a wrong one is refused before any slot is taken (PPY-38723e)."""
        from .images.uploads import read_picture_file
        from .images.picture_checks import PictureProblem

        try:
            slot, data = read_picture_file(path)
        except PictureProblem as problem:
            raise _errors().InvalidArgument(str(problem), field=field) from problem
        answer = self._run(principal, "image_upload_create", {"target": target, "filename": slot.filename, "mediaType": slot.media_type, "byteSize": slot.byte_size, "sha256": slot.sha256,
                                                              "imageType": imageType, "forFigure": forFigure or None})
        self.put_picture(answer["uploadUrl"], data, answer["requiredHeaders"])
        return answer["uploadId"]

    def image_add_candidate(self, principal, *, imageType: str, story: str | None = None, reference: str | None = None, upload: str | None = None, darkUpload: str | None = None,
                            credit: str | None = None, licence: str | None = None, sourceUrl: str | None = None, ours: bool | None = None, url: str | None = None,
                            darkUrl: str | None = None, dryRun: bool | None = None) -> dict:
        file, darkFile, figure = (self.local_inputs.get(name) for name in ("file", "darkFile", "figure"))
        target = target_of(story, reference, required=True)
        if url is not None or darkUrl is not None:
            return self._add_candidate_from_address(principal, target, imageType, {"url": url, "darkUrl": darkUrl, "upload": upload, "darkUpload": darkUpload, "credit": credit,
                                                                                      "licence": licence, "sourceUrl": sourceUrl, "ours": ours}, dryRun,
                                                    [name for name, value in (("--file", file), ("--dark-file", darkFile), ("--figure", figure)) if value is not None])
        if dryRun:
            raise _errors().InvalidArgument("--dry-run is for a picture from a web address (--url).", field="dryRun")
        if file is not None and upload is not None:
            raise _errors().InvalidArgument("Give --file or --upload, not both.", field="file")
        if file is None and upload is None:
            raise _errors().InvalidArgument("Give --upload (the upload id from images uploads create) or, on the command line, --file.", field="upload")
        if darkFile is not None and (file is None or darkUpload is not None):
            raise _errors().InvalidArgument("--dark-file goes with --file, and replaces --dark-upload.", field="darkFile")
        if figure is None:
            from .images.uploads import credit_problem

            problem = credit_problem(ours, credit)
            if problem:
                raise _errors().InvalidArgument(problem, field="credit")
        record = None
        if figure is not None:
            import json

            try:
                record = json.loads(Path(figure).read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise _errors().InvalidArgument(f"Could not read {figure} as JSON: {error}.", field="figure") from error
        if file is not None:
            upload = self._put_picture_file(principal, target, file, "file", imageType=imageType, forFigure=figure is not None)
            if darkFile is not None:
                darkUpload = self._put_picture_file(principal, target, darkFile, "darkFile", imageType=imageType, forFigure=figure is not None)
        if figure is not None:
            return self._run(principal, "image_figure_add", {"target": target, "imageType": imageType, "uploadIds": {"light": upload, **({"dark": darkUpload} if darkUpload else {})},
                                                              "figure": record})
        return self._run(principal, "image_candidate_add", {"target": target, "imageType": imageType, "upload": upload, "darkUpload": darkUpload, "credit": credit, "licence": licence,
                                                            "sourceUrl": sourceUrl, "ours": ours})

    def _add_candidate_from_address(self, principal, target: dict, imageType: str, given: dict, dryRun: bool | None, local_files: list[str]) -> dict:
        """A picture at a web address (PPY-24a00d). The server fetches it in the image function; nothing is fetched here. A dry run runs the checks that need no network and says what would happen."""
        from .images.uploads import FILE_FOLDER, address_request_problem

        if local_files:
            raise _errors().InvalidArgument(f"Give --url, or {', '.join(local_files)}, one way in.", field="url")
        if given["url"] is None:
            raise _errors().InvalidArgument("--dark-url goes with --url.", field="darkUrl")
        problem = address_request_problem(given)
        if problem:
            raise _errors().InvalidArgument(problem[1], field=problem[0])
        if dryRun:
            wanted = [address for address in (given["url"], given["darkUrl"]) if address]
            return {"dryRun": True, "wouldFetch": wanted, "candidatePrefix": f"{FILE_FOLDER}/{target['kind']}/{target['lineageId']}/", "imageType": imageType,
                    "note": "Nothing was fetched and nothing was stored. Run it without --dry-run to fetch the address, check the picture and record the candidate."}
        return self._run(principal, "image_candidate_add", {"target": target, "imageType": imageType, **given})

    def image_upload_picture(self, principal, *, path: str, kind: str) -> dict:
        from .images.upload import PictureError, upload_picture

        try:
            return {"attachmentId": upload_picture(self.client, path, kind)}
        except PictureError as error:
            raise _errors().InvalidArgument(str(error), field="path") from error


_ROLE = re.compile(r"\{([a-z-]+)\}")


class StaffFigureCommands:
    """``papyrus figures``: check a figure's text against the site's design system and rules, and the commands that draw or localize one on this machine."""

    def _site_client(self):
        """The staff client; for a command that runs on this machine with no site selected (``Verb.local``), the signed-in site's own client, made when the command needs one."""
        if self.client is not None:
            return self.client
        from .graphql_authoring import create_authoring_client

        return create_authoring_client()[0]

    def _design_system(self, neutral: bool):
        from .figures.cli import stored_design_system
        from .figures.design_system import DesignSystemError
        from .figures.neutral import neutral_design_system

        if neutral:
            return neutral_design_system()
        try:
            return stored_design_system(self.client)
        except DesignSystemError as error:
            raise _errors().InvalidArgument(str(error)) from error
        except ValueError as error:   # the site stores none, or could not be read: the message says what to do, and that no brand is invented
            raise _errors().NotFound(str(error)) from error

    def figure_check(self, principal, *, body: str, metadata: dict, neutralDefault: bool | None = None, withDesignSystem: bool | None = None) -> dict:
        from .figures.checks import image_directive, source_problems
        from .figures.design_system_bundle import attach
        from .figures.design_system import THEME_IDS
        from .figures.renderer import packaged_text
        from .guidelines.figure_rules import figure_rules

        design_system = self._design_system(bool(neutralDefault))
        problems = source_problems(body, metadata, design_system)
        for theme in THEME_IDS:
            colors = design_system.role_colors(theme)
            missing = sorted({role for role in _ROLE.findall(body) if role not in colors})
            if missing:
                problems.append(f"figure.svg uses {', '.join('{' + role + '}' for role in missing)}, which the {design_system.name} design system does not define for the {theme} theme")
        rules = figure_rules(self.client, packaged_text("rules.md"))
        result: dict = {"ok": not problems, "problems": problems, "warnings": [], "designSystem": design_system.name,
                        "rules": {"source": rules["source"], "version": (rules["reference"] or {}).get("versionNumber")}}
        if all(metadata.get(key) for key in ("slug", "layout", "alt", "caption")):
            result["directive"] = image_directive(metadata)
        if not design_system.embeds_fonts:
            result["warnings"].append("this design system names a generic font and embeds none, so the pictures use the drawing machine's own font")
        return attach(result, self.client, withDesignSystem, point=True)

    def figure_show_rules(self, principal, *, packaged: bool | None = None, withDesignSystem: bool | None = None) -> dict:
        from .figures.design_system_bundle import attach
        from .figures.renderer import packaged_text
        from .guidelines.figure_rules import figure_rules

        text = packaged_text("rules.md")
        if packaged:   # the general rules need no site; only the option reads one
            result = {"source": "packaged", "version": None, "text": text}
            return attach(result, self._site_client(), True) if withDesignSystem else result
        client = self._site_client()
        found = figure_rules(client, text)
        return attach({"source": found["source"], "version": (found["reference"] or {}).get("versionNumber"), "text": found["text"]}, client, withDesignSystem, point=True)

    # --- operator and session groups (PPY-6326a5): an agent reads the design system before it draws, so this is a typed read on the hosted tool too ---
    def figure_show_design_system(self, principal, *, version: int | None = None, guide: bool | None = None) -> dict:
        from .figures import records
        from .figures.design_system_cli import describe_stored, read_stored

        try:
            stored = read_stored(records.open_records(self._site_client()), version)
        except ValueError as error:
            raise _errors().NotFound(str(error)) from error
        return {"designSystem": describe_stored(stored, guide=bool(guide)) if stored is not None else None}   # what to do next is hints (data/hints/figures.yaml)
    # --- end operator and session groups ---

    def figure_show_primitives(self, principal, *, withDesignSystem: bool | None = None) -> dict:
        from .figures.design_system_bundle import attach
        from .figures.renderer import packaged_text

        result = {"text": packaged_text("primitives.svg")}   # the shape library is packaged and reads no site; only the option reads one
        return attach(result, self._site_client(), True) if withDesignSystem else result

    def figure_render(self, principal, *, folders: str, designSystem: str | None = None, neutralDefault: bool | None = None, out: str | None = None,
                      checkOnly: bool | None = None) -> dict:
        from .figures.cli import render_folders
        from .figures.design_system import DesignSystemError
        from .figures.renderer import RendererUnavailable

        paths = folders.split()
        if designSystem and neutralDefault:
            raise _errors().InvalidArgument("Give --design-system or --neutral-default, not both.", field="designSystem")
        if out and len(paths) > 1:
            raise _errors().InvalidArgument("--out takes one figure folder; render several figures without --out and each writes next to its source.", field="out")
        computed: dict = {}

        def receipt() -> str:   # read after the design system loads, so a site with none is refused as before, with the same words
            computed["receipt"] = self._render_receipt(designSystem, bool(neutralDefault))
            return computed["receipt"]

        try:
            design_system, results = render_folders(paths, design_system_dir=designSystem, neutral=bool(neutralDefault), out=out, check_only=bool(checkOnly),
                                                    design_system_loader=lambda: self._design_system(False), receipt=receipt)
        except _errors().ToolError:
            raise
        except (DesignSystemError, RendererUnavailable, ValueError) as error:
            raise _errors().InvalidArgument(str(error)) from error
        return {"ok": all(item.ok for item in results), "designSystem": design_system.name, "figures": [item.as_dict() for item in results], "receipt": computed.get("receipt")}

    def _render_receipt(self, folder: str | None, neutral: bool) -> str:
        """The receipt of the guidance a render applies (PPY-66fe84): the site's rules and stored design system, or the packaged rules with the neutral default or a folder.
        Only the site's own design system reads the site, as the render itself does."""
        from .figures.design_system_bundle import stored_version
        from .figures.renderer import packaged_text
        from .guidelines.figure_rules import figure_rules
        from .hints.receipts import Part, join

        if folder or neutral:
            return join([Part("figure-rules", "packaged"), Part("design", "folder" if folder else "neutral")])
        client = self._site_client()
        rules = (figure_rules(client, packaged_text("rules.md"))["reference"] or {}).get("versionNumber")
        version = stored_version(client)
        return join([Part("figure-rules", str(rules) if isinstance(rules, int) else "packaged"), Part("design", str(version) if version is not None else "none")])

    def figure_show_directive(self, principal, *, folder: str) -> dict:
        from .figures.cli import directive_for

        try:
            return {"directive": directive_for(Path(folder))}
        except ValueError as error:
            raise _errors().InvalidArgument(str(error), field="folder") from error

    def figure_localize(self, principal, *, folder: str, story: str, language: str, designSystem: str | None = None, neutralDefault: bool | None = None,
                        out: str | None = None, checkOnly: bool | None = None, save: bool | None = None, reason: str | None = None, original: str | None = None,
                        authorLabel: str | None = None, dryRun: bool | None = None) -> dict:
        from .figures.localize_cli import figures_localize

        tokens = [folder, "--story", story, "--language", language]
        for flag, value in (("--design-system", designSystem), ("--out", out), ("--reason", reason), ("--original", original), ("--author-label", authorLabel)):
            if value:
                tokens += [flag, value]
        tokens += [flag for flag, on in (("--neutral-default", neutralDefault), ("--check-only", checkOnly), ("--save", save), ("--dry-run", dryRun)) if on]
        return _captured(figures_localize, tokens)

    def figure_save_variant(self, principal, *, story: str, language: str, original: str, light: str, reason: str, dark: str | None = None, alt: str | None = None,
                            caption: str | None = None, authorLabel: str | None = None, dryRun: bool | None = None) -> dict:
        from .figures.localize_cli import figures_variant

        tokens = ["--story", story, "--language", language, "--original", original, "--light", light, "--reason", reason]
        for flag, value in (("--dark", dark), ("--alt", alt), ("--caption", caption), ("--author-label", authorLabel)):
            if value:
                tokens += [flag, value]
        return _captured(figures_variant, tokens + (["--dry-run"] if dryRun else []))


def _captured(command, tokens: list[str]) -> dict:
    """Run a figure command that prints its progress and give back what it printed, with whether it passed."""
    import contextlib
    import io

    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            status = command(tokens)
    except ValueError as error:
        raise _errors().InvalidArgument(str(error)) from error
    return {"ok": status == 0, "output": buffer.getvalue().splitlines()}
