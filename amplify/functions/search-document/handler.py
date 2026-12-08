"""The search document's stream consumer (PPY-388a28): reads the Item stream directly and the Reference stream through the word index's consumer, and keeps
one entry per Story and per Reference current in the site's search document. All the logic is ``papyrus_content.search_document.stream``."""
from papyrus_content.search_document.stream import stream_handler


def handler(event, context=None):
    return stream_handler(event, context)
