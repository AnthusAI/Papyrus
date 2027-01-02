"""The generation handlers on the signed-in lane: the person's own session reads and writes the backend, and spending still needs the site's approval.

Each call opens the signed-in person's authoring client and builds the real store (``ItemCandidateStore``) over it; the provider named by the site's settings is made at
that moment and reads its key only when a picture is requested. ``Generation`` refuses before any of that is used unless the site's image guidelines configure a model and
approve spending. Putting a picture on a Story is not done here: apply and unapply are one call to the site's image door (``apply_door``), where the function that holds the
media rights runs them. Tests pass fakes for every part.
"""
from __future__ import annotations

from typing import Any, Callable

from .candidate_store import ItemCandidateStore
from .generation import Generation
from .handlers import Caller, Handler, Outcome
from .image_function import run_in_image_function
from .profile_handlers import identify
from .providers import ImageProvider, openai_from_environment
from .uploads import PictureUploads
from .apply_door import door_handlers

OPERATION_METHODS = {"image_capabilities": "capabilities", "image_generate": "generate", "image_round_get": "round_get", "image_discard": "discard",
                    "image_candidate_get": "candidate_get", "image_select": "select"}
UPLOAD_METHODS = {"image_upload_create": "upload_create", "image_candidate_add": "candidate_add", "image_figure_add": "figure_add"}


def _default_client():
    from papyrus_content.graphql_authoring import create_authoring_client

    return create_authoring_client()[0]


def _default_providers() -> dict[str, ImageProvider]:
    return {"openai": openai_from_environment()}


def signed_in_generation_handlers(client_factory: Callable[[], Any] | None = None, providers: Callable[[], dict[str, ImageProvider]] | None = None,
                                  store_factory: Callable[[Any], Any] | None = None, rounds: Any = None) -> dict[str, Handler]:
    """``rounds`` is where a recorded round goes to be made (``round_wake.WakeRoundQueue``): the hosted tools hold no provider key, so they hand the round to the site's background runner."""
    def build(client: Any) -> Generation:
        store = store_factory(client) if store_factory else ItemCandidateStore(client)
        return Generation(client, store, {} if rounds is not None else (providers or _default_providers)(), rounds=rounds)

    def wrap(method: str) -> Handler:
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = (client_factory or _default_client)()
            return getattr(build(client), method)(arguments, identify(client, caller))
        return handler

    def wrap_upload(method: str) -> Handler:
        def handler(arguments: dict, caller: Caller) -> Outcome:
            client = (client_factory or _default_client)()
            if method == "candidate_add" and arguments.get("url"):
                return run_in_image_function(client, "image_candidate_add", arguments, identify(client, caller))
            store = store_factory(client) if store_factory else ItemCandidateStore(client)
            return getattr(PictureUploads(client, store), method)(arguments, identify(client, caller))
        return handler

    return {**{name: wrap(method) for name, method in OPERATION_METHODS.items()}, **{name: wrap_upload(method) for name, method in UPLOAD_METHODS.items()},
            **door_handlers(client_factory or _default_client)}
