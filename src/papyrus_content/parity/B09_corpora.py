"""Work item B09, the corpus verbs: ``system corpora sync-from-cloud``, ``sync-to-cloud``, ``check-local`` and ``bootstrap-worker``, on the caller's own site sign-in through the admin door.

All four are for admins. None needs an AWS login: the storage side goes through ``door_ops/b09.py``, which holds the only S3 rights, and the site's records are read with the caller's token.
None of them is a local-only verb: each reads the corpus in storage (``check-local`` and ``bootstrap-worker`` read its catalog file there), so none is recorded ``local``.

* The sync verbs are a dry run unless ``--apply`` is given, and a dry run lists what would be added, what would be overwritten and what is unchanged, and writes nothing.
* A file whose content differs (the storage is not versioned, and a local file is lost the same way) is refused, listed, and nothing is written, unless ``--overwrite-changed`` is given.
  A sync never deletes: ``--delete`` and ``--force`` are gone, and no file is removed from storage or from the folder.
* The bucket is the site's own and the folder is the token's tenant's: ``--bucket`` and a bucket in the config's ``s3Prefix`` are not used to choose where to write.
* On the command line the local half is the corpus folder on this machine. Files travel by a signed address that lasts five minutes and serves one object. The hosted tools have no disk:
  ``sync-to-cloud`` takes the files as the text of ``--files`` (a JSON object of relative path to text, at most 1 MB, each file at most 100 KB and 300 KB a call to the door), and
  ``sync-from-cloud`` lists the corpus, and with ``--apply`` returns the next ``HOSTED_FILES_PER_CALL`` files from ``--after`` as a signed address each, with the text of those up to 50 KB
  under ``--json``. ``--include-analysis`` is as before; the ``analysis/`` folder is left out unless it is given.
* ``check-local`` and ``bootstrap-worker`` check the local folder only on the command line. On the hosted tools they say the local folder was not checked and judge the rest.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import os
import tempfile
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Iterator

from ..grammar.system import CORPUS_STATE_OPTIONS, VERBS as SYSTEM_VERBS
from ..options import normalize_string, parse_options
from ._admin_door_client import run_admin_operation
from ._staff_door_client import DoorActor, actor_of_call
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

SYNC_FROM_WORDS = "system corpora sync-from-cloud"
SYNC_TO_WORDS = "system corpora sync-to-cloud"
CHECK_WORDS = "system corpora check-local"
BOOTSTRAP_WORDS = "system corpora bootstrap-worker"
FILES_PER_DOOR_CALL = 50
INLINE_FILES_PER_DOOR_CALL = 20
INLINE_CALL_BYTES = 300_000
HOSTED_FILES_PER_CALL = 25
SECONDS_ON_THE_CONNECTOR = 24.0
SECONDS_FOR_ONE_TRANSFER = 120
LEFT_OUT_NAMES = (".DS_Store",)
ANALYSIS_FOLDER = "analysis"
TEXT = {"type": "string"}
SWITCH = {"type": "boolean"}


@dataclass(frozen=True)
class RunOfTheVerb:
    actor: DoorActor
    hosted: bool


_RUN: contextvars.ContextVar[RunOfTheVerb | None] = contextvars.ContextVar("papyrus_corpus_verb_run", default=None)


def _door(operation: str, fields: dict[str, str | None]) -> dict[str, Any]:
    from ..graphql_authoring import create_authoring_client

    client, _claims = create_authoring_client()
    return run_admin_operation(client, operation, fields, _RUN.get().actor)


def put_to_signed_link(address: str, headers: dict[str, str], source: Path | bytes) -> None:
    """The one place a file leaves for storage: a PUT to a signed address of five minutes."""
    body, size = (source, len(source)) if isinstance(source, bytes) else (source.open("rb"), source.stat().st_size)
    try:
        request = urllib.request.Request(address, data=body, method="PUT", headers={**headers, "Content-Length": str(size)})
        urllib.request.urlopen(request, timeout=SECONDS_FOR_ONE_TRANSFER).close()
    finally:
        if not isinstance(source, bytes):
            body.close()


def get_from_signed_link(address: str) -> bytes:
    with urllib.request.urlopen(address, timeout=SECONDS_FOR_ONE_TRANSFER) as response:
        return response.read()


def _digest_of(source: Path | bytes) -> dict[str, Any]:
    sha, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
    chunks = iter((source,)) if isinstance(source, bytes) else iter(lambda handle=source.open("rb"): handle.read(1 << 20), b"")
    for chunk in chunks:
        sha.update(chunk), md5.update(chunk)
        size += len(chunk)
    return {"sha256": sha.hexdigest(), "md5": md5.hexdigest(), "size": size}


def _batches(items: list, size: int) -> Iterator[list]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


def _segment_of(corpus: dict[str, Any]) -> str:
    from ..corpora import parse_s3_uri
    from ..corpus_storage_paths import corpus_storage_segment

    parsed = parse_s3_uri(corpus.get("s3Prefix"))
    parts = parsed["key"].strip("/").split("/") if parsed else []
    return parts[1] if len(parts) >= 2 and parts[0] == "corpora" else corpus_storage_segment(corpus["key"])


def _left_out(path: str, include_analysis: bool) -> bool:
    parts = path.split("/")
    return parts[-1] in LEFT_OUT_NAMES or (not include_analysis and ANALYSIS_FOLDER in parts[:-1])


def _folder_files(root: Path, include_analysis: bool) -> tuple[dict[str, Path], list[str]]:
    from ..door_ops.b09 import PATH_SEGMENT_PATTERN, MAXIMUM_PATH_CHARACTERS, MAXIMUM_PATH_DEPTH

    found, skipped = {}, []
    for directory, _folders, names in os.walk(root):
        for name in names:
            relative = (Path(directory) / name).relative_to(root).as_posix()
            if _left_out(relative, include_analysis):
                continue
            segments = relative.split("/")
            if len(relative) > MAXIMUM_PATH_CHARACTERS or len(segments) > MAXIMUM_PATH_DEPTH or not all(PATH_SEGMENT_PATTERN.fullmatch(segment) for segment in segments):
                skipped.append(relative)
            else:
                found[relative] = Path(directory) / name
    return dict(sorted(found.items())), sorted(skipped)


def _states_of(corpus_segment: str, digests: dict[str, dict[str, Any]]) -> dict[str, str]:
    states: dict[str, str] = {}
    for batch in _batches(list(digests), FILES_PER_DOOR_CALL):
        states.update(_door("corpora.compare", {"corpusKey": corpus_segment, "files": json.dumps({path: digests[path] for path in batch})})["results"])
    return states


def _remote_listing(corpus_segment: str, include_analysis: bool, after: str | None = None, *, one_page: bool = False) -> tuple[list[dict[str, Any]], bool]:
    files, truncated = [], False
    while True:
        page = _door("corpora.list", {"corpusKey": corpus_segment, "after": after})
        files.extend(entry for entry in page["files"] if not _left_out(entry["path"], include_analysis))
        truncated = page["truncated"]
        if one_page or not truncated or not page["files"]:
            return files, truncated
        after = page["files"][-1]["path"]


def _report(command: str, key: str, apply: bool, groups: dict[str, list[str]], unchanged: int, skipped: list[str], options: dict[str, Any], *, local: str | None = None,
            verbs: tuple[str, str]) -> None:
    """``groups`` holds ``add``, ``overwrite`` and ``changed`` paths; ``verbs`` is how each of the first two is worded for a dry run and for an applied run."""
    mode = "apply" if apply else "dry-run"
    if options.get("json"):
        print(json.dumps({"ok": True, "command": command, "corpusKey": key, "mode": mode, "add": groups["add"], "overwrite": groups["overwrite"], "changed": groups["changed"],
                          "unchanged": unchanged, "skippedNames": skipped}))
        return
    name = command.split(" ", 1)[1]
    print(f"corpora\t{name}\tcorpus\t{key}")
    print(f"corpora\t{name}\tmode\t{mode}")
    if local:
        print(f"corpora\t{name}\tlocal\t{local}")
    for group, label in (("add", verbs[0] if apply else f"would-{verbs[0]}"), ("overwrite", verbs[1] if apply else f"would-{verbs[1]}"), ("changed", "changed-refused")):
        for path in groups[group]:
            print(f"corpora\t{name}\t{label}\t{path}")
    for path in skipped:
        print(f"corpora\t{name}\tskipped-name\t{path}")
    print(f"corpora\t{name}\tunchanged\t{unchanged}")
    if groups["changed"]:
        print(f"corpora\t{name}\tnote\t{len(groups['changed'])} file(s) differ and are not touched without --overwrite-changed")


def _sorted_groups(states: dict[str, str], overwrite_changed: bool) -> tuple[dict[str, list[str]], int]:
    groups: dict[str, list[str]] = {"add": [], "overwrite": [], "changed": []}
    unchanged = 0
    for path, state in states.items():
        if state == "absent":
            groups["add"].append(path)
        elif state == "same":
            unchanged += 1
        else:
            groups["overwrite" if overwrite_changed else "changed"].append(path)
    return groups, unchanged


def _refuse_changed(command: str, groups: dict[str, list[str]]) -> None:
    if groups["changed"]:
        raise ValueError(f"{command} found {len(groups['changed'])} file(s) whose content differs, and the storage keeps no earlier version, so nothing was written. "
                         "Look at the list above, then add --overwrite-changed to replace them. Nothing is ever deleted.")


def _sync_options(flags: list[str], command: str) -> tuple[dict[str, Any], bool, bool, bool]:
    options = parse_options(flags)
    if options.get("apply") and options.get("dry-run"):
        raise ValueError(f"{command}: --apply and --dry-run cannot be given together. Without --apply it is a dry run.")
    if not normalize_string(options.get("corpus-key")):
        raise ValueError(f"{command} requires --corpus-key <key>.")
    return options, bool(options.get("apply")), bool(options.get("overwrite-changed")), bool(options.get("include-analysis"))


def _corpus_for_sync(options: dict[str, Any], run: RunOfTheVerb) -> dict[str, Any]:
    from ..steering import require_corpus_config, require_steering_config

    if run.hosted or (options.get("files") and not options.get("config")):
        if run.hosted and options.get("config"):
            raise ValueError("--config is a file on your machine, so it is for the command line only. The hosted tools name the corpus with --corpus-key.")
        return {"key": options["corpus-key"]}
    return require_corpus_config(require_steering_config(options.get("config")), options["corpus-key"], "--corpus-key")


def _files_given(options: dict[str, Any]) -> dict[str, bytes] | None:
    if not options.get("files"):
        return None
    given = json.loads(Path(options["files"]).read_text(encoding="utf-8"))
    if not isinstance(given, dict) or not all(isinstance(text, str) for text in given.values()):
        raise ValueError("--files is a JSON object of relative file path to the text of the file.")
    return {path: text.encode("utf-8") for path, text in given.items()}


def corpora_sync_to_cloud(flags: list[str]) -> None:
    from ..corpus_storage_paths import default_corpus_path

    command = "system corpora sync-to-cloud"
    options, apply, overwrite_changed, include_analysis = _sync_options(flags, command)
    run = _RUN.get()
    corpus = _corpus_for_sync(options, run)
    segment, given, skipped, local = _segment_of(corpus), _files_given(options), [], None
    if given is None:
        if run.hosted:
            raise ValueError("The hosted tools have no folder to read: give the files as the text of --files (a JSON object of relative path to text).")
        local = default_corpus_path(corpus)
        sources, skipped = _folder_files(Path(local), include_analysis)
    else:
        sources = given
    digests = {path: _digest_of(source) for path, source in sources.items()}
    groups, unchanged = _sorted_groups(_states_of(segment, digests) if digests else {}, overwrite_changed)
    if not apply:
        return _report(command, options["corpus-key"], False, groups, unchanged, skipped, options, local=local, verbs=("add", "overwrite"))
    if groups["changed"]:
        _print_applied(command, options, groups, unchanged, skipped, local)
        _refuse_changed(command, groups)
    wanted = [*groups["add"], *groups["overwrite"]]
    flag = "yes" if overwrite_changed else "no"
    if run.hosted or given is not None:
        for batch in _inline_batches(wanted, sources):
            answer = _door("corpora.put_inline", {"corpusKey": segment, "files": json.dumps({path: sources[path].decode("utf-8") for path in batch}), "overwriteChanged": flag})["files"]
            _require_written(command, answer)
    else:
        for batch in _batches(wanted, FILES_PER_DOOR_CALL):
            answer = _door("corpora.upload_links", {"corpusKey": segment, "files": json.dumps({path: digests[path] for path in batch}), "overwriteChanged": flag})["files"]
            _require_written(command, answer)
            for path in batch:
                put_to_signed_link(answer[path]["url"], answer[path]["headers"], sources[path])
    _report(command, options["corpus-key"], True, groups, unchanged, skipped, options, local=local, verbs=("added", "overwritten"))


def _print_applied(command: str, options: dict[str, Any], groups: dict[str, list[str]], unchanged: int, skipped: list[str], local: str | None) -> None:
    _report(command, options["corpus-key"], True, groups, unchanged, skipped, {**options, "json": False}, local=local, verbs=("added", "overwritten"))


def _inline_batches(paths: list[str], sources: dict[str, bytes]) -> Iterator[list[str]]:
    batch, total = [], 0
    for path in paths:
        size = len(sources[path])
        if size > 100_000:
            raise ValueError(f"The file {path} is larger than 100000 bytes, too large to send in a call. Send it from the command line, which reads the folder.")
        if batch and (len(batch) >= INLINE_FILES_PER_DOOR_CALL or total + size > INLINE_CALL_BYTES):
            yield batch
            batch, total = [], 0
        batch.append(path)
        total += size
    if batch:
        yield batch


def _require_written(command: str, answer: dict[str, Any]) -> None:
    refused = sorted(path for path, entry in answer.items() if entry["state"] in ("changed", "unverified"))
    if refused:
        raise ValueError(f"{command} stopped: the storage holds a different file for {', '.join(refused[:5])} that it will not replace without --overwrite-changed.")


def corpora_sync_from_cloud(flags: list[str]) -> None:
    from ..corpus_storage_paths import default_corpus_path

    command = "system corpora sync-from-cloud"
    options, apply, overwrite_changed, include_analysis = _sync_options(flags, command)
    run = _RUN.get()
    corpus = _corpus_for_sync(options, run)
    segment = _segment_of(corpus)
    if run.hosted:
        return _hosted_sync_from_cloud(command, options, apply, segment, include_analysis)
    local = default_corpus_path(corpus)
    remote, _ = _remote_listing(segment, include_analysis)
    root = Path(local)
    present = {entry["path"]: root / entry["path"] for entry in remote if (root / entry["path"]).is_file()}
    states = {entry["path"]: "absent" for entry in remote if entry["path"] not in present}
    states.update(_states_of(segment, {path: _digest_of(source) for path, source in present.items()}) if present else {})
    groups, unchanged = _sorted_groups(dict(sorted(states.items())), overwrite_changed)
    if not apply:
        return _report(command, options["corpus-key"], False, groups, unchanged, [], options, local=local, verbs=("add", "overwrite"))
    if groups["changed"]:
        _print_applied(command, options, groups, unchanged, [], local)
        _refuse_changed(command, groups)
    wanted = [*groups["add"], *groups["overwrite"]]
    for batch in _batches(wanted, FILES_PER_DOOR_CALL):
        links = _door("corpora.download", {"corpusKey": segment, "paths": json.dumps(batch)})["files"]
        for path in batch:
            body = get_from_signed_link(links[path]["url"])
            if links[path]["state"] != "present" or len(body) != links[path]["size"]:
                raise ValueError(f"{command} stopped: {path} did not arrive whole. Nothing else was changed; run it again.")
            _write_whole(root / path, body)
    _report(command, options["corpus-key"], True, groups, unchanged, [], options, local=local, verbs=("added", "overwritten"))


def _write_whole(target: Path, body: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".papyrus-sync-")
    try:
        with os.fdopen(handle, "wb") as written:
            written.write(body)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _hosted_sync_from_cloud(command: str, options: dict[str, Any], apply: bool, segment: str, include_analysis: bool) -> None:
    after = normalize_string(options.get("after"))
    listed, truncated = _remote_listing(segment, include_analysis, after, one_page=True)
    shown = listed[:HOSTED_FILES_PER_CALL] if apply else listed
    delivered: dict[str, Any] = {}
    if apply and shown:
        delivered = _door("corpora.download", {"corpusKey": segment, "paths": json.dumps([entry["path"] for entry in shown]), "inline": "yes" if options.get("json") else "no"})["files"]
    more = truncated or len(listed) > len(shown)
    next_after = shown[-1]["path"] if shown and more else None
    if options.get("json"):
        print(json.dumps({"ok": True, "command": command, "corpusKey": options["corpus-key"], "mode": "apply" if apply else "dry-run", "files": [
            {"path": entry["path"], "size": entry["size"], **({"url": delivered[entry["path"]]["url"], **({"text": delivered[entry["path"]]["text"]} if "text" in delivered[entry["path"]] else {})}
                                                                 if entry["path"] in delivered else {})} for entry in shown], "next": next_after}))
        return
    print(f"corpora\tsync-from-cloud\tcorpus\t{options['corpus-key']}")
    print(f"corpora\tsync-from-cloud\tmode\t{'apply' if apply else 'dry-run'}")
    for entry in shown:
        link = delivered.get(entry["path"], {}).get("url")
        print(f"corpora\tsync-from-cloud\t{'file' if apply else 'would-fetch'}\t{entry['path']}\t{entry['size']}" + (f"\t{link}" if link else ""))
    if next_after:
        print(f"corpora\tsync-from-cloud\tnext\t--after {next_after}")
    if apply:
        print("corpora\tsync-from-cloud\tnote\tThe hosted tools have no folder to write: each file is given as a signed address that lasts 5 minutes, and with --json the text of files up to 50000 bytes.")


def _status_of(corpus: dict[str, Any], graph_state: dict[str, Any], endpoint: str, catalog: dict[str, Any], segment: str, *, hosted: bool, force: bool) -> dict[str, Any]:
    """The answer of ``build_corpus_status``, with the storage side from the door's catalog read. The hosted tools do not look at a local folder, and say so."""
    from ..corpora import graph_corpus_summary, parse_s3_uri, read_local_corpus_catalog_summary
    from ..ids import knowledge_corpus_id

    corpus_id = knowledge_corpus_id(corpus)
    local = ({"exists": True, "path": "(not checked: the hosted tools have no folder)", "items": 0, "bytes": 0, "sha256": catalog["sha256"], "updatedAt": None, "checked": False}
             if hosted else read_local_corpus_catalog_summary(corpus))
    s3 = {"exists": catalog["exists"], "uri": f"corpora/{segment}/metadata/catalog.json", "items": catalog["items"], "bytes": catalog["bytes"], "sha256": catalog["sha256"], "updatedAt": None}
    graph = graph_corpus_summary(corpus, corpus_id, graph_state)
    parsed_prefix = parse_s3_uri(corpus.get("s3Prefix"))
    configured_bucket = parsed_prefix["bucket"] if parsed_prefix else None
    target_ok = bool(force or not configured_bucket or catalog["bucket"] == configured_bucket)
    issues = [issue for issue, present in (("wrong_bucket_for_endpoint", not target_ok), ("missing_local_catalog", not local["exists"]), ("missing_s3_catalog", not s3["exists"]),
                                           ("local_not_synced_to_s3", local["exists"] and s3["exists"] and local["sha256"] != s3["sha256"]),
                                           ("s3_not_registered_in_graphql", s3["exists"] and graph["references"]["total"] != s3["items"]),
                                           ("accepted_manifest_not_ready", graph["references"]["accepted"] == 0),
                                           ("missing_extracted_text", graph["references"]["accepted"] > 0 and graph["acceptedWithExtractedText"] < graph["references"]["accepted"])) if present]
    return {"key": corpus["key"], "corpusId": corpus_id, "role": corpus.get("role"), "localPath": corpus.get("path"), "s3Prefix": corpus.get("s3Prefix"),
            "target": {"endpoint": endpoint, "expectedBucket": catalog["bucket"], "configuredBucket": configured_bucket, "ok": target_ok}, "local": local, "s3": s3, "graph": graph,
            "issues": issues, "readiness": {"readyForWorker": not issues, "readyForGraphqlRegistration": target_ok and local["exists"] and s3["exists"] and local["sha256"] == s3["sha256"],
                                            "readyForAcceptedAnalysis": graph["references"]["accepted"] > 0 and graph["acceptedWithExtractedText"] == graph["references"]["accepted"]}}


