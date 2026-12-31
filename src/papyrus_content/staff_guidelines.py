"""The handlers of ``papyrus guidelines`` (PPY-9ee137), mixed into ``command_runner.StaffReads``.

Reading, diffing and saving a kind of guidelines run the guideline operations (``guidelines/handlers.py``) bound to the staff client, so the permission rules stay
where they were: only an admin saves (or an agent acting for one, recorded with the person), and changing a binding rule needs a person. The checks of a draft, the editorial checks and the languages run the library
functions the old ``editorial`` commands used (``editorial_commands``), on the same client.
"""
from __future__ import annotations

from pathlib import Path

from .staff_visuals import _Operations, _errors, exactly_one, split_list


def _document_of(body: str | None, files: dict | None, kind: str) -> dict:
    """The arguments that carry a guideline document: ``body`` is YAML or JSON text, ``files`` is the set of files a writing guideline is stored as."""
    exactly_one(("body", body), ("files", files))
    if files is not None:
        return {"files": files}
    import yaml

    try:
        document = yaml.safe_load(body)
    except yaml.YAMLError as error:
        raise _errors().InvalidArgument(f"The body is not valid YAML or JSON: {str(error).splitlines()[0]}", field="body") from error
    if not isinstance(document, dict):
        raise _errors().InvalidArgument("The body must be a YAML or JSON object: the guideline document.", field="body")
    return {"document": document}


def _on_off(value: str | None) -> bool | None:
    return None if value is None else value == "on"


