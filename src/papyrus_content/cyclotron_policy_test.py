from papyrus_content.cyclotron_policy import (CRITERIA_PENDING, CriteriaPending, answer_says_criteria_are_pending, FAILED, NO_POLICY, NOT_AVAILABLE, SENT, SWITCH_ENVIRONMENT_VARIABLE, UNCHANGED, PolicyOperationNotAvailable,
                                              policy_fingerprint, policy_text_from_context, send_policy_for_publication, sending_is_switched_on,
                                              set_policy_request_body)

PUBLICATION = {"publicationId": "example-site", "output": "example-site-relevance"}
SYNTHETIC_POLICY = "Synthetic policy text for tests."
CONTRACT = "test-contract"


def send_with(send, policy=SYNTHETIC_POLICY, stored=None):
    return send_policy_for_publication(publication=PUBLICATION, policy_text=policy, stored_row=stored, send=send,
                                       contract_version=CONTRACT, sent_at="2026-12-24T00:00:00Z")


def test_sending_is_off_unless_the_shared_switch_is_turned_on():
    assert not sending_is_switched_on({})
    assert not sending_is_switched_on({SWITCH_ENVIRONMENT_VARIABLE: "off"})
    assert sending_is_switched_on({SWITCH_ENVIRONMENT_VARIABLE: "On"})


def test_the_policy_comes_from_the_publication_scope_policy_entry_only():
    pack = {"entries": [{"scope": "section", "kind": "policy", "text": "section"}, {"scope": "publication", "kind": "mission", "text": "mission"},
                        {"scope": "publication", "kind": "policy", "text": f"  {SYNTHETIC_POLICY}\n"}]}
    assert policy_text_from_context(pack) == SYNTHETIC_POLICY
    assert policy_text_from_context({"entries": []}) == ""


def test_the_request_names_the_output_and_carries_the_text_with_a_request_id_that_follows_the_text():
    body = set_policy_request_body(CONTRACT, "out", SYNTHETIC_POLICY)
    assert body["operation"] == "setPolicy" and body["payload"] == {"output": "out", "policy": SYNTHETIC_POLICY}
    assert body["requestId"] == set_policy_request_body(CONTRACT, "out", SYNTHETIC_POLICY)["requestId"]
    assert body["requestId"] != set_policy_request_body(CONTRACT, "out", SYNTHETIC_POLICY + "!")["requestId"]


def test_a_sent_policy_is_remembered_by_fingerprint_and_not_sent_again():
    outcome, row = send_with(lambda body: {"revision": 3})
    assert outcome == {"state": SENT, "revision": 3, "labStatus": None} and row["fingerprint"] == policy_fingerprint(SYNTHETIC_POLICY)
    calls = []
    again, no_row = send_with(lambda body: calls.append(body), stored=row)
    assert again == {"state": UNCHANGED} and no_row is None and calls == []


def test_an_unsupported_operation_is_not_available_and_stores_nothing():
    def unsupported(body):
        raise PolicyOperationNotAvailable()
    assert send_with(unsupported) == ({"state": NOT_AVAILABLE}, None)


def test_a_failure_keeps_the_earlier_fingerprint_so_the_next_run_tries_again():
    _, earlier = send_with(lambda body: {})
    def broken(body):
        raise RuntimeError("busy")
    outcome, row = send_with(broken, policy=SYNTHETIC_POLICY + " Changed.", stored=earlier)
    assert outcome["state"] == FAILED and row["fingerprint"] == earlier["fingerprint"] and "busy" in row["lastFailure"]


def test_an_empty_policy_is_never_sent():
    assert send_with(lambda body: 1 / 0, policy="") == ({"state": NO_POLICY}, None)


def test_a_policy_over_the_limit_fails_with_a_clear_message_without_being_sent():
    from papyrus_content.cyclotron_policy import MAXIMUM_POLICY_CHARACTERS
    calls = []
    outcome, row = send_with(lambda body: calls.append(body), policy="x" * (MAXIMUM_POLICY_CHARACTERS + 1))
    assert calls == [] and outcome["state"] == FAILED and "at most 200000" in outcome["reason"] and row["lastFailure"] == outcome["reason"]


def test_the_labs_saved_or_unchanged_status_is_kept_with_the_revision():
    outcome, row = send_with(lambda body: {"status": "unchanged", "revision": 7})
    assert outcome == {"state": SENT, "revision": 7, "labStatus": "unchanged"} and row["labStatus"] == "unchanged"


def test_the_labs_pending_criteria_answer_is_told_apart_and_stores_nothing():
    assert answer_says_criteria_are_pending(409, {"detail": "publication criteria are pending"})
    assert not answer_says_criteria_are_pending(409, {"detail": "other"}) and not answer_says_criteria_are_pending(400, {"detail": "publication criteria are pending"})
    def pending(body):
        raise CriteriaPending()
    outcome, row = send_policy_for_publication(publication={"output": "out"}, policy_text="Synthetic policy.", stored_row=None, send=pending,
                                               contract_version="c", sent_at="2026-12-24T00:00:00Z")
    assert outcome == {"state": CRITERIA_PENDING} and row is None
