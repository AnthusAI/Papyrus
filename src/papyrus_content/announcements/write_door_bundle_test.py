"""The announcements write door runs in the image service function, which carries only the standard library, boto3 and papyrus_content (noDeps).
An approval through it must not import anything else: an earlier version imported the command line's login package and failed in production."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from papyrus_content.announcements.review_handlers import DOOR_WRITE_OPERATIONS

SOURCE = Path(__file__).resolve().parents[2]

PROBE = r'''
import json, sys
ALLOWED = set(sys.stdlib_module_names) | {"boto3", "botocore", "s3transfer", "jmespath", "dateutil", "urllib3", "six", "papyrus_content"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in ALLOWED and not name.startswith("_"):
            raise ModuleNotFoundError(f"No module named '{name}'")
sys.meta_path.insert(0, Block())
import papyrus_content.image_service as service
import papyrus_content.announcements.review_handlers as review_handlers
review_handlers._publication = lambda client: "publication"
class HeldDelivery:
    endpoint = None
    def get_record(self, model, record_id):
        return {"id": record_id, "state": "blocked", "blockedReason": "check failed", "textKey": "words", "version": 3, "revision": 4, "approval": "hard",
                "announcementId": "a", "channel": "x", "accountId": "1"}
    def update_record_if(self, model, payload, condition):
        return {**self.get_record(model, payload["id"]), **payload}
event = {"fieldName": "announcementsWrite", "identity": {"claims": {"email": "ada@example.test"}, "groups": ["admin"], "username": "ada"},
         "arguments": {"op": "announcements_delivery_review_set", "requestId": "r1", "actorKind": "agent",
                       "input": json.dumps({"delivery": "d1", "approval": "none", "onInstructionOf": "ada@example.test", "quote": "post it", "agent": "Claude"})}}
answer = service.handle(event, env={}, client_factory=lambda: HeldDelivery(), files_factory=lambda client: None)
print(json.dumps(answer))
'''


def test_an_approval_through_the_write_door_imports_only_what_the_image_service_carries():
    completed = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SOURCE)!r}); exec({PROBE!r})"], capture_output=True, text=True, timeout=60)
    assert '"ok": true' in completed.stdout, completed.stdout + completed.stderr
    assert "ada@example.test via cli (Claude)" in completed.stdout


EDIT_PATH = r'''
import sys
ALLOWED = set(sys.stdlib_module_names) | {"boto3", "botocore", "s3transfer", "jmespath", "dateutil", "urllib3", "six", "papyrus_content"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in ALLOWED and not name.startswith("_"):
            raise ModuleNotFoundError(f"No module named '{name}'")
sys.meta_path.insert(0, Block())
from papyrus_content.announcements.review_handlers import door_write_handlers
from papyrus_content.announcements import edit_handlers, delivery_versions, delivery_text, delivery_lock, deliveries
from papyrus_content import model_attachments
print(",".join(sorted(door_write_handlers(object()))))
'''


def test_the_word_edits_the_write_door_serves_import_only_what_the_image_service_carries():
    completed = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SOURCE)!r}); exec({EDIT_PATH!r})"], capture_output=True, text=True, timeout=60)
    assert "announcements_draft" in completed.stdout and "announcements_unlock" in completed.stdout, completed.stdout + completed.stderr


STATUS_PATH = r'''
import sys
ALLOWED = set(sys.stdlib_module_names) | {"boto3", "botocore", "s3transfer", "jmespath", "dateutil", "urllib3", "six", "papyrus_content"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in ALLOWED and not name.startswith("_"):
            raise ModuleNotFoundError(f"No module named '{name}'")
sys.meta_path.insert(0, Block())
from papyrus_content.announcements.list_handlers import with_client
from papyrus_content.announcements import handlers, operations, budget
print(",".join(sorted(with_client(object()))))
'''


def test_the_account_status_the_read_door_serves_imports_only_what_the_image_service_carries():
    completed = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SOURCE)!r}); exec({STATUS_PATH!r})"], capture_output=True, text=True, timeout=60)
    assert "announcements_account_status" in completed.stdout, completed.stdout + completed.stderr


VIEW_PATH = r'''
import sys
ALLOWED = set(sys.stdlib_module_names) | {"boto3", "botocore", "s3transfer", "jmespath", "dateutil", "urllib3", "six", "papyrus_content"}
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in ALLOWED and not name.startswith("_"):
            raise ModuleNotFoundError(f"No module named '{name}'")
sys.meta_path.insert(0, Block())
import papyrus_content.automation_view, papyrus_content.today
print("loaded")
'''


def test_the_automation_view_and_today_start_with_only_what_their_functions_carry():
    """The automation-view function (the automations overview, Today) carries the standard library, boto3 and papyrus_content. A PyYAML import reached
    through Today's announcement sends stopped it from starting on every site from 5.131.0."""
    completed = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SOURCE)!r}); exec({VIEW_PATH!r})"], capture_output=True, text=True, timeout=60)
    assert "loaded" in completed.stdout, completed.stdout + completed.stderr


