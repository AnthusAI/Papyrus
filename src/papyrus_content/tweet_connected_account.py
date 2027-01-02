"""An embedded post read through the site's own connected X account, asked of the function that holds the connection (docs/embedded-posts.md).

Optional: without ``X_POST_READER`` in the environment, or without a connected X account on the site, there is no such reader."""
from __future__ import annotations

import json
import os
from typing import Any, Callable, Mapping

from .tweet_snapshot import FetchFailed

READER_FUNCTION_ENV = "X_POST_READER"


def connected_account_fetcher(environment: Mapping[str, str] | None = None, *, lambda_client: Any = None) -> Callable[[str], dict] | None:
    function_name = ((os.environ if environment is None else environment).get(READER_FUNCTION_ENV) or "").strip()
    if not function_name:
        return None

    def fetch(post_id: str) -> dict:
        client = lambda_client
        try:
            if client is None:
                import boto3

                client = boto3.client("lambda")
            response = client.invoke(FunctionName=function_name, InvocationType="RequestResponse", Payload=json.dumps({"task": "x-post-read", "postId": post_id}).encode("utf-8"))
            if response.get("FunctionError"):
                raise ValueError("the reader failed")
            answer = json.loads(response["Payload"].read())
        except Exception as error:   # noqa: BLE001 - a save never fails over an embedded post
            raise FetchFailed(f"the site's X connection did not answer ({type(error).__name__})") from None
        if not isinstance(answer, dict) or not isinstance(answer.get("post"), dict):
            raise FetchFailed(str((answer or {}).get("message") if isinstance(answer, dict) else "") or "the site's X connection gave no post")
        return answer["post"]

    return fetch
