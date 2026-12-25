from papyrus_content.cyclotron_item_text import (FAILED, ITEM_NOT_RECEIVED, NO_TEXT, NOT_AVAILABLE, SENT, SWITCH_ENVIRONMENT_VARIABLE, UNCHANGED, WOULD_SEND,
                                                 ItemNotReceived, LabRefused, REFUSED, TEXT_FIELDS_DIFFER, TextFieldsDiffer, send_item_text, sending_is_switched_on, set_item_text_request_body, text_fingerprint)
from papyrus_content.cyclotron_policy import CRITERIA_PENDING, CriteriaPending, PolicyOperationNotAvailable

SYNTHETIC_TEXT = "Synthetic title\nhttps://example.test/a\n\nA synthetic body."
CONTRACT = "test-contract"


def send_with(send, text=SYNTHETIC_TEXT, stored=None, dry_run=False):
    return send_item_text(item_id="hn-abc", text=text, stored_row=stored, send=send, contract_version=CONTRACT, sent_at="2026-12-24T00:00:00Z", dry_run=dry_run)


def test_sending_is_off_unless_the_switch_is_turned_on():
    assert not sending_is_switched_on({})
    assert sending_is_switched_on({SWITCH_ENVIRONMENT_VARIABLE: "true"})


def test_the_request_names_the_item_and_carries_only_its_text_and_its_id_follows_the_text():
    body = set_item_text_request_body(CONTRACT, "hn-abc", SYNTHETIC_TEXT)
    assert body["operation"] == "setItemText" and body["payload"] == {"itemId": "hn-abc", "text": SYNTHETIC_TEXT}
    assert body["requestId"] != set_item_text_request_body(CONTRACT, "hn-abc", SYNTHETIC_TEXT + "!")["requestId"]
    assert body["requestId"] != set_item_text_request_body(CONTRACT, "hn-other", SYNTHETIC_TEXT)["requestId"]


def test_text_is_sent_once_per_change_and_remembered_by_fingerprint():
    outcome, row = send_with(lambda body: {"status": "saved", "itemRevision": 2})
    assert outcome["state"] == SENT and outcome["itemRevision"] == 2 and row["fingerprint"] == text_fingerprint(SYNTHETIC_TEXT)
    calls = []
    again, no_row = send_with(lambda body: calls.append(body), stored=row)
    assert again == {"state": UNCHANGED} and no_row is None and calls == []
    assert send_with(lambda body: {"status": "saved", "itemRevision": 3}, text=SYNTHETIC_TEXT + " More.", stored=row)[0]["state"] == SENT


def test_the_labs_unchanged_answer_is_remembered_without_counting_as_a_send():
    outcome, row = send_with(lambda body: {"status": "unchanged", "itemRevision": 2})
    assert outcome["state"] == UNCHANGED and row["labStatus"] == "unchanged"


def test_a_lab_without_the_operation_and_an_item_it_never_received_store_nothing():
    def unsupported(body):
        raise PolicyOperationNotAvailable()
    def unknown_item(body):
        raise ItemNotReceived()
    assert send_with(unsupported) == ({"state": NOT_AVAILABLE}, None)
    assert send_with(unknown_item) == ({"state": ITEM_NOT_RECEIVED}, None)


def test_a_failure_keeps_the_earlier_fingerprint_so_the_next_run_tries_again():
    _, earlier = send_with(lambda body: {"status": "saved"})
    def broken(body):
        raise RuntimeError("busy")
    outcome, row = send_with(broken, text=SYNTHETIC_TEXT + " Changed.", stored=earlier)
    assert outcome["state"] == FAILED and row["fingerprint"] == earlier["fingerprint"] and "busy" in row["lastFailure"]


def test_no_text_is_never_sent_and_a_dry_run_sends_and_stores_nothing():
    assert send_with(lambda body: 1 / 0, text="") == ({"state": NO_TEXT}, None)
    assert send_with(lambda body: 1 / 0, dry_run=True) == ({"state": WOULD_SEND, "characters": len(SYNTHETIC_TEXT)}, None)


def test_pending_criteria_and_different_text_fields_are_their_own_outcomes_and_store_nothing():
    def pending(body):
        raise CriteriaPending()
    def differ(body):
        raise TextFieldsDiffer()
    assert send_with(pending) == ({"state": CRITERIA_PENDING}, None)
    assert send_with(differ) == ({"state": TEXT_FIELDS_DIFFER}, None)


def test_another_refusal_is_kept_in_the_labs_words_and_never_marks_the_text_as_sent():
    _, earlier = send_with(lambda body: {"status": "saved"})
    def refused(body):
        raise LabRefused("409: storage limit reached")
    outcome, row = send_with(refused, text=SYNTHETIC_TEXT + " Changed.", stored=earlier)
    assert outcome == {"state": REFUSED, "reason": "409: storage limit reached"} and row["fingerprint"] == earlier["fingerprint"] and "storage limit" in row["lastFailure"]
