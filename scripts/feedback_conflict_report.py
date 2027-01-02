"""Read-only report on the votes the lab refused with 409 "feedback identity has different content".

It reads feedback receipts and their delivery rows from the monitoring table and prints, for each refused vote, the request id and which parts differ from
the vote that row last sent: label, comment, item revision, classifier (binding) revision. It writes nothing and calls no service other than DynamoDB reads.

    python scripts/feedback_conflict_report.py --monitor-id <monitorId> [--monitor-id <monitorId> ...] [--table <table name>]

The table name defaults to the SSM parameter /papyrus/monitoring/table-name. A part an earlier receipt did not record is reported as null (unknown).
"""
import argparse
import json

import boto3
from boto3.dynamodb.conditions import Attr, Key

CONFLICT_DETAIL = "feedback identity has different content"
MONITORING_TABLE_PARAMETER = "/papyrus/monitoring/table-name"


def resolve_table_name(explicit_name):
    if explicit_name:
        return explicit_name
    return boto3.client("ssm").get_parameter(Name=MONITORING_TABLE_PARAMETER)["Parameter"]["Value"]


def refused_vote_receipts(table, monitor_id):
    receipts, start = [], None
    while True:
        arguments = {"KeyConditionExpression": Key("pk").eq(f"MONITOR#{monitor_id}") & Key("sk").begins_with("FB#"),
                     "FilterExpression": Attr("code").contains(CONFLICT_DETAIL)}
        if start:
            arguments["ExclusiveStartKey"] = start
        page = table.query(**arguments)
        receipts += page["Items"]
        start = page.get("LastEvaluatedKey")
        if not start:
            return receipts


def receipts_for_reference(table, monitor_id, reference_id, except_request_id):
    found, start = [], None
    while True:
        arguments = {"KeyConditionExpression": Key("pk").eq(f"MONITOR#{monitor_id}") & Key("sk").begins_with("FB#"),
                     "FilterExpression": Attr("referenceId").eq(reference_id) & Attr("requestId").ne(except_request_id)}
        if start:
            arguments["ExclusiveStartKey"] = start
        page = table.query(**arguments)
        found += [{key: item.get(key) for key in ("requestId", "outcome", "label", "curationStatus", "sentAt")} for item in page["Items"]]
        start = page.get("LastEvaluatedKey")
        if not start:
            return found


def receipts_in_other_monitors(table, monitor_id, reference_id):
    found, start = [], None
    while True:
        arguments = {"FilterExpression": Attr("sk").begins_with("FB#") & Attr("referenceId").eq(reference_id) & Attr("pk").ne(f"MONITOR#{monitor_id}")}
        if start:
            arguments["ExclusiveStartKey"] = start
        page = table.scan(**arguments)
        found += [{key: item.get(key) for key in ("pk", "requestId", "outcome", "label", "itemId", "itemRevision", "sentAt")} for item in page["Items"]]
        start = page.get("LastEvaluatedKey")
        if not start:
            return found


def known_difference(earlier, key, now):
    if earlier is None or key not in earlier:
        return None
    return earlier[key] != now


def report_one(table, monitor_id, router_config, receipt, look_in_other_monitors=False):
    delivery = table.get_item(Key={"pk": f"MONITOR#{monitor_id}", "sk": f"DELIV#{receipt['publicationId']}#{receipt['referenceId']}"}).get("Item") or {}
    earlier_id = delivery.get("feedbackRequestId")
    earlier = table.get_item(Key={"pk": f"MONITOR#{monitor_id}", "sk": f"FB#{earlier_id}"}).get("Item") if earlier_id else None
    current_binding = str((router_config.get("cyclotron") or {}).get("bindingRevision"))
    return {"monitorId": monitor_id, "requestId": receipt["requestId"], "publicationId": receipt["publicationId"], "referenceId": receipt["referenceId"],
            "refusedAt": receipt.get("sentAt"), "labelSent": receipt.get("label"), "hadEarlierSentVote": earlier is not None, "earlierRequestId": earlier_id,
            "labelChanged": known_difference(earlier, "label", receipt.get("label")),
            "commentChanged": (known_difference(earlier, "commentDigest", receipt.get("commentDigest")) if earlier and "commentDigest" in earlier
                               else known_difference(earlier, "explained", receipt.get("explained"))),
            "itemRevisionChanged": known_difference(earlier, "itemRevision", (delivery.get("source") or {}).get("revision")),
            "classifierRevisionChanged": str(delivery.get("bindingRevision")) != current_binding if delivery.get("bindingRevision") is not None else None,
            "deliveryRowFeedbackState": delivery.get("feedback"), "deliveryRowFeedbackAt": delivery.get("feedbackAt"),
            "otherReceiptsForThisReference": receipts_for_reference(table, monitor_id, receipt["referenceId"], receipt["requestId"]),
            **({"receiptsForThisReferenceInOtherMonitors": receipts_in_other_monitors(table, monitor_id, receipt["referenceId"])} if look_in_other_monitors else {}),
            "decidedUnderClassifierRevision": delivery.get("bindingRevision"), "classifierRevisionNow": current_binding}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--monitor-id", action="append", required=True)
    parser.add_argument("--table")
    parser.add_argument("--look-in-other-monitors", action="store_true", help="also scan the whole table, once per refused vote, for receipts of the same Reference under other monitors")
    arguments = parser.parse_args()
    table = boto3.resource("dynamodb").Table(resolve_table_name(arguments.table))
    for monitor_id in arguments.monitor_id:
        router_config = table.get_item(Key={"pk": f"MONITOR#{monitor_id}", "sk": "CONFIG#router"}).get("Item") or {}
        for receipt in refused_vote_receipts(table, monitor_id):
            print(json.dumps(report_one(table, monitor_id, router_config, receipt, arguments.look_in_other_monitors), default=str))


if __name__ == "__main__":
    main()
