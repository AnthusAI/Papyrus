"""The parts of a site that ``papyrus stories save-revision-from-files`` reaches with a person's sign-in (PPY-beea64), over the in-memory authoring fake.

``ImageFunctionSite`` is mixed into ``stories_bridge.SiteOverFake``. It adds what the real site has beside its data API: the upload slots of the attachment upload function (create,
the PUT, complete, abort), the private file storage behind them, the media bucket, and the image function behind the ``imageWrite`` mutation. ``imageWrite`` runs
``image_service.handle`` itself, with the function's own rights over this data, the bucket and a DynamoDB transaction that checks the conditions of the real one, for a
signed-in caller of the command line. Nothing here is a handler called directly.
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

STAMP = "2026-12-11T18:00:00Z"
CLIENTS = {"web": "web-client", "cli": "cli-client", "mcp": "mcp-client"}
FUNCTION_ENVIRONMENT = {"CURATION_WEB_CLIENT_ID": CLIENTS["web"], "CURATION_CLI_CLIENT_ID": CLIENTS["cli"], "CURATION_MCP_CLIENT_ID": CLIENTS["mcp"],
                        "PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_STORY_ACTIVITY_TABLE": "StoryActivity", "PAPYRUS_MEDIA_ASSET_TABLE": "MediaAsset", "PAPYRUS_MEDIA_BUCKET_NAME": "media-bucket"}


def _plain(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    return value


class MediaBucket:
    """The site's media bucket: ``objects`` maps a key to ``{"bytes", "type", "sha256"}``, and ``events`` lists every key the bucket announced (what wakes the renditions function)."""

    def __init__(self, objects: dict | None = None, events: list | None = None):
        self.objects = {} if objects is None else objects
        self.events = [] if events is None else events
        self.puts: list[str] = []

    def stored_sha256(self, key: str) -> str | None:
        return self.objects[key]["sha256"] if key in self.objects else None

    def put_new(self, key: str, data: bytes, media_type: str, sha256: str) -> None:
        from papyrus_content.images.apply import AlreadyStored

        if key in self.objects:
            raise AlreadyStored(key)
        self.objects[key] = {"bytes": bytes(data), "type": media_type, "sha256": sha256}
        self.puts.append(key)
        self.events.append(key)


class ClientTransactions:
    """DynamoDB's TransactWriteItems over the fake's Item and MediaAsset tables: every condition is checked and any failure cancels the whole write."""

    def __init__(self, client):
        self.client, self.activity = client, []

    def transact_write_items(self, TransactItems):  # noqa: N803 - boto3's name
        from papyrus_content.content_item_lifecycle import HEAD_STAGE_KEY_FIELD

        decode = TypeDeserializer().deserialize
        items = copy.deepcopy(self.client.tables.get("Item", {}))
        media = copy.deepcopy(self.client.tables.get("MediaAsset", {}))
        events: list[dict] = []

        def cancel():
            raise ClientError({"Error": {"Code": "TransactionCanceledException", "Message": "cancelled"}, "CancellationReasons": [{"Code": "ConditionalCheckFailed"}]}, "TransactWriteItems")

        for entry in TransactItems:
            kind, body = next(iter(entry.items()))
            table = body["TableName"]
            if kind == "Put" and table == "StoryActivity":
                events.append(_plain({key: decode(value) for key, value in body["Item"].items()}))
                continue
            if kind == "Put":
                row = _plain({key: decode(value) for key, value in body["Item"].items()})
                row.pop("__typename", None)
                for field in ("bodyIr", "metadata", "layout", "editorial"):
                    if isinstance(row.get(field), (dict, list)):
                        row[field] = json.dumps(row[field])
                target = media if table == "MediaAsset" else items
                if row["id"] in target:
                    cancel()
                target[row["id"]] = row
                continue
            values = {name: _plain(decode(value)) for name, value in (body.get("ExpressionAttributeValues") or {}).items()}
            row = items.get(_plain(decode(body["Key"]["id"])))
            if (row is None or row.get("versionState") not in (values[":current"], values[":draft"]) or row.get("lineageId") != values[":lineage"]
                    or row.get("updatedAt") != values[":updated"] or (row.get("tenantId") or None) != values.get(":tenant")):
                cancel()
            row.update(versionState=values[":superseded"], updatedAt=values[":now"])
            row.pop(HEAD_STAGE_KEY_FIELD, None)
        self.client.tables["Item"], self.client.tables["MediaAsset"] = items, media
        self.activity.extend(events)


class SiteFiles:
    """The private storage behind the upload slots: a file's bytes by its storage path, and its ModelAttachment row in the fake's table."""

    def __init__(self, site):
        self.site = site

    def put(self, attachment: dict, body: bytes) -> dict:
        from papyrus_content.upload_rules_fake import assert_owner_exists, assert_upload_accepted

        assert_upload_accepted(attachment)
        assert_owner_exists(attachment, list(self.site.client.tables.get("Item", {}).values()))
        self.site.client.tables.setdefault("ModelAttachment", {})[attachment["id"]] = copy.deepcopy(attachment)
        self.site.bodies[attachment["storagePath"]] = bytes(body)
        return attachment

    def get(self, attachment: dict) -> bytes | None:
        return self.site.bodies.get(attachment["storagePath"])