def _statuses(flags: list[str], command: str) -> tuple[dict[str, Any], list[dict[str, Any]], str, str | None]:
    """The options, one status for each corpus asked for, the site's endpoint and the config's path."""
    from ..cli import load_corpus_graph_state
    from ..graphql_authoring import create_authoring_client
    from ..steering import require_steering_config, selected_corpus_configs

    options, run = parse_options(flags), _RUN.get()
    key = normalize_string(options.get("corpus-key"))
    if options.get("config"):
        steering = require_steering_config(options["config"])
        corpora, config_path = selected_corpus_configs(steering, key), steering["configPath"]
    elif key:
        corpora, config_path = [{"key": key}], None
    else:
        raise ValueError(f"{command} requires --config <steering.yml> or --corpus-key <key>.")
    client, _claims = create_authoring_client()
    graph_state, endpoint = load_corpus_graph_state(client), str(getattr(client, "endpoint", None) or "-")
    statuses = []
    for corpus in corpora:
        segment = _segment_of(corpus)
        catalog = _door("corpora.catalog", {"corpusKey": segment})
        statuses.append(_status_of(corpus, graph_state, endpoint, catalog, segment, hosted=run.hosted, force=bool(options.get("force"))))
    return options, statuses, endpoint, config_path


def corpora_check_local(flags: list[str]) -> None:
    from ..corpora import print_corpus_status

    options, statuses, endpoint, config_path = _statuses(flags, "system corpora check-local")
    payload = {"ok": all(status["readiness"]["readyForWorker"] for status in statuses), "command": "corpora status", "endpoint": endpoint,
               "expectedBucket": statuses[0]["target"]["expectedBucket"] if statuses else None, "configPath": config_path, "corpora": statuses}
    print(json.dumps(payload, indent=2)) if options.get("json") else print_corpus_status(payload)