# --- every operation the door serves, run for a person and for an agent, with only what the image service carries --------------------------------------------------
#
# The probes above import modules; they do not run an operation, and an operation imports more as it goes (a function-level import runs only when the line does). A withdrawal by the
# command line, which counts as an agent when an agent runs it, read a Story's YAML front matter and stopped on ``import yaml`` in production (PyYAML is not in the function), and
# a correction's judge imported the research module and everything under it. Here each operation of ``DOOR_WRITE_OPERATIONS`` runs on records seeded by the real code, in a process
# where an import of anything the function does not carry fails as it fails there, and no import error may come out.

OPERATIONS_PROBE = r'''
import json, sys
state = json.loads(sys.stdin.read())
ALLOWED = set(sys.stdlib_module_names) | {"boto3", "botocore", "s3transfer", "jmespath", "dateutil", "urllib3", "six", "papyrus_content"} | set(state["carried"])
class Block:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in ALLOWED and not name.startswith("_"):
            raise ModuleNotFoundError(f"No module named '{name}'", name=name)
sys.meta_path.insert(0, Block())
from papyrus_content.announcements.fakes import StoryRecordsBackend
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.announcements import review_handlers
from papyrus_content.images.handlers import Caller, ImageOperationError
backend = StoryRecordsBackend()
for model, rows in state["records"].items():
    backend.records.setdefault(model, {}).update(rows)
files = MemoryDeliveryFiles(backend)
files.texts.update(state["texts"])
from papyrus_content.announcements.fakes import memory_story_persist
from papyrus_content.list_cadence.store import ListState
class ListsHere:
    def read(self, tenant):
        return ListState(1, state["lists"])
class BudgetWithRoom:
    def clock(self):
        from datetime import datetime, timezone
        return datetime(2026, 12, 26, 14, 0, tzinfo=timezone.utc)

    def set_aside(self, run_id):
        pass

    def count(self, run_id, *, model_call_made):
        pass
handlers = review_handlers.door_write_handlers(backend, files, None, {"SITE_ORIGIN": "https://machines.example", "SITE_URLS_JSON": '{"style": "clean"}'},
                                            settings=lambda client: {"spacing": {"x#mom": 30}, "prices": {}}, account=lambda client: "mom", issue_persist=memory_story_persist(backend),
                                            lists=lambda client: ("mom", ListsHere()), check_budget=BudgetWithRoom())
caller = Caller(kind=state["caller"], subject="ada@example.test")
answers = {}
for operation in review_handlers.DOOR_WRITE_OPERATIONS:
    answers[operation] = []
    for arguments in state["calls"][operation]:
        try:
            handlers[operation](arguments, caller)
            answers[operation].append("ok")
        except ImageOperationError as refused:
            answers[operation].append("refused " + refused.code + ": " + refused.message)
        except BaseException as error:
            import traceback
            answers[operation].append(f"{type(error).__name__}: {error} @ " + " > ".join(f"{frame.filename.rsplit('/', 1)[-1]}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)[1:]))
print(json.dumps(answers))
'''


