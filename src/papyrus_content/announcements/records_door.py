"""The records door: how a plugin's own Lambda reaches the Announcement, Delivery, relation and attachment records (PPY-1e75aa).

Model access in the site's API is granted at the schema, to Amplify functions (``allow.resource(fn)``, ``functionGrants`` in ``amplify/data/schema.ts``). A plugin's Lambda is a stack of its
own and cannot be named there, so an IAM policy on its role would reach the API and the models would still refuse it. The newsletter plugin therefore does not call these models itself: it
invokes the site's ``content-actions`` function, which holds the grant, with the field ``recordsDoor`` and one request: a call of the authoring client, by name, with its arguments.

``handle`` is the function's side: it runs only the calls in ``METHODS``, only on the models in ``MODELS`` and the indexes in ``INDEXES``, and refuses anything else by name. ``DoorClient`` is
the plugin's side: the same calls the records code makes of the authoring client (``get_record``, ``create_record``, ``update_record``, ``update_record_if``, ``upsert``, ``list_by_index``,
``iterate_newest_first`` and the three attachment calls), sent through ``invoke``. ``Announcements`` and ``Deliveries`` run unchanged over it. Nothing here is a second way to write a
record: the writes are the authoring client's, in the function that is allowed to make them. A refusal or an error in the function reaches the caller as an exception.
"""
from __future__ import annotations

import itertools
from typing import Any, Callable, Iterator, Mapping

from .records import DECISION_MODEL, DELIVERY_MODEL

FIELD = "recordsDoor"
#: The only models the door touches: the two records and the two things that belong to them (the ``announces`` relation and a Delivery's files).
MODELS = (DECISION_MODEL, DELIVERY_MODEL, "SemanticRelation", "ModelAttachment")
INDEXES = (
    "announcementDecisionsByDedupeKey", "announcementDecisionsByState", "deliveriesByAnnouncement", "deliveriesByAccount", "deliveriesByDue", "semanticRelationsByObjectState",
    "semanticRelationsBySubjectState", "modelAttachmentsByOwnerRoleAndSortKey",
)
RECORD_METHODS = ("get_record", "create_record", "update_record", "update_record_if", "upsert")
INDEX_METHODS = ("list_by_index", "iterate_newest_first")
ATTACHMENT_METHODS = ("create_model_attachment_upload", "complete_model_attachment_upload", "create_model_attachment_download")
METHODS = (*RECORD_METHODS, *INDEX_METHODS, *ATTACHMENT_METHODS)
PAGE = 100


class DoorRefused(ValueError):
    """The request asks for a call, a model or an index the door does not open."""


def _index_allowed(name: str) -> bool:
    return name in INDEXES


def handle(client: Any, request: Mapping[str, Any], story_saver: Callable[..., None] | None = None) -> dict[str, Any]:
    """Run one call of the authoring client. ``request`` is ``{"method", "args", "kwargs"}``; the answer is ``{"result": ...}``. The one call that is not the client's is ``issueStorySave``
    (``issue_story_door``): the atomic write of an issue Story, which only the function that holds the Item tables can make; ``story_saver`` is that write."""
    method = request.get("method")
    args, kwargs = list(request.get("args") or []), dict(request.get("kwargs") or {})
    if method == "issueStorySave":
        if story_saver is None:
            raise DoorRefused("This function writes no issue Story through the records door.")
        story_saver(client, *args)
        return {"result": None}
    if method not in METHODS:
        raise DoorRefused(f"The records door has no call {method!r}.")
    if method in RECORD_METHODS and (not args or args[0] not in MODELS):
        raise DoorRefused(f"The records door does not open the model {args[0] if args else None!r}; it opens {', '.join(MODELS)}.")
    if method in INDEX_METHODS and (not args or not _index_allowed(str(args[0]))):
        raise DoorRefused(f"The records door does not open the index {args[0] if args else None!r}.")
    if method == "iterate_newest_first":
        skip, take = int(kwargs.pop("skip", 0)), min(int(kwargs.pop("take", PAGE)), PAGE)
        return {"result": list(itertools.islice(client.iterate_newest_first(*args, **kwargs), skip, skip + take))}
    return {"result": getattr(client, method)(*args, **kwargs)}


class DoorClient:
    """The authoring client's calls for the records models, sent through ``invoke(request) -> {"result": ...}`` (the plugin's invocation of the function)."""

    def __init__(self, invoke: Callable[[dict[str, Any]], Mapping[str, Any]]) -> None:
        self._invoke = invoke

    def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        return self._invoke({"method": method, "args": list(args), "kwargs": kwargs})["result"]

    def get_record(self, model: str, record_id: str) -> dict[str, Any] | None:
        return self._call("get_record", model, record_id)

    def create_record(self, model: str, record: dict[str, Any]) -> None:
        self._call("create_record", model, record)

    def update_record(self, model: str, record: dict[str, Any]) -> None:
        self._call("update_record", model, record)

    def update_record_if(self, model: str, record: dict[str, Any], condition: dict[str, Any]) -> bool:
        return bool(self._call("update_record_if", model, record, condition))

    def upsert(self, model: str, record: dict[str, Any]) -> str:
        return self._call("upsert", model, record)

    def list_by_index(self, index: str, key: str, **options: Any) -> list[dict[str, Any]]:
        return self._call("list_by_index", index, key, **options)

    def iterate_newest_first(self, index: str, key: str, **options: Any) -> Iterator[dict[str, Any]]:
        """Newest first, one page of the door at a time: the function reads lazily and the caller stops reading when it has what it needs."""
        skip = 0
        while True:
            page = self._invoke({"method": "iterate_newest_first", "args": [index, key], "kwargs": {**options, "skip": skip, "take": PAGE}})["result"]
            yield from page
            if len(page) < PAGE:
                return
            skip += PAGE

    def create_model_attachment_upload(self, attachment: dict[str, Any]) -> dict[str, Any]:
        return self._call("create_model_attachment_upload", attachment)

    def complete_model_attachment_upload(self, upload_id: str, attachment: dict[str, Any]) -> Any:
        return self._call("complete_model_attachment_upload", upload_id, attachment)

    def create_model_attachment_download(self, attachment_id: str) -> dict[str, Any]:
        return self._call("create_model_attachment_download", attachment_id)
