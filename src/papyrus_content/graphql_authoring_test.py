"""Reading one stored record by key (the behaviour is features_backend/agents/site-public-origin.feature)."""


def test_a_stored_editorial_check_is_read_by_key_through_the_clients_get_record():
    """The hard floor of the announce agent and the assembler reads a Story version's check with ``get_record("EditorialCheckRun", id)``; the model has no list field, so it
    needs its own get definition (the 12-14 assembler run died with KeyError: 'EditorialCheckRun')."""
    import papyrus_content.graphql_authoring as authoring

    asked = {}

    class Client(authoring.PapyrusGraphQLAuthoringClient):
        def __init__(self):
            self.tenant_id = "alpha"

        def graphql(self, query, variables=None):
            asked.update(query=query, variables=variables)
            return {"getEditorialCheckRun": {"id": "v1", "tenantId": "alpha", "findings": "[]"}}

    row = Client().get_record("EditorialCheckRun", "v1")
    assert row["findings"] == "[]" and asked["variables"] == {"id": "v1"} and "getEditorialCheckRun(id: $id)" in asked["query"] and "findings" in asked["query"]
    assert Client().get_record("EditorialCheckRun", "v1") is not None


def test_the_lexical_steering_rules_are_listed_by_the_real_client_through_their_own_read_definition():
    """`papyrus knowledge topics export-lexical-steering` died with KeyError: 'LexicalSteeringRule' because the model had no list definition; this reads through the real client's list path with only the transport stubbed."""
    import papyrus_content.graphql_authoring as authoring

    asked = []
    row = {"id": "rule-1", "tenantId": None, "ruleKind": "stop", "term": "Said", "normalizedTerm": "said", "scope": "global", "status": "active", "createdAt": "2026-12-01T00:00:00Z"}

    class Client(authoring.PapyrusGraphQLAuthoringClient):
        def __init__(self):
            self.tenant_id = None

        def graphql(self, query, variables=None):
            asked.append((query, variables))
            return {"listLexicalSteeringRules": {"items": [row, None], "nextToken": None}}

    rows = Client().list_records("LexicalSteeringRule")
    assert [entry["id"] for entry in rows] == ["rule-1"]
    query, variables = asked[0]
    assert "listLexicalSteeringRules" in query and variables["nextToken"] is None
    assert all(column in query for column in ("ruleKind", "normalizedTerm", "categorySetId", "metadata"))
