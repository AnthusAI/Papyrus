"""A site in memory for the specs of putting a picture on a Story (features_backend/stories/image-apply-signed-in.feature).

It is the site's data API, its storage and its image function together. The command line and the hosted tools reach it with the person's own session, exactly as they reach the
real site: every call goes through ``graphql``, and the ``imageWrite`` mutation runs ``image_service.handle`` (the image function) with the function's own rights over this data,
the media bucket and a DynamoDB transaction that checks the conditions of the real one. Nothing here is a handler called directly.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

from papyrus_content.appsync_event import amplify_function_event
from papyrus_content.image_service import default_client_factory, handle
from papyrus_content.images.apply_server import TransactionalStoryVersions
from papyrus_content.images.generation_fakes import FakePlacer
from papyrus_content.images.profile_fakes import FakeBackend
from papyrus_content.model_attachments import model_payload_storage_path
from papyrus_content.upload_rules_fake import assert_owner_exists, assert_upload_accepted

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


class ItemTransactions:
    """DynamoDB's TransactWriteItems over the site's Item and MediaAsset rows: every condition is checked and any failure cancels the whole write."""

    def __init__(self, backend):
        self.backend, self.activity, self.intervene = backend, [], None

    def transact_write_items(self, TransactItems):  # noqa: N803 - boto3's name
        if self.intervene:
            self.intervene()
        decode = TypeDeserializer().deserialize
        items = {row["id"]: copy.deepcopy(row) for row in self.backend.items}
        media = {row["id"]: copy.deepcopy(row) for row in self.backend.media_assets}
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
            if row is None or row.get("versionState") not in (values[":current"], values[":draft"]) or row.get("lineageId") != values[":lineage"] or row.get("updatedAt") != values[":updated"]:
                cancel()
            row.update(versionState=values[":superseded"], updatedAt=values[":now"])
            row.pop("headStageKey", None)
        known = {row["id"] for row in self.backend.items}
        self.backend.items = [items[row["id"]] for row in self.backend.items] + [row for key, row in items.items() if key not in known]
        self.backend.media_assets = list(media.values())
        self.activity.extend(events)


class PictureSite(FakeBackend):
    """The site: one publication's rows and files, the slots of the upload function, the media bucket and the image function behind ``imageWrite``."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.slots, self.aborted, self.lane, self.groups, self.person = {}, [], "mcp", ["editor"], "Edie Editor"
        self.placer, self.dynamodb, self.door_requests = FakePlacer(), ItemTransactions(self), []
        self.function_tenant_environment, self.picture_fetcher = None, None

    def _function_tenant(self):
        """The tenant the image function's own client takes from its environment (``PAPYRUS_TENANT_ID``), built by the function's real client factory; None when the environment names none."""
        environment = {key: value for key, value in os.environ.items() if key != "PAPYRUS_TENANT_ID"}
        environment.update({**FUNCTION_ENVIRONMENT, "PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", **self.function_tenant_environment})
        with patch.dict(os.environ, environment, clear=True):
            return default_client_factory(os.environ)().tenant_id

    def get_record(self, model, record_id):
        if model == "Item":
            return copy.deepcopy(next((row for row in self.items if row["id"] == record_id), None))
        return super().get_record(model, record_id)

    def _prepared_payload(self, model, record):
        return {**record, "tenantId": self.tenant_id}

    def list_by_index(self, index, key, **options):
        if index == "userIdentitiesByCognitoSub":
            return []
        return super().list_by_index(index, key, **options)

    def seed_story(self, lineage: str, *, body: str = "The council voted.", front_matter: str = "title: Budget\n") -> dict:
        row = self.add_story(lineage)
        row.update(bodyMarkus=body, updatedAt="2026-12-01T10:00:00Z", metadata=json.dumps({"frontMatterYaml": front_matter}), title="Budget", versionCreatedAt="2026-12-01T10:00:00Z")
        return row

    def current(self, lineage: str) -> dict:
        return next(row for row in self.items if row.get("lineageId") == lineage and row.get("versionState") == "current")

    def graphql(self, query, variables=None):
        assert "imageWrite(" in query, f"the site has no answer for: {query[:80]}"
        self.door_requests.append(variables)
        identity = {"claims": {"sub": "editor-sub", "name": self.person, "aud": CLIENTS[self.lane], "token_use": "id", "cognito:groups": self.groups}, "groups": self.groups}
        event = amplify_function_event("Mutation", "imageWrite", {key: variables.get(key) for key in ("op", "input", "requestId", "actorKind")}, identity)
        versions = TransactionalStoryVersions(self, self.dynamodb, item_table="Item", activity_table="StoryActivity", media_table="MediaAsset")
        site_tenant = self.tenant_id
        if self.function_tenant_environment is not None:
            self.tenant_id = self._function_tenant()
        try:
            answer = handle(event, env=FUNCTION_ENVIRONMENT, client_factory=lambda: self, files_factory=lambda client: self.document_files, picture_fetcher=self.picture_fetcher,
                            apply_collaborators={"placer": self.placer, "versions": versions})
        finally:
            self.tenant_id = site_tenant
        return {"imageWrite": json.dumps(answer)}

    def create_model_attachment_upload(self, attachment):
        assert_upload_accepted(attachment)
        assert_owner_exists(attachment, self.items)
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
        self.document_bodies[path] = bytes(data)

    def complete_model_attachment_upload(self, upload_id, attachment):
        slot = self.slots[upload_id]
        stored = self.document_bodies[slot["storagePath"]]
        assert len(stored) == slot["byteSize"] and hashlib.sha256(stored).hexdigest() == slot["sha256"]
        row = {**slot, "id": "model-attachment-" + slot["ownerId"] + "-" + slot["role"].replace("_", "-") + "-" + slot["sortKey"], "createdAt": STAMP, "updatedAt": STAMP}
        self.document_attachments = [item for item in self.document_attachments if item["id"] != row["id"]] + [row]
        self.attachments[row["id"]] = row
        return row

    def abort_model_attachment_upload(self, upload_id, attachment):
        self.document_bodies.pop(self.slots[upload_id]["storagePath"], None)
        self.aborted.append(upload_id)
        return {"ok": True, "uploadId": upload_id, "status": "aborted"}
