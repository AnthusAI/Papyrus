"""Running an image operation in the image-service function from the command line or the hosted tools (PPY-24a00d).

Most image operations run where the person's own session is: the command line, or the tools function. One may not: fetching a picture from a web address. The fetch runs in the image function,
which has no private network to reach and a role that holds nothing but the site's own API and the candidate payloads; the tools function is for short reads and writes and has no outbound duty.
So the caller sends the operation through the ``imageWrite`` door with the person's own token, and the function runs it with the same handlers, as that person.

The door takes who is asking from the verified identity. What it cannot know is what the call came through (``cli`` or ``mcp``) and which agent declared itself, so the caller sends them in a
reserved ``declared`` entry of the input. It is a label a caller gives itself, as the agent declaration always is (``story_provenance.py``); it is never used to decide who may do what.
"""
from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from papyrus_content.story_provenance import current_provenance

from .handlers import Caller, ImageOperationError, Outcome

DECLARED_KEY = "declared"
THROUGH = ("cli", "mcp")
IMAGE_WRITE = ("mutation ImageWrite($op: String!, $input: AWSJSON, $requestId: ID!, $actorKind: String) "
               "{ imageWrite(op: $op, input: $input, requestId: $requestId, actorKind: $actorKind) }")


def declared_by(caller: Caller) -> dict:
    return {"through": caller.through, "provenance": current_provenance()}


def run_in_image_function(client: Any, name: str, arguments: dict, caller: Caller) -> Outcome:
    """Send one write operation through ``imageWrite`` and return its outcome, or raise the operation's own refusal."""
    sent = {key: value for key, value in arguments.items() if value is not None}
    answer = client.graphql(IMAGE_WRITE, {"op": name, "input": json.dumps({**sent, DECLARED_KEY: declared_by(caller)}), "requestId": str(uuid4()),
                                          "actorKind": "agent" if caller.kind == "agent" else "person"})["imageWrite"]
    envelope = json.loads(answer) if isinstance(answer, str) else answer
    if not envelope.get("ok"):
        error = envelope.get("error") or {}
        raise ImageOperationError(error.get("code") or "service_unavailable", error.get("message"), retryable=error.get("retryable"), details=error.get("details") or {})
    return Outcome(envelope["result"], envelope.get("publication") or "", tuple(envelope.get("warnings") or ()))
