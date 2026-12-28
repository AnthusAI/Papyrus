"""Work item B09 on the admin door: a site's corpus files in its own storage, listed, compared, read and added to, for an admin who has no AWS login.

The function may read and add objects under the corpus folder and list that folder, and nothing else: no delete, and no other folder. The bucket is the backend's own, set in the
function's environment and never named by a caller. The folder is ``corpora/`` on a dedicated site and ``corpora/<tenant>/`` where the token's tenant is one of several; the tenant
comes from the verified token. A caller names a corpus key and paths inside it, and both are checked against a plain-name rule before a key is built, so no key outside the folder
and no ``..`` can be made.

The site's storage is not versioned, so an object that is replaced is gone. ``corpora.upload_links`` and ``corpora.put_inline`` therefore add a new file, skip a file whose
content already matches, and refuse a file whose content differs unless the call says ``overwriteChanged``. A file whose content cannot be established (an object with no recorded hash
that is too large to read here) counts as changed. A new file is written only if no object appeared meanwhile.

Files travel one of two ways. A signed address is for one object and for the one verb (a read or a write), and lasts ``LINK_SECONDS``. Inline text is for a caller with no disk: at most
``INLINE_FILE_BYTES`` for a file, ``INLINE_CALL_BYTES`` for a call, ``MAXIMUM_FILES_PER_CALL`` files for a call. A comparison reads at most ``READ_BUDGET_BYTES`` of objects.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Mapping

from ..catalog import catalog_items
from .door import ADMIN_DOOR, AUDIT_BUCKET_ENVIRONMENT_VARIABLE, READ, WRITE, DeclaredGrant, DoorCall, DoorOperation, DoorRefusal, TextField

LINK_SECONDS = 300
LISTING_PAGE_SIZE = 1000
MAXIMUM_FILES_PER_CALL = 50
MAXIMUM_INLINE_FILES_PER_CALL = 20
INLINE_FILE_BYTES = 50_000
INLINE_CALL_BYTES = 150_000
INLINE_UPLOAD_FILE_BYTES = 100_000
INLINE_UPLOAD_CALL_BYTES = 300_000
LINK_UPLOAD_FILE_BYTES = 500 * 1024 * 1024
READ_BUDGET_BYTES = 16 * 1024 * 1024
HASH_READ_FILE_BYTES = 2 * 1024 * 1024
CATALOG_FILE_BYTES = 5 * 1024 * 1024
LIST_OPERATION = "corpora.list"
COMPARE_OPERATION = "corpora.compare"
CATALOG_OPERATION = "corpora.catalog"
DOWNLOAD_OPERATION = "corpora.download"
UPLOAD_LINKS_OPERATION = "corpora.upload_links"
PUT_INLINE_OPERATION = "corpora.put_inline"
CORPUS_KEY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
PATH_SEGMENT_PATTERN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._@+=~-]{0,199}")
MAXIMUM_PATH_CHARACTERS = 500
MAXIMUM_PATH_DEPTH = 10
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")
MD5_PATTERN = re.compile(r"[0-9a-f]{32}")
MANIFEST_CHARACTERS = 120_000
CATALOG_PATH = "metadata/catalog.json"
HASH_METADATA_NAME = "sha256"
MISSING_CODES = ("404", "NoSuchKey", "NotFound")
WRITE_REFUSED_CODES = ("PreconditionFailed", "ConditionalRequestConflict", "412", "409")
NOT_READ = "The corpus storage could not be read. Nothing was changed. Try again later."


def corpus_store() -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client("s3", config=Config(signature_version="s3v4"))


def site_bucket() -> str:
    bucket = os.environ.get(AUDIT_BUCKET_ENVIRONMENT_VARIABLE, "")
    if not bucket:
        raise DoorRefusal("not_available", "This operation is not available on this site.")
    return bucket


def corpora_folder(call: DoorCall) -> str:
    """``corpora`` for a dedicated site and ``corpora/<tenant>`` for one tenant of a shared stack, the tenant being the token's."""
    if call.context.mode == "shared":
        if not call.context.tenant_id:
            raise DoorRefusal("not_authorized", "The token names no tenant, so no corpus folder is open to it.")
        return f"corpora/{call.context.tenant_id}"
    return "corpora"