class ImageFunctionSite:
    """Mixed into the bridge's site. ``person_name`` is who the token names; ``slots`` lists every upload slot asked for, ``puts`` every file put to one."""

    def _init_image_function(self, *, objects: dict | None = None, events: list | None = None) -> None:
        self.bucket = MediaBucket(objects, events)
        self.bodies: dict[str, bytes] = {}
        self.slots: dict[str, dict] = {}
        self.slot_requests = 0
        self.puts: list[str] = []
        self.aborted: list[str] = []
        self.files = SiteFiles(self)
        self.transactions = ClientTransactions(self.client)

    # --- the data API, as the site answers it ---------------------------------------------------------------------------------------------------------
    def list_by_index(self, index, key, **options):
        rows = self.client.list_by_index(index, key, **options)
        if index == "knowledgeCorporaByRoleAndName" and key == "canonical" and not rows:   # the site's publication
            tenant = self.client.tenant_id
            return [{"id": "knowledge-corpus-site", "name": "Site", "role": "canonical", **({"tenantId": tenant} if tenant else {})}]
        return rows

    def create_record(self, model, record):
        """A row the site writes carries the backend's tenant, as the real client stamps it."""
        return self.client.create_record(model, self._prepared_payload(model, record))

    def _prepared_payload(self, model, record):
        tenant = self.client.tenant_id
        return {**record, **({"tenantId": tenant} if tenant and model in ("Item", "MediaAsset") else {})}

    # --- the attachment upload function and storage ---------------------------------------------------------------------------------------------------
    def create_model_attachment_upload(self, attachment):
        from papyrus_content.model_attachments import model_payload_storage_path
        from papyrus_content.upload_rules_fake import assert_owner_exists, assert_upload_accepted

        assert_upload_accepted(attachment)
        assert_owner_exists(attachment, list(self.client.tables.get("Item", {}).values()))
        self.slot_requests += 1
        path = model_payload_storage_path(attachment["ownerKind"], attachment["ownerId"], attachment["role"], attachment["filename"])
        upload_id = "model-attachment-upload-" + hashlib.sha256(json.dumps([attachment[key] for key in ("ownerId", "role", "filename", "mediaType", "byteSize", "sha256")]).encode()).hexdigest()[:32]
        self.slots[upload_id] = {**attachment, "storagePath": path}
        return {"ok": True, "uploadId": upload_id, "uploadUrl": f"https://storage.example/{path}?signed", "storagePath": path, "method": "PUT",
                "expiresAt": (datetime.now(timezone.utc) + timedelta(seconds=600)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "requiredHeaders": {"content-type": attachment["mediaType"], "content-length": str(attachment["byteSize"])}}

    def put(self, url, data, headers):
        path = url.split("storage.example/", 1)[1].split("?", 1)[0]
        slot = next(item for item in self.slots.values() if item["storagePath"] == path)
        assert headers.get("content-type") == slot["mediaType"] and int(headers.get("content-length", -1)) == len(data) == slot["byteSize"], "the storage service refused the PUT"
        self.bodies[path] = bytes(data)
        self.puts.append(path)

    def complete_model_attachment_upload(self, upload_id, attachment):
        slot = self.slots[upload_id]
        stored = self.bodies[slot["storagePath"]]
        assert len(stored) == slot["byteSize"] and hashlib.sha256(stored).hexdigest() == slot["sha256"]
        row = {**slot, "id": "model-attachment-" + slot["ownerId"] + "-" + slot["role"].replace("_", "-") + "-" + slot["sortKey"], "createdAt": STAMP, "updatedAt": STAMP}
        self.client.tables.setdefault("ModelAttachment", {})[row["id"]] = row
        return row

    def abort_model_attachment_upload(self, upload_id, attachment):
        slot = self.slots[upload_id]
        self.bodies.pop(slot["storagePath"], None)
        self.client.tables.get("ModelAttachment", {}).pop("model-attachment-" + slot["ownerId"] + "-" + slot["role"].replace("_", "-") + "-" + slot["sortKey"], None)
        self.aborted.append(upload_id)
        return {"ok": True, "uploadId": upload_id, "status": "aborted"}

    # --- the image function behind imageWrite ---------------------------------------------------------------------------------------------------------
    def image_write(self, variables: dict) -> dict:
        from papyrus_content.appsync_event import amplify_function_event
        from papyrus_content.image_service import handle
        from papyrus_content.images.apply_server import TransactionalStoryVersions

        for row in self.client.tables.get("Item", {}).values():   # the real store stamps every row it writes
            row.setdefault("updatedAt", row.get("versionCreatedAt") or STAMP)
        groups = ["editor"]
        name = getattr(self, "person_name", None) or self.actor.removesuffix(" via cli")   # the bridge's actor is the label a draft records; the token names the person
        identity = {"claims": {"sub": self.person or "editor-sub", "name": name, "aud": CLIENTS["cli"], "token_use": "id", "cognito:groups": groups}, "groups": groups}
        event = amplify_function_event("Mutation", "imageWrite", {key: variables.get(key) for key in ("op", "input", "requestId", "actorKind")}, identity)
        versions = TransactionalStoryVersions(self, self.transactions, item_table="Item", activity_table="StoryActivity", media_table="MediaAsset")
        answer = handle(event, env=FUNCTION_ENVIRONMENT, client_factory=lambda: self, files_factory=lambda client: self.files,
                        apply_collaborators={"placer": self.bucket, "versions": versions})
        return {"imageWrite": json.dumps(answer)}
