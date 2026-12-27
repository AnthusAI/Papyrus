from papyrus_content.agent_definitions import schedules

ENDPOINT = "https://one.appsync-api.us-east-1.amazonaws.com/graphql"
ELSEWHERE = "https://two.appsync-api.us-east-1.amazonaws.com/graphql"


class Reader:
    def router_config(self, monitor):
        return {"publications": [{"publicationId": "mine", "appsyncEndpoint": ENDPOINT}, {"publicationId": "web-mine", "appsyncEndpoint": ENDPOINT},
                                 {"publicationId": "other", "appsyncEndpoint": ELSEWHERE}]}


def test_entries_are_found_by_the_api_they_write_to_not_by_their_id(monkeypatch):
    monkeypatch.setattr(schedules, "read_record", lambda row: row)
    rows = [{"trigger": {"config": {"monitorId": "hn"}}}]
    assert [entry["publicationId"] for entry in schedules.router_publications_at_endpoint(Reader(), rows, ENDPOINT)] == ["mine", "web-mine"]
    assert [entry["publicationId"] for entry in schedules.router_publications_of_site(Reader(), rows, "mine")] == ["mine"]


def test_without_a_reader_or_an_endpoint_nothing_is_found():
    assert schedules.router_publications_at_endpoint(None, [], ENDPOINT) == [] and schedules.router_publications_at_endpoint(Reader(), [], None) == []