def corpus_base(call: DoorCall) -> str:
    corpus_key = call.input["corpusKey"]
    if not CORPUS_KEY_PATTERN.fullmatch(corpus_key) or ".." in corpus_key:
        raise DoorRefusal("invalid_input", "corpusKey is a plain name of letters, digits, dots, hyphens and underscores.")
    return f"{corpora_folder(call)}/{corpus_key}/"


def checked_path(path: Any) -> str:
    if not isinstance(path, str) or not path or len(path) > MAXIMUM_PATH_CHARACTERS:
        raise DoorRefusal("invalid_input", "A file path is a relative path of plain names, at most 500 characters.")
    segments = path.split("/")
    if len(segments) > MAXIMUM_PATH_DEPTH or not all(PATH_SEGMENT_PATTERN.fullmatch(segment) for segment in segments):
        raise DoorRefusal("invalid_input", "A file path is a relative path of plain names: no empty part, no '.' or '..' part, no backslash, no folder deeper than 10.")
    return path


def parsed_object(text: str, what: str) -> dict[str, Any]:
    try:
        given = json.loads(text)
    except ValueError:
        raise DoorRefusal("invalid_input", f"{what} is not JSON.") from None
    if not isinstance(given, dict):
        raise DoorRefusal("invalid_input", f"{what} is a JSON object.")
    return given


def bounded_files(call: DoorCall, field_name: str, limit: int) -> dict[str, Any]:
    given = parsed_object(call.input[field_name], field_name)
    if not given or len(given) > limit:
        raise DoorRefusal("invalid_input", f"{field_name} names from 1 to {limit} files.")
    for path in given:
        checked_path(path)
    return given


def wanted_content(entry: Any) -> dict[str, Any]:
    if not isinstance(entry, dict) or set(entry) != {"sha256", "md5", "size"}:
        raise DoorRefusal("invalid_input", "Each file gives its sha256, md5 and size.")
    size = entry["size"]
    if not (isinstance(entry["sha256"], str) and SHA256_PATTERN.fullmatch(entry["sha256"]) and isinstance(entry["md5"], str) and MD5_PATTERN.fullmatch(entry["md5"])
            and isinstance(size, int) and not isinstance(size, bool) and 0 <= size <= LINK_UPLOAD_FILE_BYTES):
        raise DoorRefusal("invalid_input", f"Each file gives its sha256, its md5 and a size of at most {LINK_UPLOAD_FILE_BYTES} bytes.")
    return entry


def yes_or_no(call: DoorCall, name: str) -> bool:
    value = call.input.get(name, "no")
    if value not in ("yes", "no"):
        raise DoorRefusal("invalid_input", f"{name} is yes or no.")
    return value == "yes"


def error_code_of(error: Exception) -> str:
    from ..newsroom_hold_aws import error_code

    return str(error_code(error))


def stored_object(store: Any, bucket: str, key: str) -> dict[str, Any] | None:
    """The listing entry of exactly this key, or None. A listing answers the same whether the key is missing or the role may not read it, so absence is read from the listing."""
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        listed = store.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
    except (BotoCoreError, ClientError):
        raise DoorRefusal("not_reachable", NOT_READ) from None
    return next((entry for entry in listed.get("Contents", []) if entry["Key"] == key), None)


class ReadBudget:
    def __init__(self) -> None:
        self.left = READ_BUDGET_BYTES

    def take(self, size: int) -> bool:
        if size > HASH_READ_FILE_BYTES or size > self.left:
            return False
        self.left -= size
        return True