#: What each requirement of the image service function is imported as. A requirement not named here fails the test below until it is: say what the bundle carries.
IMPORT_NAMES = {"pyyaml": "yaml", "citeproc-py": "citeproc", "anthus-markus": "markusmd", "latex2mathml": "latex2mathml", "pillow": "PIL", "awscrt": "awscrt", "humanus": "humanus", "pypdf": "pypdf", "cryptography": "cryptography",
                "babel": "babel"}
REQUIREMENTS = SOURCE.parents[0] / "amplify" / "functions" / "image-service" / "requirements.txt"


def _closure(names: list[str]) -> set[str]:
    """The distributions the requirements install: each one and, from its own metadata, everything it requires, with the extras a requirement asks for (``pip install -t`` carries them into the bundle)."""
    from importlib import metadata

    def parse(requirement: str) -> tuple[str, set[str]]:
        head = re.split(r"[<>=!~; (]", requirement.strip(), maxsplit=1)[0]
        extras = set(re.findall(r"[A-Za-z0-9_.-]+", head[head.index("[") + 1:head.index("]")])) if "[" in head else set()
        return head.split("[")[0].lower().replace("_", "-"), {extra.lower() for extra in extras}

    found: dict[str, set[str]] = {}
    todo = [(name.lower().replace("_", "-"), set()) for name in names]
    while todo:
        name, extras = todo.pop()
        if name in found and extras <= found[name]:
            continue
        found[name] = found.get(name, set()) | extras
        try:
            requires = metadata.requires(name) or []
        except metadata.PackageNotFoundError:
            continue
        for requirement in requires:
            wanted = re.findall(r"extra == ['\"]([^'\"]+)['\"]", requirement)
            if wanted and not set(wanted) & found[name]:
                continue
            todo.append(parse(requirement.split(";")[0]))
    return set(found)


def carried_imports() -> list[str]:
    """The top-level modules the function's requirements install (``amplify/functions/image-service/requirements.txt``, which ``resource.ts`` bundles)."""
    names = [re.split(r"[<>=!~\[; ]", line.strip(), maxsplit=1)[0].lower() for line in REQUIREMENTS.read_text().splitlines() if line.strip() and not line.startswith("#")]
    from importlib import metadata

    carried = _closure(names)
    modules = {module for module, distributions in metadata.packages_distributions().items() if carried & {d.lower().replace("_", "-") for d in distributions}}
    return sorted({IMPORT_NAMES[name] for name in names} | modules)


def issue_calls(backend, announcements, deliveries, later: str, now: str) -> dict[str, list[dict]]:
    """An issue Story apiece for the issue operations (made by the real code: the assembler's issue, filled), so no operation changes what another reads."""
    from papyrus_content.announcements.assembly import Assembly, Pick
    from papyrus_content.announcements.fakes import story_documents
    from papyrus_content.list_cadence.settings import validate_document
    from papyrus_content.list_cadence.story_issue import make_issue

    from papyrus_content.announcements.decisions import Announcements
    from papyrus_content.announcements.deliveries import Deliveries

    documents = story_documents(backend)
    deliveries = Deliveries(backend, deliveries.files, documents=documents)
    announcements = Announcements(backend, deliveries)
    calls: dict[str, list[dict]] = {}
    for name in ("remove", "restore", "rewrite", "approve"):
        entry = validate_document({"schemaVersion": 1, "lists": {name: {
            "name": name.title(), "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
            "workingDocument": "story", "issueType": "roundup_issue", "template": "roundup", "agent": "assembler", "rung": "prepare"}}})["lists"][name]
        _, delivery, lineage = make_issue(announcements, entry, f"roundup:{name}:2026-W48", "prepare", later, list_id=name, account_id="mom", by="assembler", now=now, trigger="schedule")
        picks = [Pick(story=story, url=f"https://machines.example/{story}", blurb=f"[{story}](https://machines.example/{story}) About {story}.", stars=4) for story in ("tide-tables", "slow-water")]
        assembly = Assembly(versions=documents)
        assembly.fill(lineage, picks, by="assembler", now=now)
        if name == "restore":
            assembly.drop(lineage, "slow-water", replaces=int(documents.row(lineage)["version"]), by="ellie", reason="off topic", now=now)
        version = int(documents.row(lineage)["version"])
        calls[f"announcements_issue_{name}"] = [{
            "remove": {"issue": lineage, "replaces": version, "story": "slow-water", "reason": "off topic this week"},
            "restore": {"issue": lineage, "replaces": version, "story": "slow-water"},
            "rewrite": {"issue": lineage, "replaces": version, "story": "tide-tables", "blurb": "[tide-tables](https://machines.example/tide-tables) My own words."},
            "approve": {"issue": lineage}}[name]]
    return calls


