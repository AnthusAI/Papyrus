"""The scheduled freshness check (PPY-2d24fe) through the content-actions handler, on moto's lock table: the event the schedule sends is answered
from the publish-job ledger, and the metric line the alarm watches is printed."""

from __future__ import annotations

import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import boto3
from moto import mock_aws

from papyrus_content.projection.freshness import waiting_since

HANDLER_PATH = Path(__file__).resolve().parents[3] / "amplify/functions/content-actions/handler.py"
specification = importlib.util.spec_from_file_location("content_actions_handler_freshness", HANDLER_PATH)
handler = importlib.util.module_from_spec(specification)
specification.loader.exec_module(handler)

TABLE = "papyrus-projection-locks"
BUCKET = "site-bucket"
ENVIRONMENT = {
    "AWS_DEFAULT_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_LAMBDA_FUNCTION_NAME": "content-actions",
    "PAPYRUS_PUBLICATION_KIND": "s3-projection", "PAPYRUS_SITE_BUCKET": BUCKET, "PAPYRUS_PROJECTION_LOCK_TABLE": TABLE,
}


class FreshnessCheckHandlerTest(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.dict("os.environ", ENVIRONMENT)
        patcher.start()
        self.addCleanup(patcher.stop)
        moto = mock_aws()
        moto.start()
        self.addCleanup(moto.stop)
        self.table = boto3.resource("dynamodb").create_table(
            TableName=TABLE, KeySchema=[{"AttributeName": "publication", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "publication", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST",
        )

    def run_check(self) -> tuple[dict, dict]:
        out = io.StringIO()
        with redirect_stdout(out):
            result = handler.handler({"projectionTask": {"task": "freshness-check"}})
        lines = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith("{") and "UnbuiltPublishMinutes" in line]
        self.assertEqual(len(lines), 1, out.getvalue())
        return result, lines[0]

    def test_a_quiet_site_reports_zero(self) -> None:
        result, line = self.run_check()
        self.assertTrue(result["ok"])
        self.assertEqual((result["unbuilt"], result["oldestMinutes"]), (0, 0.0))
        self.assertEqual((line["UnbuiltPublishMinutes"], line["UnbuiltPublishes"], line["FunctionName"]), (0.0, 0, "content-actions"))

    def test_a_story_waiting_in_the_queue_is_measured_from_its_request(self) -> None:
        import time

        requested = time.time() - 70 * 60
        self.table.put_item(Item={"publication": f"{BUCKET}#publish-queue", "items": {"story-1"}})
        self.table.put_item(Item={"publication": f"{BUCKET}#publish-job#story-1", "jobId": "j1", "itemId": "story-1", "state": "queued",
                                  "requestedAt": int(requested), "updatedAt": int(time.time())})
        result, line = self.run_check()
        self.assertEqual(result["unbuilt"], 1)
        self.assertGreaterEqual(line["UnbuiltPublishMinutes"], 69.9)
        self.assertEqual(line["freshness"]["waiting"][0]["itemId"], "story-1")

    def test_the_story_metric_ignores_the_background_pass_and_names_the_oldest_story(self) -> None:
        import time

        now = time.time()
        self.table.put_item(Item={"publication": f"{BUCKET}#publish-queue", "items": {"__item-pages__", "story-1"}})
        self.table.put_item(Item={"publication": f"{BUCKET}#publish-job#__item-pages__", "jobId": "p", "itemId": "__item-pages__", "state": "queued",
                                  "requestedAt": int(now - 120 * 60), "updatedAt": int(now - 120 * 60)})
        self.table.put_item(Item={"publication": f"{BUCKET}#publish-job#story-1", "jobId": "j1", "itemId": "story-1", "state": "queued",
                                  "requestedAt": int(now - 7 * 60), "updatedAt": int(now)})
        _result, line = self.run_check()
        self.assertGreaterEqual(line["UnbuiltPublishMinutes"], 119.9)
        self.assertEqual(line["UnbuiltStories"], 1)
        self.assertGreaterEqual(line["ItemPagesPassMinutes"], 119.9)
        self.assertTrue(6.9 <= line["UnbuiltStoryMinutes"] <= 7.5, line["UnbuiltStoryMinutes"])


class WaitingSinceTest(unittest.TestCase):
    def test_states(self) -> None:
        self.assertIsNone(waiting_since({"state": "done", "requestedAt": 1}))
        self.assertEqual(waiting_since({"state": "queued", "requestedAt": 10, "updatedAt": 50}), 10)
        self.assertEqual(waiting_since({"state": "queued", "requestedAt": 10, "startedAt": 30, "updatedAt": 40, "resumeAfter": "x"}), 40)
        self.assertEqual(waiting_since({"state": "running", "requestedAt": 10, "startedAt": 30, "updatedAt": 30}), 30)
        self.assertEqual(waiting_since({"state": "failed", "requestedAt": 10, "startedAt": 30, "finishedAt": 60}), 10)


if __name__ == "__main__":
    unittest.main()