def corpora_bootstrap_worker(flags: list[str]) -> None:
    from ..corpora import next_corpus_bootstrap_command, print_corpus_worker_bootstrap

    options, statuses, endpoint, config_path = _statuses(flags, "system corpora bootstrap-worker")
    hosted = _RUN.get().hosted
    for status in statuses:
        status["next"] = next_corpus_bootstrap_command({**status, "local": {**status["local"], "path": "<corpus folder>"}} if hosted else status)
    payload = {"ok": all(status["target"]["ok"] and status["local"]["exists"] for status in statuses), "command": "corpora worker-bootstrap", "endpoint": endpoint,
               "expectedBucket": statuses[0]["target"]["expectedBucket"] if statuses else None, "configPath": config_path, "corpora": statuses}
    print(json.dumps(payload, indent=2)) if options.get("json") else print_corpus_worker_bootstrap(payload)


FUNCTIONS = {SYNC_FROM_WORDS: corpora_sync_from_cloud, SYNC_TO_WORDS: corpora_sync_to_cloud, CHECK_WORDS: corpora_check_local, BOOTSTRAP_WORDS: corpora_bootstrap_worker}
SYNC_OPTIONS = {"corpus-key": TEXT, "config": TEXT, "include-analysis": SWITCH, "apply": SWITCH, "dry-run": SWITCH, "overwrite-changed": SWITCH, "json": SWITCH}
HELP = {
    SYNC_FROM_WORDS: "Copy a corpus from the site's storage to this machine, as the site's admin on their own sign-in. It is a dry run unless --apply is given, and lists the files it would add and "
                     "the files it would overwrite. A local file whose content differs is refused, with nothing written, unless --overwrite-changed is given; nothing is ever deleted. "
                     "On the hosted tools there is no folder: it lists the corpus, and with --apply gives the next 25 files from --after as a signed address each (5 minutes), with the text of "
                     "files up to 50 KB under --json.",
    SYNC_TO_WORDS: "Copy a corpus from this machine to the site's storage, as the site's admin on their own sign-in. It is a dry run unless --apply is given, and lists the files it would add and the "
                   "files it would overwrite. The storage keeps no earlier version, so a file whose content differs is refused, with nothing written, unless --overwrite-changed is given; nothing is "
                   "ever deleted. On the hosted tools give the files as --files-text, a JSON object of relative path to text (at most 1 MB, each file at most 100 KB).",
    CHECK_WORDS: "Check a corpus's local folder and its catalog in the site's storage against the steering config, as the site's admin on their own sign-in. On the hosted tools the local folder is "
                 "not checked: give the config as --config-text or name the corpus with --corpus-key.",
    BOOTSTRAP_WORDS: "Print what a worker needs to start on a corpus, as the site's admin on their own sign-in. On the hosted tools the local folder is not checked.",
}


def _moved(words: str):
    old = {verb.words: verb for verb in SYSTEM_VERBS if verb.cli_function}[words]
    sync = words in (SYNC_FROM_WORDS, SYNC_TO_WORDS)
    options = ({**SYNC_OPTIONS, **({"files": TEXT} if words == SYNC_TO_WORDS else {"after": TEXT})} if sync else {name: rule for name, rule in CORPUS_STATE_OPTIONS.items()})
    verb = replace(old, cli_function=f"{__name__}:{FUNCTIONS[words].__name__}", options=options, help=HELP[words],
                   examples=(f"papyrus {words} --corpus-key mom", f"papyrus {words} --corpus-key mom{' --apply' if sync else ''}"))
    files = {"files": "files"} if words == SYNC_TO_WORDS else {} if sync else {"config": "config"}
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=ADMIN, file_inputs=files), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        token = _RUN.set(RunOfTheVerb(actor_of_call(principal, arguments), getattr(staff, "through", None) != "cli"))
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _RUN.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(tuple(_moved(words) for words in FUNCTIONS))
