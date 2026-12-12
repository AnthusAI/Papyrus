"""Run the unified `papyrus stories ...` grammar over the in-memory authoring fake.

``SiteOverFake`` stands in for the site: it answers the GraphQL mutations the stories verbs send by running the library the site's functions run
(``story_operations.run_story_operation`` for ``storyCommand``, ``story_checklist.set_step`` for ``setStoryStep``, ``save_story_version`` for ``agentSaveStoryDraft``),
against the same ``FakeAuthoringClient`` the scenario seeded. ``run_stories`` parses a command line with the real grammar and runs it as an editor (the default) or as
an operator (``papyrus --auth iam``), and returns what the command printed.

Anything the bridge does not answer raises, so a scenario never silently talks to nothing. A scenario file may add answers with ``site.answers[<mutation name>] = fn``.
"""
from __future__ import annotations

import io
import json
import os
import shlex
from contextlib import ExitStack
from dataclasses import dataclass
from unittest.mock import patch

from features_backend.fixtures.folder_site import ImageFunctionSite
from papyrus_content import grammar_cli, story_checklist
from papyrus_content.command_runner import StaffReads
from papyrus_content.story_operations import Caller, Services, run_story_operation
from papyrus_content.story_reporting import story_versions

NOW = "2026-11-07T10:00:00.000000Z"
PERSON = "editor-sub"


@dataclass
class Ran:
    status: int
    out: str
    err: str

    @property
    def lines(self) -> list[list[str]]:
        return [line.split("\t") for line in self.out.splitlines()]

    @property
    def text(self) -> str:
        return self.out + self.err


class SiteOverFake(ImageFunctionSite):
    """The site over a fake authoring client. Other attributes (``get_record`` ...) are the fake's own, so library calls see the same rows. Its upload slots, media bucket and
    image function (``imageWrite``) are ``ImageFunctionSite``'s."""

    def __init__(self, client, *, lane: str = "newsroom-session", actor: str = "Editor", person: str | None = PERSON, services: Services | None = None,
                 bucket: dict | None = None, bucket_events: list | None = None):
        self.client = client
        self.lane, self.actor, self.person = lane, actor, person
        self.services = services or Services(clock=lambda: NOW)
        self.requests: list[tuple[str, dict]] = []
        self.answers: dict = {}
        self._init_image_function(objects=bucket, events=bucket_events)

    def __getattr__(self, name):
        return getattr(self.client, name)

    def graphql(self, query, variables=None):
        self.requests.append((query, variables))
        for name, answer in self.answers.items():
            if f"{name}(" in query:
                return {name: answer(variables) if callable(answer) else answer}
        if "storyCommand(" in query:
            sent = json.loads(variables["input"])
            result = run_story_operation(sent["operation"], sent["arguments"], self.client, Caller(self.actor, self.person, self.lane), self.services)
            return {"storyCommand": json.dumps(result, default=str)}
        if "agentSaveStoryDraft(" in query:
            return {"agentSaveStoryDraft": json.dumps(self._save_draft(json.loads(variables["input"])))}
        if "setStoryStep(" in query:
            return {"setStoryStep": json.dumps(self._set_step(json.loads(variables["input"])))}
        if "imageWrite(" in query:
            return self.image_write(variables)
        raise AssertionError(f"the bridge has no answer for: {query[:80]}")

    def _save_draft(self, arguments: dict) -> dict:
        """What the site's ``agentSaveStoryDraft`` does, without the DynamoDB transaction: the stale check, then a new version recorded as the caller's draft label."""
        from papyrus_content.story_reporting import save_story_version

        current = self.client.get_record("Item", arguments["expectedCurrentVersionId"])
        if not current or current.get("lineageId") != arguments["lineageId"] or current.get("versionState") != "current":
            raise ValueError("stale_version: The Story changed; reload it before saving.")
        front = arguments.get("frontMatter")
        if front is None:
            metadata = current.get("metadata") or {}
            front = (json.loads(metadata) if isinstance(metadata, str) and metadata else metadata).get("frontMatterYaml")
        record = save_story_version(self.client, arguments["lineageId"], front_matter_yaml=front, body_markus=arguments["body"], actor=self.actor,
                                    change_reason=arguments["reason"])
        return {"ok": True, "item": {"id": record["id"], "lineageId": arguments["lineageId"], "versionNumber": record["versionNumber"]}}

    def _set_step(self, arguments: dict) -> dict:
        agent = (arguments.get("agent") or "").strip()
        actor = {"kind": story_checklist.ACTOR_AGENT if agent else story_checklist.ACTOR_PERSON, "label": agent or self.actor, "sub": self.person}
        try:
            if not arguments.get("state"):
                row = story_checklist.add_note(self.client, arguments["lineageId"], arguments["stepKey"], arguments.get("note") or "", actor=actor)
            else:
                row = story_checklist.set_step(self.client, arguments["lineageId"], arguments["stepKey"], arguments["state"], actor=actor, reason=arguments.get("reason"),
                                               note=arguments.get("note"), evidence=arguments.get("evidence"),
                                               instruction={"person": arguments.get("onInstructionOf"), "quote": arguments.get("quote")}, now=NOW)
        except story_checklist.ChecklistError as error:
            return {"ok": False, "errors": [{"code": error.code or "checklist-rejected", "message": str(error), "line": None}]}
        return {"ok": True, "step": {"stepKey": row["stepKey"], "state": row["state"], "changedAt": row.get("changedAt")}}