class StaffGuidelineCommands(_Operations):
    def _services(self):
        from .editorial_checks import GraphQLEditorialStore, Services

        return Services(store=GraphQLEditorialStore(execute=self.client.graphql, tenant_id=getattr(self.client, "tenant_id", None)))

    def guideline_show(self, principal, *, kind: str, section: str | None = None, language: str | None = None, version: int | None = None) -> dict:
        return self._run(principal, "guidelines_get", {"kind": kind, "section": section, "language": language, "version": version})

    def guideline_resolve(self, principal, *, kind: str, section: str | None = None, language: str | None = None, channel: str | None = None) -> dict:
        return self._run(principal, "guidelines_resolve", {"kind": kind, "section": section, "language": language, "channel": channel})

    def guideline_list_versions(self, principal, *, kind: str, section: str | None = None, language: str | None = None) -> dict:
        return self._run(principal, "guidelines_history", {"kind": kind, "section": section, "language": language})

    def guideline_diff(self, principal, *, kind: str, section: str | None = None, language: str | None = None, body: str | None = None, files: dict | None = None) -> dict:
        return self._run(principal, "guidelines_diff", {"kind": kind, "section": section, "language": language, **_document_of(body, files, kind)})

    def guideline_save_version(self, principal, *, kind: str, reason: str, expectedCurrentVersionId: str, section: str | None = None, language: str | None = None,
                               body: str | None = None, files: dict | None = None, onInstructionOf: str | None = None, quote: str | None = None, agent: str | None = None) -> dict:
        return self._run(principal, "guidelines_save", {"kind": kind, "section": section, "language": language, "reason": reason,
                                                        "expectedCurrentVersionId": expectedCurrentVersionId, "onInstructionOf": onInstructionOf, "quote": quote, "agent": agent,
                                                        **_document_of(body, files, kind)})

    def quality_rubric_show(self, principal, *, type: str | None = None) -> dict:
        """The quality rubric in force for a Story type (its own, else the site-wide one), every rubric the site has written and the version-id a change must quote."""
        from .guidelines.document import GuidelineError
        from .guidelines.quality_rubric import KIND, read_quality_rubric
        from .guidelines.store import GuidelineStore

        story_type = self._story_type(type)
        store = GuidelineStore(self.client, self.document_files)
        try:
            found = read_quality_rubric(self.client, story_type, store)
            current = store.current_row(KIND, None)
        except GuidelineError as error:
            raise _errors().InvalidArgument(error.message, field="type") from error
        document = found["document"]
        return {"type": story_type, "rubric": found["text"], "scope": found["scope"], "siteWide": document.get("rubric"), "types": document.get("types") or {},
                "reference": found["reference"], "expectedCurrentVersionId": current["id"] if current else "none"}

    def quality_rubric_set(self, principal, *, text: str | None = None, reason: str, expectedCurrentVersionId: str, type: str | None = None, clear: bool = False,
                           onInstructionOf: str | None = None, quote: str | None = None, agent: str | None = None) -> dict:
        """Write the site-wide quality rubric, or one Story type's, as the next version of the ``quality-rubric`` guidelines (or remove one with ``clear``)."""
        from .guidelines.document import GuidelineError
        from .guidelines.quality_rubric import KIND, document_with
        from .guidelines.store import GuidelineStore

        exactly_one(("text", text), ("clear", True if clear else None))
        story_type = self._story_type(type)
        store = GuidelineStore(self.client, self.document_files)
        try:
            found = store.read(KIND)
        except GuidelineError as error:
            raise _errors().InvalidArgument(error.message, field="type") from error
        document = document_with(found["document"] if found else None, text=None if clear else text.strip(), story_type=story_type)
        saved = self._run(principal, "guidelines_save", {"kind": KIND, "document": document, "reason": reason, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                       "onInstructionOf": onInstructionOf, "quote": quote, "agent": agent})
        return {**saved, "type": story_type, "scope": "type" if story_type else "site"}

    @staticmethod
    def _story_type(raw: str | None) -> str | None:
        """The ``type`` argument checked as a Story type name (and against the site's own list where the site's projection.json can be read); None is the site-wide rubric."""
        from .story_types import checked_story_type

        if raw is None:
            return None
        try:
            return checked_story_type(raw)
        except ValueError as error:
            raise _errors().InvalidArgument(str(error), field="type") from error

    def guideline_check_draft(self, principal, *, body: str, kind: str = "writing", section: str | None = None, language: str | None = None, channel: str | None = None) -> dict:
        from .guidelines.document import GuidelineError, kind_spec
        from .guidelines.files import check_texts, load_texts
        from .guidelines.store import GuidelineStore

        try:
            if kind_spec(kind).form != "files":
                return self._not_checked(kind, f"{kind} guidelines are one document and have no rules a program can check; nothing was checked.")
            store = GuidelineStore(self.client, self.document_files)
            sets = [found["files"] for found in (store.read(kind, None), store.read(kind, section) if section else None) if found is not None]
        except GuidelineError as error:
            raise _errors().InvalidArgument(error.message, field="kind") from error
        if not sets:
            return self._not_checked(kind, f"This site has no {kind} guideline files, so nothing was checked.")
        guidelines = []
        for files in sets:
            loaded = load_texts(files)
            if loaded.problems:
                raise _errors().InvalidArgument(f"The stored {kind} guideline files are refused: " + "; ".join(f"{p.folder} {p.key} {p.message}".replace("  ", " ") for p in loaded.problems[:3]))
            guidelines += loaded.guidelines
        scopes = [*([f"section/{section}"] if section else []), *([f"channel/{channel}"] if channel else [])]
        return check_texts(guidelines, {"draft": body}, scopes=scopes, language=language)

    @staticmethod
    def _not_checked(kind: str, reason: str) -> dict:
        return {"checked": ["draft"], "guidelinesApplied": [], "findings": [], "notCheckedOffline": [{"guideline": kind, "reason": reason}], "summary": {"errors": 0, "warnings": 0}}

    def guideline_run_editorial_checks(self, principal, *, body: str, story: str | None = None, section: str | None = None, language: str | None = None) -> dict:
        from .editorial_commands import draft_check

        try:
            return draft_check(body, self._services(), story=story, section=section, language=language)
        except ValueError as error:
            raise _errors().InvalidArgument(str(error)) from error

    def guideline_check_announcement(self, principal, *, body: str, section: str | None = None, language: str | None = None) -> dict:
        from .editorial_commands import announcement_words_check

        try:
            return announcement_words_check(body, section, language, execute=self.client.graphql)
        except ValueError as error:
            raise _errors().InvalidArgument(str(error)) from error

    def guideline_suggest_rewrite(self, principal, *, body: str, findingId: str | None = None, select: str | None = None, note: str | None = None,
                                  story: str | None = None, section: str | None = None, language: str | None = None) -> dict:
        from .editorial_commands import suggest_options

        exactly_one(("finding-id", findingId), ("select", select))
        try:
            return suggest_options(body, self._services(), finding_id=findingId, select=select, note=note, story=story, section=section, language=language)
        except ValueError as error:
            raise _errors().InvalidArgument(str(error)) from error

    def guideline_check_version(self, principal, *, itemId: str) -> dict:
        from .editorial_commands import version_check

        try:
            return version_check(itemId, self.client.graphql, self.client)
        except ValueError as error:
            raise _errors().InvalidArgument(str(error), field="itemId") from error

    def guideline_dismiss_finding(self, principal, *, itemId: str, findingId: str, reason: str) -> dict:
        from datetime import datetime, timezone

        from .finding_dismissals import UnknownVersion, dismiss_on_version

        try:
            return dismiss_on_version(self.client, itemId, finding_id=findingId, reason=reason, by=principal.subject, kind="agent" if principal.is_agent else "person",
                                      at=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        except UnknownVersion as error:
            raise _errors().InvalidArgument(str(error), field="itemId") from error
        except ValueError as error:
            raise _errors().InvalidArgument(str(error), field="findingId") from error

    def guideline_list_languages(self, principal) -> dict:
        from .editorial_checks import settings_from
        from .editorial_commands import settings_revision
        from .language_serving import checked_serving, describe_serving

        store = self._services().store
        languages = settings_from(store)["languages"]
        try:
            checked_serving(languages)   # a stored setting that breaks a rule is refused, naming it
        except ValueError as error:
            raise _errors().InvalidArgument(str(error)) from error
        return {"languages": languages, "serving": describe_serving(languages), "revision": settings_revision(store)}

    def guideline_set_languages(self, principal, *, expectedRevision: str, enable: str | None = None, disable: str | None = None, setPublic: str | None = None,
                                setPrefix: str | None = None, setSlug: str | None = None, setSegment: str | None = None, auto: str | None = None,
                                autoAutomation: str | None = None, autoPublish: str | None = None, dryRun: bool | None = None) -> dict:
        from .editorial_checks import StaleLanguageSettings
        from .editorial_commands import _tags, language_edit, parse_segment_values, parse_tag_values, translation_counts

        try:
            edit = {"enable": _tags(enable, "--enable"), "disable": _tags(disable, "--disable"), "public": None if setPublic is None else split_list(setPublic) or [],
                    "prefixes": parse_tag_values(setPrefix, "--set-prefix") or None, "slugs": parse_tag_values(setSlug, "--set-slug") or None,
                    "segments": parse_segment_values(setSegment) or None,
                    "auto": {key: value for key, value in (("enabled", _on_off(auto)), ("automation", autoAutomation), ("publish", _on_off(autoPublish))) if value is not None}}
            return language_edit(self._services().store, edit, dry_run=bool(dryRun), expected_revision=expectedRevision,
                                 counts=lambda tags: translation_counts(tags, self.client))
        except StaleLanguageSettings as error:
            raise _errors().StaleRevision(str(error)) from error
        except ValueError as error:
            if isinstance(error, _errors().ToolError):
                raise
            raise _errors().InvalidArgument(str(error)) from error

    # --- the commands that name a folder on this machine ------------------------------------------------------------------------------------------

    def guideline_check_files(self, principal, *, dir: str, files: str, scopes: str | None = None, language: str | None = None) -> dict:
        from .guidelines import files as guideline_files

        paths = [Path(item) for item in files.split()]
        missing = [str(path) for path in paths if not path.is_file()]
        if missing:
            raise _errors().InvalidArgument(f"Not a file: {', '.join(missing)}.", field="files")
        wanted = split_list(scopes) or []
        for scope in wanted:
            if guideline_files._SCOPE.match(scope) is None or scope == "publication":
                raise _errors().InvalidArgument(f"{scope!r} is not a scope to add: use section/<id> or channel/<name>.", field="scopes")
        loaded = guideline_files.load_directory(Path(dir))
        if loaded.problems:
            raise _errors().InvalidArgument(f"The guidelines in {dir} are refused; fix them first: " + "; ".join(f"{p.folder} {p.key} {p.message}".replace("  ", " ") for p in loaded.problems[:3]), field="dir")
        result = guideline_files.check_files(loaded.guidelines, paths, scopes=wanted, language=language)
        return {"ok": result["summary"]["errors"] == 0, **result}

    @staticmethod
    def _read_directory(directory: str) -> dict[str, str]:
        from .guidelines import files as guideline_files

        path = Path(directory)
        if not path.is_dir():
            raise _errors().InvalidArgument(f"{directory} is not a folder.", field="dir")
        try:
            return guideline_files.read_directory(path)
        except ValueError as error:
            raise _errors().InvalidArgument(str(error), field="dir") from error

    def guideline_diff_files(self, principal, *, kind: str, dir: str, section: str | None = None, language: str | None = None) -> dict:
        return self._run(principal, "guidelines_diff", {"kind": kind, "section": section, "language": language, "files": self._read_directory(dir)})

    def guideline_save_files(self, principal, *, kind: str, dir: str, reason: str, expectedCurrentVersionId: str, section: str | None = None, language: str | None = None,
                             onInstructionOf: str | None = None, quote: str | None = None, agent: str | None = None) -> dict:
        return self._run(principal, "guidelines_save", {"kind": kind, "section": section, "language": language, "files": self._read_directory(dir), "reason": reason,
                                                        "expectedCurrentVersionId": expectedCurrentVersionId, "onInstructionOf": onInstructionOf, "quote": quote, "agent": agent})

    def guideline_export_files(self, principal, *, kind: str, dir: str, section: str | None = None, language: str | None = None, version: int | None = None) -> dict:
        from .guidelines import files as guideline_files

        found = self._run(principal, "guidelines_get", {"kind": kind, "section": section, "language": language, "version": version})
        files = found.get("files")
        if files is None:
            raise _errors().InvalidArgument(f"{kind} guidelines are one document, not guideline files; use guidelines show.", field="kind")
        try:
            guideline_files.write_directory(Path(dir), files)
        except (OSError, ValueError) as error:
            raise _errors().InvalidArgument(str(error), field="dir") from error
        return {"kind": kind, "dir": dir, "files": sorted(files), "itemId": found["itemId"], "versionNumber": found["versionNumber"], "contentHash": found["contentHash"]}

    # --- guidelines operator commands (legacy-routes slice) ---
    def guideline_editorial_context(self, principal, *, section: str | None = None, story: str | None = None, assignment: str | None = None, maxCharacters: int | None = None,
                                    withDesignSystem: bool | None = None) -> dict:
        from .editorial_context import resolve_editorial_context
        from .env import graphql_endpoint
        from .figures.design_system_bundle import attach

        try:
            pack = resolve_editorial_context(self.client, endpoint=getattr(self.client, "endpoint", None) or graphql_endpoint(), section_id=section, story_lineage_id=story,
                                             assignment_id=assignment, max_characters=maxCharacters or 0, include_visual_style=True, include_design_system=True, include_guidelines=True)
        except ValueError as error:
            raise _errors().InvalidArgument(str(error).splitlines()[0]) from error
        return attach(pack, self.client, withDesignSystem)   # the pack already points at a stored design system; the option adds it in full
    # --- end guidelines operator commands ---