def seeded_door_state() -> dict:
    """Records for each operation of the door to act on, made by the real code (which may import what the function does not carry): a Delivery apiece, so no operation changes what another reads."""
    from papyrus_content.announcements.decisions import Announcements
    from papyrus_content.announcements.deliveries import Deliveries, Plan
    from papyrus_content.announcements.delivery_versions import Versions
    from papyrus_content.announcements.delivery_lock import lock_at_time
    from papyrus_content.announcements.fakes import StoryRecordsBackend
    from papyrus_content.announcements.link_reads import StoryRef
    from papyrus_content.announcements.records import FAILED, SENT
    from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles

    now, later = "2026-11-20T10:00:00Z", "2026-11-20T10:30:00Z"
    backend = StoryRecordsBackend()
    files = MemoryDeliveryFiles(backend)
    deliveries = Deliveries(backend, files)
    announcements = Announcements(backend, deliveries)
    backend.add_story("live", stars=3, summary="What the Story is about.", body='## One\n\n::image{src="assets/a/one.png" alt="A box with a secret inside"}\n')
    backend.add_story("gone", stars=3, summary="What the Story was about.")
    backend.retire("gone")
    # The retired Story keeps its front matter beside the note of where it went, as a Story retired in the newsroom does.
    backend.items["gone-v1"]["metadata"] = json.dumps({"retiredInto": {"toLineageId": "other"}, "frontMatterYaml": "summary: What the Story was about.\n"})

    def delivery(name: str, story: str = "live", *, approval: str = "hard", mode: str = "automatic", channel: str = "x") -> str:
        plan = Plan(channel=channel, account_id="mom", approval=approval, approval_policy="test", text="First words.\n\nSecond words.", mode=mode, lock_at=later,
                    audience=["list-1"] if channel == "email" else ())
        made = announcements.announce(dedupe_key=name, kind="story", stories=[StoryRef(story, f"{story}-v1", 1)], plans=[plan], created_by="announce", trigger="test", release_at=later, now=now)
        return made.deliveries[0]["id"]

    ids = {name: delivery(name, "gone" if name == "withdraw" else "live", approval="soft" if name in ("review", "unlock") else "hard", mode="manual" if name == "manual" else "automatic",
                                          channel="email" if name == "correct_email" else "x")
           for name in ("withdraw", "release", "review", "retry", "recheck", "draft", "candidate", "pinned", "unlock", "manual", "correct", "correct_email", "schedule")}
    from papyrus_content.announcements import thread
    link = "https://machines.example/live?utm_source=x&utm_medium=social&utm_campaign=announcement"
    lead_picture = {"source": "assets/a/one.png", "sourceDark": None, "alt": "A box with a secret inside", "caption": ""}
    drafted = [thread.Post(thread.LEAD, "First words.", lead_picture), thread.Post(thread.LINK_POST, f"Second words.\n\n{link}")]
    plan = Plan(channel="x", account_id="thread", approval="hard", approval_policy="test", text=thread.words_of(drafted), lock_at=later, posts=thread.structure_of(drafted))
    ids["thread"] = announcements.announce(dedupe_key="thread", kind="story", stories=[StoryRef("live", "live-v1", 1)], plans=[plan], created_by="announce", trigger="test", release_at=later, now=now).deliveries[0]["id"]
    deliveries.finish(deliveries.get(ids["retry"]), FAILED, by="worker", note="failed", now=now)
    for name in ("correct", "correct_email"):
        deliveries.finish(deliveries.get(ids[name]), SENT, by="worker", note="sent", now=now)
    lock_at_time(deliveries, ids["unlock"], now=later)
    _, candidate = Versions(deliveries).add_candidate(ids["candidate"], text="Another way to say it.", by="announce", owner="machine", now=now)
    Versions(deliveries).save(ids["pinned"], replaces=1, text="Changed first words.\n\nSecond words.", by="ellie", owner="human", now=now)
    calls = {**issue_calls(backend, announcements, deliveries, later, now),
        "announcements_withdraw": [{"delivery": ids["withdraw"]}],
        "announcements_release": [{"delivery": ids["release"]}],
        "announcements_delivery_review_set": [{"delivery": ids["review"], "approval": "none"}],
        "announcements_retry": [{"delivery": ids["retry"]}],
        "announcements_recheck": [{"delivery": ids["recheck"]}],
        "announcements_resume_deliveries": [{"deliveries": [], "now": "2026-12-23T22:00:00Z"}],
        "announcements_draft": [{"delivery": ids["draft"], "replaces": 1, "text": "New first words.\n\nSecond words."}],
        "announcements_candidate_choose": [{"delivery": ids["candidate"], "candidate": candidate["id"], "replaces": 1}],
        "announcements_pinned_change": [{"delivery": ids["pinned"], "replaces": 2, "block": 1, "text": "Changed again."}],
        "announcements_unlock": [{"delivery": ids["unlock"], "lockAt": "2099-01-01T00:00:00Z", "releaseAt": "2099-01-01T00:10:00Z"}],
        "announcements_thread_save": [{"delivery": ids["thread"], "replaces": 1, "posts": [{"text": "A new first post.", "kind": "lead", "picture": lead_picture},
                                                                                         {"text": f"Second words.\n\n{link}", "kind": "link", "picture": None}]}],
        "announcements_schedule": [{"delivery": ids["schedule"], "at": "2099-01-01T00:00:00Z"}],
        "announcements_thread_start": [{"story": "live"}],
        "announcements_record_manual": [{"delivery": ids["manual"], "url": "https://x.com/mom/status/1"}],
        # An X post's facts are checked with the model (the judge); another channel's words are written as given, with the relation between the two Deliveries.
        "announcements_correct": [{"delivery": ids["correct"], "text": "Corrected first words."}, {"delivery": ids["correct_email"], "text": "Corrected first words."}],
    }
    from papyrus_content.list_cadence.settings import validate_document

    lists = validate_document({"schemaVersion": 1, "lists": {"weekly": {
        "name": "Weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": [], "tags": [], "minStars": 3},
        "workingDocument": "delivery", "template": "roundup", "agent": "assembler"}}})
    calls["announcements_lists_assemble"] = [{"list": "weekly"}]
    return {"records": backend.records, "texts": files.texts, "calls": calls, "lists": lists}


