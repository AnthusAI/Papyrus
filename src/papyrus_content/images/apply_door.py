"""Apply, unapply and a Story save with pictures, from the command line and the hosted tools: one call to the site's image door (PPY-c0f89e, PPY-beea64).

``image_apply``, ``image_unapply`` and ``image_story_save`` run in the image function (``images/apply.py``, ``images/story_save.py``), which holds the rights to copy the file into the site's media and to save the Story's next
version. This side only asks, with the person's own token, and hands back the function's answer unchanged: the same envelope, the same refusals. The caller's declared provenance
rides in the input and is verified by the function against the token's sign-in client, as a Story save's is.
"""
from __future__ import annotations

import json
from typing import Any, Callable
from uuid import uuid4

from papyrus_content.story_provenance import current_provenance

from .handlers import Caller, Handler, ImageOperationError, Outcome

APPLY_OPERATIONS = ("image_apply", "image_unapply", "image_story_save")
IMAGE_WRITE_MUTATION = "mutation ImageWrite($op: String!, $input: AWSJSON, $requestId: ID!, $actorKind: String) { imageWrite(op: $op, input: $input, requestId: $requestId, actorKind: $actorKind) }"


def door_handlers(client_factory: Callable[[], Any]) -> dict[str, Handler]:
    def through_the_door(name: str) -> Handler:
        def handler(arguments: dict, caller: Caller) -> Outcome:
            payload = {**arguments, **({"provenance": current_provenance()} if current_provenance() is not None else {})}
            data = client_factory().graphql(IMAGE_WRITE_MUTATION, {"op": name, "input": json.dumps(payload), "requestId": caller.request_id or str(uuid4()), "actorKind": caller.kind})
            envelope = data.get("imageWrite")
            envelope = json.loads(envelope) if isinstance(envelope, str) else envelope
            if not isinstance(envelope, dict):
                raise ImageOperationError("service_unavailable", "The image service gave no answer.")
            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise ImageOperationError(error.get("code") or "service_unavailable", error.get("message"), retryable=error.get("retryable"), details=error.get("details"))
            return Outcome(envelope["result"], envelope.get("publication") or "", tuple(envelope.get("warnings") or ()))
        return handler

    return {name: through_the_door(name) for name in APPLY_OPERATIONS}