class StaffOverFake(StaffReads):
    """The staff adapter reading the fake's rows directly instead of through GraphQL list queries."""

    def _story_versions(self, lineage_id):
        return [dict(row) for row in story_versions(self.client.client, lineage_id)]

    def _story_links(self, lineage_id):
        return {"links": None}

    def _story_schedule(self, lineage_id):
        return {"schedule": None}


def run_stories(site: SiteOverFake, line: str, *, operator: bool = False, body: str | None = None) -> Ran:
    """Run ``papyrus <line>`` through the grammar against ``site`` and return the exit status and what it printed. ``body`` is the Markdown a body verb reads from standard input."""
    out, err = io.StringIO(), io.StringIO()
    with ExitStack() as stack:
        environment = {"PAPYRUS_GRAPHQL_AUTH": "iam"} if operator else {"PAPYRUS_GRAPHQL_AUTH": "user"}
        stack.enter_context(patch.dict(os.environ, environment))
        stack.enter_context(patch.object(grammar_cli, "_staff", lambda client, verb: StaffOverFake(client)))
        # A file the command line puts to an upload slot goes to the site's storage, and the candidate catalog's files are the site's (no real network).
        stack.enter_context(patch.object(StaffReads, "put_picture", staticmethod(lambda url, data, headers: site.put(url, data, headers))))
        stack.enter_context(patch("papyrus_content.images.candidate_store.ModelAttachmentFiles", lambda client: site.files))
        # The site here has no sign-in registry to read the person's label from: the slot is asked for as the caller the grammar made.
        stack.enter_context(patch("papyrus_content.images.generation_binding.identify", lambda client, caller: caller))
        words = shlex.split(line)
        if body is not None:
            stack.enter_context(patch("sys.stdin", io.StringIO(body)))
            words += ["--body-file", "-"]
        try:
            status = grammar_cli.run(words, client=site, out=out, err=err)
        except ValueError as error:   # the main entry point turns a library refusal into one error line and exit status 1
            print(str(error), file=err)
            status = 1
    return Ran(status, out.getvalue(), err.getvalue())


def current_version_id(site: SiteOverFake, lineage: str) -> str:
    return next(row["id"] for row in story_versions(site.client, lineage) if row.get("versionState") == "current")


def save_revision_from_files(site: SiteOverFake, lineage: str, body: str, reason: str, *, images: str | None = None, extra: str = "", version_id: str | None = None) -> Ran:
    """Save the next version the way a signed-in ``papyrus stories save-revision-from-files`` does: quoting the version-id the Story is at now (or ``version_id``)."""
    line = f"stories save-revision-from-files {shlex.quote(lineage)} --version-id {version_id or current_version_id(site, lineage)} --reason {shlex.quote(reason)}"
    if images:
        line += f" --images {shlex.quote(images)}"
    return run_stories(site, f"{line} {extra}".strip(), body=body)


def run_as_agent(site: SiteOverFake, line: str, tool: str = "papyrus_write") -> Ran:
    """Run one command line through the hosted unified tool as an agent's session does (the principal is an agent), and return the answer as ``Ran``.
    A refusal comes back with status 1 and its message in ``err``."""
    from features_backend.fixtures.tool_session import call_tool as call_unified_tool
    from papyrus_content.command_runner import Principal, ToolError

    staff = StaffOverFake(site)
    staff.site_names = frozenset({"x"})
    principal = Principal("staff", "editor", is_agent=True)
    try:
        answer = call_unified_tool(principal, tool, {"command": line}, staff=staff)
    except ToolError as error:
        return Ran(1, "", f"{error.code}: {error.message}")
    if answer.get("ok") is False:
        error = answer.get("error") or {}
        return Ran(1, "", f"{error.get('code')}: {error.get('message')}")
    return Ran(0, json.dumps(answer.get("result"), default=str), "")


def quote(site: SiteOverFake, lineage: str) -> str:
    """The ``--version-id`` and ``--revision`` flags a write quotes: the Story's current version and the revision ``stories show`` prints for it."""
    from papyrus_content.command_runner import _revision

    row = next(row for row in story_versions(site.client, lineage) if row.get("versionState") == "current")
    return f"--version-id {row['id']} --revision {shlex.quote(_revision(row) or '')}"