def run_door_operations(caller: str) -> dict[str, list[str]]:
    state = {**seeded_door_state(), "caller": caller, "carried": carried_imports()}
    completed = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(SOURCE)!r}); exec({OPERATIONS_PROBE!r})"], input=json.dumps(state), capture_output=True, text=True, timeout=120)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    return json.loads(completed.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("caller", ["person", "agent"])
def test_no_operation_the_write_door_serves_imports_what_the_image_service_does_not_carry(caller):
    answers = run_door_operations(caller)
    assert set(answers) == set(DOOR_WRITE_OPERATIONS)
    missing = {operation: answer for operation, found in answers.items() for answer in found if "ModuleNotFoundError" in answer or "ImportError" in answer}
    assert not missing, missing


def test_a_person_gets_every_operation_of_the_door_done():
    """The probe reaches the end of each operation: a refusal before the line that imports would let a missing module through."""
    answers = run_door_operations("person")
    judged = "This claim could not be checked"   # an X post's facts need the model, and the probe has no key: the judge answered nothing, so the claim stands unchecked (its first word, capitalised only by its place, is no name the Story lacks)
    assert {operation: found for operation, found in answers.items() if operation != "announcements_correct"} == {operation: ["ok"] for operation in DOOR_WRITE_OPERATIONS if operation != "announcements_correct"}, answers
    assert answers["announcements_correct"][0].startswith("refused checks_failed") and judged in answers["announcements_correct"][0] and answers["announcements_correct"][1] == "ok", answers
