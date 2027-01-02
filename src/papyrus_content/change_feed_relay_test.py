import json

from . import change_feed_relay as relay_module

STREAM = "arn:aws:dynamodb:us-east-1:000000000000:table/Reference-abc/stream/1"
OTHER = "arn:aws:dynamodb:us-east-1:000000000000:table/Item-abc/stream/1"


def test_relay_to_uses_the_named_variables():
    sent = []

    def invoke(name, payload):
        sent.append((name, json.loads(payload)))
        return {"batchItemFailures": [{"itemIdentifier": "2"}]}
    event = {"Records": [{"eventSourceARN": STREAM, "dynamodb": {"SequenceNumber": "1"}}, {"eventSourceARN": OTHER, "dynamodb": {"SequenceNumber": "2"}}]}
    environment = {relay_module.SEARCH_FUNCTION_ENVIRONMENT: "papyrus-site-search-document", relay_module.SEARCH_STREAMS_ENVIRONMENT: json.dumps([STREAM]),
                   relay_module.FUNCTION_ENVIRONMENT: "the-change-feed", relay_module.STREAMS_ENVIRONMENT: json.dumps([OTHER])}
    failures = relay_module.relay_to(event, function_variable=relay_module.SEARCH_FUNCTION_ENVIRONMENT, streams_variable=relay_module.SEARCH_STREAMS_ENVIRONMENT,
                                     environment=environment, invoke=invoke)
    assert failures == [{"itemIdentifier": "2"}]
    assert [(name, [r["dynamodb"]["SequenceNumber"] for r in body["Records"]]) for name, body in sent] == [("papyrus-site-search-document", ["1"])]
    sent.clear()
    relay_module.relay(event, environment=environment, invoke=invoke)   # the change feed keeps its own variables
    assert [(name, [r["dynamodb"]["SequenceNumber"] for r in body["Records"]]) for name, body in sent] == [("the-change-feed", ["2"])]


def test_a_relay_with_no_function_or_no_matching_records_sends_nothing():
    event = {"Records": [{"eventSourceARN": STREAM, "dynamodb": {"SequenceNumber": "1"}}]}
    never = lambda name, payload: (_ for _ in ()).throw(AssertionError("sent"))
    assert relay_module.relay_to(event, function_variable="X", streams_variable="Y", environment={}, invoke=never) == []
    assert relay_module.relay_to(event, function_variable="X", streams_variable="Y", environment={"X": "f", "Y": json.dumps([OTHER])}, invoke=never) == []
