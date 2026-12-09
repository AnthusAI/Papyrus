"""Build the search document once, when a deploy finds it absent (the post-deploy step of a site that wires it).

``stories list/search`` and ``references list/search`` answer from the document and, until the rebuild's marker (``built.json``) exists, say search is not built. A site
whose document was wired but never built was therefore unsearchable until an operator ran ``papyrus system search-document rebuild --write``. The deploy now asks
(:func:`ensure_search_document`, one read of the marker) and, when it is missing, starts the same rebuild in the background (:func:`build_search_document`); once the marker
is there every later deploy reads that one object and does nothing, as the other deploy migrations do. The stream consumer keeps the document current from then on, so
nothing here runs for a change.
"""
from __future__ import annotations

from typing import Any, Callable

from . import KINDS

#: The two tasks of the content-actions function (``projectionTask``): ask whether the document is built, and build it.
ENSURE_TASK = "search-document-ensure"
BUILD_TASK = "search-document-build"


def ensure_search_document(writer: Any, schedule: Callable[[dict], bool]) -> dict[str, Any]:
    """The deploy's step. ``schedule`` runs a task later in the background (an asynchronous invocation of the same function) and says whether it did."""
    if writer.is_built():
        return {"searchDocument": "already built"}
    return {"searchDocument": "build started" if schedule({"task": BUILD_TASK}) else "build could not be started"}


def build_search_document(client: Any, writer: Any, *, echo: Callable[[str], None] = print) -> dict[str, Any]:
    """The rebuild that ``papyrus system search-document rebuild --write`` runs, for every kind and with captured text, unless the document is built already (two deploys
    can ask at once). The marker is written last, so a run that fails part-way is asked for again by the next deploy and the entries it wrote are not written twice."""
    from ..reference_feed_backfill import corpus_ids_for
    from .backfill import rebuild
    from .reference_text import reference_text

    if writer.is_built():
        return {"searchDocument": "already built"}
    try:
        corpora = corpus_ids_for(client, site=None, corpus_keys=None, all_corpora=True)
    except ValueError:
        corpora = []   # a new site has no corpus yet, so no References: its Stories are still built and the stream adds the rest
    counts = rebuild(client, writer, kinds=KINDS, dry_run=False, with_text=True, corpus_ids=corpora,
                     reference_text=lambda row: reference_text(client, writer.s3, writer.bucket, row), progress=echo)
    return {"searchDocument": "built", **counts}
