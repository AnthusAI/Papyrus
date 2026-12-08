"""Where a deleted Story leaves the search index.

The search slice owns the search document (``papyrus_content.search_document``) and provides ``remove_story(client, lineage_id)``. Until it exists
there is no search document to clean, and the hook says so instead of failing.
"""
from __future__ import annotations

import importlib
from typing import Any

SEARCH_DOCUMENT_MODULE = "papyrus_content.search_document"


def story_removed(client: Any, lineage_id: str) -> dict:
    """Remove the Story's search document. ``{"state": "no-search-document"}`` when this build has no search document."""
    try:
        module = importlib.import_module(SEARCH_DOCUMENT_MODULE)
    except ModuleNotFoundError as error:
        if error.name != SEARCH_DOCUMENT_MODULE:
            raise
        return {"state": "no-search-document"}
    return module.remove_story(client, lineage_id)