def content_state(store: Any, bucket: str, key: str, entry: Mapping[str, Any], wanted: Mapping[str, Any], budget: ReadBudget) -> str:
    """``same``, ``different`` or ``unknown``. A different size is different. The same content is shown by an equal single-part ETag (the content's md5), by the sha256 recorded when the
    object was written, or by reading a small object. An ETag that differs from the md5 proves nothing: a server-side encrypted object's ETag is not its md5."""
    from botocore.exceptions import BotoCoreError, ClientError

    if entry["Size"] != wanted["size"]:
        return "different"
    etag = str(entry.get("ETag", "")).strip('"')
    if "-" not in etag and etag == wanted["md5"]:
        return "same"
    try:
        recorded = (store.head_object(Bucket=bucket, Key=key).get("Metadata") or {}).get(HASH_METADATA_NAME)
        if recorded:
            return "same" if recorded == wanted["sha256"] else "different"
        if not budget.take(entry["Size"]):
            return "unknown"
        return "same" if hashlib.sha256(store.get_object(Bucket=bucket, Key=key)["Body"].read()).hexdigest() == wanted["sha256"] else "different"
    except (BotoCoreError, ClientError):
        raise DoorRefusal("not_reachable", NOT_READ) from None


def list_corpus(call: DoorCall) -> dict[str, Any]:
    from botocore.exceptions import BotoCoreError, ClientError

    base, bucket = corpus_base(call), site_bucket()
    arguments: dict[str, Any] = {"Bucket": bucket, "Prefix": base, "MaxKeys": LISTING_PAGE_SIZE}
    if "after" in call.input:
        arguments["StartAfter"] = f"{base}{checked_path(call.input['after'])}"
    try:
        page = corpus_store().list_objects_v2(**arguments)
    except (BotoCoreError, ClientError):
        raise DoorRefusal("not_reachable", NOT_READ) from None
    files = [{"path": entry["Key"][len(base):], "size": entry["Size"], "etag": str(entry.get("ETag", "")).strip('"')} for entry in page.get("Contents", []) if entry["Key"] != base]
    return {"files": files, "truncated": bool(page.get("IsTruncated"))}


def compare_corpus(call: DoorCall) -> dict[str, Any]:
    base, bucket, store, budget = corpus_base(call), site_bucket(), corpus_store(), ReadBudget()
    results = {}
    for path, entry in bounded_files(call, "files", MAXIMUM_FILES_PER_CALL).items():
        wanted = wanted_content(entry)
        stored = stored_object(store, bucket, base + path)
        results[path] = "absent" if stored is None else content_state(store, bucket, base + path, stored, wanted, budget)
    return {"results": results}


def catalog_of_corpus(call: DoorCall) -> dict[str, Any]:
    from botocore.exceptions import BotoCoreError, ClientError

    key, bucket, store = corpus_base(call) + CATALOG_PATH, site_bucket(), corpus_store()
    stored = stored_object(store, bucket, key)
    if stored is None:
        return {"bucket": bucket, "exists": False, "items": 0, "bytes": 0, "sha256": None}
    if stored["Size"] > CATALOG_FILE_BYTES:
        raise DoorRefusal("invalid_input", f"The catalog file is larger than {CATALOG_FILE_BYTES} bytes, too large to read here.")
    try:
        body = store.get_object(Bucket=bucket, Key=key)["Body"].read()
    except (BotoCoreError, ClientError):
        raise DoorRefusal("not_reachable", NOT_READ) from None
    try:
        items = len(catalog_items(json.loads(body.decode("utf-8"))))
    except ValueError:
        raise DoorRefusal("invalid_input", "The catalog file in storage is not valid JSON.") from None
    return {"bucket": bucket, "exists": True, "items": items, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}


