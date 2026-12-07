"""Encrypted DynamoDB grant records with conditional updates."""
import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


OWNER_INDEX = "owner-index"


class DynamoGrantStore:
    def __init__(self, dynamodb, kms, table, key_id, site):
        self.dynamodb, self.kms, self.table, self.key_id, self.site = dynamodb, kms, table, key_id, site

    def _seal(self, key, value):
        plaintext = json.dumps(value, separators=(",", ":")).encode()
        if len(plaintext) > 65536:
            raise ValueError("Grant record too large")
        context = {"site": self.site, "grant": key}
        result = self.kms.generate_data_key(KeyId=self.key_id, KeySpec="AES_256", EncryptionContext=context)
        nonce = os.urandom(12)
        aad = json.dumps(context, sort_keys=True, separators=(",", ":")).encode()
        ciphertext = AESGCM(result["Plaintext"]).encrypt(nonce, plaintext, aad)
        return json.dumps({"key": base64.b64encode(result["CiphertextBlob"]).decode(),
                           "nonce": base64.b64encode(nonce).decode(),
                           "data": base64.b64encode(ciphertext).decode()}, separators=(",", ":"))

    def _item(self, key, value):
        item = {"pk": {"S": key}, "version": {"N": str(value["version"])},
                "expiresAt": {"N": str(value.get("storage_expiry", value["expires"]))}, "sealed": {"S": self._seal(key, value)}}
        if value.get("owner"):
            # Sparse owner index: only grant records carry these attributes (spent-refresh tombstones never do).
            item["owner"], item["approved"] = {"S": value["owner"]}, {"N": str(value["approved"])}
        return item

    @staticmethod
    def _conditional_failure(error):
        return getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException"

    def create(self, key, value):
        try:
            self.dynamodb.put_item(TableName=self.table, Item=self._item(key, value), ConditionExpression="attribute_not_exists(pk)")
            return True
        except Exception as error:
            if self._conditional_failure(error):
                return False
            raise

    def get(self, key):
        item = self.dynamodb.get_item(TableName=self.table, Key={"pk": {"S": key}}, ConsistentRead=True).get("Item")
        return None if item is None else self._open(key, item)

    def _open(self, key, item):
        envelope = json.loads(item["sealed"]["S"])
        context = {"site": self.site, "grant": key}
        data_key = self.kms.decrypt(KeyId=self.key_id, CiphertextBlob=base64.b64decode(envelope["key"], validate=True),
                                    EncryptionContext=context)["Plaintext"]
        aad = json.dumps(context, sort_keys=True, separators=(",", ":")).encode()
        plaintext = AESGCM(data_key).decrypt(base64.b64decode(envelope["nonce"], validate=True),
                                             base64.b64decode(envelope["data"], validate=True), aad)
        value = json.loads(plaintext)
        if value["version"] != int(item["version"]["N"]):
            raise ValueError("Grant version mismatch")
        return value

    def query_owner(self, owner, limit, cursor):
        """Newest first, one page. The opaque cursor is only accepted for the owner it was issued for."""
        request = {"TableName": self.table, "IndexName": OWNER_INDEX, "Limit": limit, "ScanIndexForward": False,
                   "KeyConditionExpression": "#o = :o", "ExpressionAttributeNames": {"#o": "owner"},
                   "ExpressionAttributeValues": {":o": {"S": owner}}}
        if cursor:
            try:
                start = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
                if set(start) != {"pk", "owner", "approved"} or start["owner"].get("S") != owner:
                    raise ValueError
            except (ValueError, TypeError, AttributeError, KeyError):
                raise ValueError("Invalid cursor")
            request["ExclusiveStartKey"] = start
        result = self.dynamodb.query(**request)
        rows = [(item["pk"]["S"], self._open(item["pk"]["S"], item)) for item in result.get("Items", [])]
        last = result.get("LastEvaluatedKey")
        return rows, (base64.urlsafe_b64encode(json.dumps(last, separators=(",", ":")).encode()).decode("ascii") if last else None)

    def replace(self, key, version, value):
        try:
            self.dynamodb.put_item(TableName=self.table, Item=self._item(key, value),
                                   ConditionExpression="#v = :v", ExpressionAttributeNames={"#v": "version"},
                                   ExpressionAttributeValues={":v": {"N": str(version)}})
            return True
        except Exception as error:
            if self._conditional_failure(error):
                return False
            raise

    @staticmethod
    def _spent_key(key, spent):
        return f"spent#{key}#{spent}"

    def is_spent(self, key, spent):
        return "Item" in self.dynamodb.get_item(TableName=self.table,
            Key={"pk": {"S": self._spent_key(key, spent)}}, ConsistentRead=True)

    def rotate(self, key, version, value, spent):
        grant = {"TableName": self.table, "Item": self._item(key, value),
                 "ConditionExpression": "#v = :v", "ExpressionAttributeNames": {"#v": "version"},
                 "ExpressionAttributeValues": {":v": {"N": str(version)}}}
        tombstone = {"TableName": self.table,
                     "Item": {"pk": {"S": self._spent_key(key, spent)}, "expiresAt": {"N": str(value["expires"])}},
                     "ConditionExpression": "attribute_not_exists(pk)"}
        try:
            self.dynamodb.transact_write_items(TransactItems=[{"Put": grant}, {"Put": tombstone}])
            return True
        except Exception as error:
            response = getattr(error, "response", {})
            if response.get("Error", {}).get("Code") == "TransactionCanceledException":
                reasons = response.get("CancellationReasons", [])
                codes = [reason.get("Code") for reason in reasons]
                if codes and all(code in ("None", "ConditionalCheckFailed", "TransactionConflict") for code in codes) and any(code in ("ConditionalCheckFailed", "TransactionConflict") for code in codes):
                    return False
            raise
