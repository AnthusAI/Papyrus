from papyrus_knowledge_query.reference_words import stream_handler


def handler(event, context=None):
    """The word index, then the change feed: where the Reference stream already has two readers the feed is not a third, this reader passes it the batch and
    reports what the feed could not do (papyrus_content.change_feed_relay; PPY-9b9e64)."""
    from papyrus_content.change_feed_relay import SEARCH_FUNCTION_ENVIRONMENT, SEARCH_STREAMS_ENVIRONMENT, relay, relay_to

    # The search document's function (PPY-388a28) is handed the same batch; both relays are absent until the site's stacks have them.
    search = relay_to(event, function_variable=SEARCH_FUNCTION_ENVIRONMENT, streams_variable=SEARCH_STREAMS_ENVIRONMENT)
    failures = {item["itemIdentifier"]: item for item in [*stream_handler(event, context)["batchItemFailures"], *relay(event), *search]}
    return {"batchItemFailures": list(failures.values())}