def download_corpus_files(call: DoorCall) -> dict[str, Any]:
    from botocore.exceptions import BotoCoreError, ClientError

    base, bucket, store = corpus_base(call), site_bucket(), corpus_store()
    try:
        listed = json.loads(call.input["paths"])
    except ValueError:
        raise DoorRefusal("invalid_input", "paths is not JSON.") from None
    if not isinstance(listed, list) or not 0 < len(listed) <= MAXIMUM_FILES_PER_CALL:
        raise DoorRefusal("invalid_input", f"paths is a JSON list of from 1 to {MAXIMUM_FILES_PER_CALL} file paths.")
    inline_wanted, inline_left, files = yes_or_no(call, "inline"), INLINE_CALL_BYTES, {}
    for path in listed:
        key = base + checked_path(path)
        stored = stored_object(store, bucket, key)
        if stored is None:
            files[path] = {"state": "absent"}
            continue
        answer: dict[str, Any] = {"state": "present", "size": stored["Size"], "url": store.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=LINK_SECONDS)}
        if inline_wanted and stored["Size"] <= min(INLINE_FILE_BYTES, inline_left):
            try:
                text = store.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
            except UnicodeDecodeError:
                text = None
            except (BotoCoreError, ClientError):
                raise DoorRefusal("not_reachable", NOT_READ) from None
            if text is not None:
                answer["text"], inline_left = text, inline_left - stored["Size"]
        files[path] = answer
    return {"files": files, "linkSeconds": LINK_SECONDS}


def write_decision(store: Any, bucket: str, key: str, wanted: Mapping[str, Any], overwrite_changed: bool, budget: ReadBudget) -> str:
    """``new``, ``unchanged``, ``overwrite`` (allowed by the call) or ``changed`` and ``unverified`` (refused)."""
    stored = stored_object(store, bucket, key)
    if stored is None:
        return "new"
    state = content_state(store, bucket, key, stored, wanted, budget)
    if state == "same":
        return "unchanged"
    if overwrite_changed:
        return "overwrite"
    return "changed" if state == "different" else "unverified"


def upload_links(call: DoorCall) -> dict[str, Any]:
    base, bucket, store, budget = corpus_base(call), site_bucket(), corpus_store(), ReadBudget()
    overwrite_changed, answers = yes_or_no(call, "overwriteChanged"), {}
    for path, entry in bounded_files(call, "files", MAXIMUM_FILES_PER_CALL).items():
        wanted = wanted_content(entry)
        state = write_decision(store, bucket, base + path, wanted, overwrite_changed, budget)
        answer: dict[str, Any] = {"state": state}
        if state in ("new", "overwrite"):
            headers = {f"x-amz-meta-{HASH_METADATA_NAME}": wanted["sha256"], **({"If-None-Match": "*"} if state == "new" else {})}
            parameters = {"Bucket": bucket, "Key": base + path, "Metadata": {HASH_METADATA_NAME: wanted["sha256"]}, **({"IfNoneMatch": "*"} if state == "new" else {})}
            answer.update(url=store.generate_presigned_url("put_object", Params=parameters, ExpiresIn=LINK_SECONDS, HttpMethod="PUT"), headers=headers)
        answers[path] = answer
    return {"files": answers, "linkSeconds": LINK_SECONDS}


def put_inline_files(call: DoorCall) -> dict[str, Any]:
    from botocore.exceptions import BotoCoreError, ClientError

    base, bucket, store, budget = corpus_base(call), site_bucket(), corpus_store(), ReadBudget()
    overwrite_changed, answers, total = yes_or_no(call, "overwriteChanged"), {}, 0
    given = bounded_files(call, "files", MAXIMUM_INLINE_FILES_PER_CALL)
    contents = {}
    for path, text in given.items():
        if not isinstance(text, str):
            raise DoorRefusal("invalid_input", "Each inline file is text.")
        contents[path] = text.encode("utf-8")
        total += len(contents[path])
        if len(contents[path]) > INLINE_UPLOAD_FILE_BYTES or total > INLINE_UPLOAD_CALL_BYTES:
            raise DoorRefusal("invalid_input", f"Inline files are at most {INLINE_UPLOAD_FILE_BYTES} bytes each and {INLINE_UPLOAD_CALL_BYTES} bytes in a call. Send larger files from the command line.")
    for path, body in contents.items():
        wanted = {"sha256": hashlib.sha256(body).hexdigest(), "md5": hashlib.md5(body).hexdigest(), "size": len(body)}
        state = write_decision(store, bucket, base + path, wanted, overwrite_changed, budget)
        if state in ("new", "overwrite"):
            try:
                store.put_object(Bucket=bucket, Key=base + path, Body=body, Metadata={HASH_METADATA_NAME: wanted["sha256"]}, **({"IfNoneMatch": "*"} if state == "new" else {}))
            except ClientError as error:
                if error_code_of(error) not in WRITE_REFUSED_CODES:
                    raise DoorRefusal("not_reachable", NOT_READ) from None
                state = "changed"
            except BotoCoreError:
                raise DoorRefusal("not_reachable", NOT_READ) from None
        answers[path] = {"state": state}
    return {"files": answers}


LIST_GRANT = DeclaredGrant("s3:ListBucket", "corpus-listing")
READ_GRANT = DeclaredGrant("s3:GetObject", "corpus-files-read")
WRITE_GRANT = DeclaredGrant("s3:PutObject", "corpus-files-write")
CORPUS_KEY_FIELD = TextField(required=True, max_length=100)
FILES_FIELD = TextField(required=True, max_length=MANIFEST_CHARACTERS)
OVERWRITE_FIELD = TextField(max_length=3)

OPERATIONS = (
    DoorOperation(
        name=LIST_OPERATION, door=ADMIN_DOOR, summary="List the files of one corpus in the site's storage, a page at a time.", handler=list_corpus, effect=READ,
        input_rule={"corpusKey": CORPUS_KEY_FIELD, "after": TextField(max_length=MAXIMUM_PATH_CHARACTERS)}, grants=(LIST_GRANT,)),
    DoorOperation(
        name=COMPARE_OPERATION, door=ADMIN_DOOR, summary="Say whether named files of a corpus are absent from storage or hold the same content as given.", handler=compare_corpus, effect=READ,
        input_rule={"corpusKey": CORPUS_KEY_FIELD, "files": FILES_FIELD}, grants=(LIST_GRANT, READ_GRANT)),
    DoorOperation(
        name=CATALOG_OPERATION, door=ADMIN_DOOR, summary="Read the catalog file of one corpus in storage: whether it exists, its size, hash and item count.", handler=catalog_of_corpus,
        effect=READ, input_rule={"corpusKey": CORPUS_KEY_FIELD}, grants=(LIST_GRANT, READ_GRANT)),
    DoorOperation(
        name=DOWNLOAD_OPERATION, door=ADMIN_DOOR, summary="Give a signed address, and for small text files the text, of named files of a corpus.", handler=download_corpus_files, effect=READ,
        input_rule={"corpusKey": CORPUS_KEY_FIELD, "paths": FILES_FIELD, "inline": OVERWRITE_FIELD}, grants=(LIST_GRANT, READ_GRANT)),
    DoorOperation(
        name=UPLOAD_LINKS_OPERATION, door=ADMIN_DOOR, summary="Give a signed address to add each named file to a corpus; a changed file is refused unless overwriteChanged is yes.",
        handler=upload_links, effect=WRITE, input_rule={"corpusKey": CORPUS_KEY_FIELD, "files": FILES_FIELD, "overwriteChanged": OVERWRITE_FIELD}, grants=(LIST_GRANT, READ_GRANT, WRITE_GRANT)),
    DoorOperation(
        name=PUT_INLINE_OPERATION, door=ADMIN_DOOR, summary="Add small text files, sent in the call, to a corpus; a changed file is refused unless overwriteChanged is yes.",
        handler=put_inline_files, effect=WRITE, input_rule={"corpusKey": CORPUS_KEY_FIELD, "files": FILES_FIELD, "overwriteChanged": OVERWRITE_FIELD},
        grants=(LIST_GRANT, READ_GRANT, WRITE_GRANT)),
)
