from papyrus_content.cyclotron_machine_answers import CriteriaPending, OperationNotAvailable
from papyrus_content.cyclotron_rubric import (FAILED, LEARNED, NO_RUBRIC, NOT_AVAILABLE, SENT, SWITCH_ENVIRONMENT_VARIABLE, UNCHANGED, doctrine_from_context,
                                              prime_rubric_for_publication, priming_is_switched_on, rubric_from_sources, prime_rubric_request_body,
                                              text_fingerprint)

PUBLICATION = {"publicationId": "example-site", "output": "example-site-relevance"}
NEW_RUBRIC = "Synthetic rubric for tests."
PRIMED_EARLIER = "Synthetic rubric primed earlier."
IMPROVED_BY_VOTES = "Synthetic rubric improved by votes."
CONTRACT = "test-contract"


def prime(live_rubric, *, rubric=NEW_RUBRIC, stored=None, send=lambda body: {"revision": 3, "status": "saved"}):
    return prime_rubric_for_publication(publication=PUBLICATION, rubric=rubric, live_rubric=live_rubric, stored_row=stored, send=send,
                                        contract_version=CONTRACT, sent_at="2026-12-25T00:00:00Z")


def primed_row(rubric):
    return {"output": PUBLICATION["output"], "primedFingerprint": text_fingerprint(rubric)}


def test_priming_is_off_unless_the_switch_is_turned_on():
    assert not priming_is_switched_on({})
    assert not priming_is_switched_on({SWITCH_ENVIRONMENT_VARIABLE: "off"})
    assert priming_is_switched_on({SWITCH_ENVIRONMENT_VARIABLE: "On"})


def test_the_rubric_is_written_from_mission_policy_and_section_guidance_and_never_names_a_model_unless_one_is_given():
    pack = {"entries": [{"scope": "publication", "kind": "mission", "text": "Synthetic mission."},
                        {"scope": "publication", "kind": "policy", "text": "Synthetic policy one.\n\nSynthetic policy two."},
                        {"scope": "section", "kind": "policy", "text": "ignored"}]}
    sections = [{"id": "alpha", "title": "Alpha", "editorialMission": "Alpha mission.", "editorialPolicy": "Alpha policy.", "killCriteria": "Alpha kill."},
                {"id": "beta", "title": "Beta", "editorialMission": "", "editorialPolicy": ""}]
    rubric = rubric_from_sources(doctrine=doctrine_from_context(pack), sections=sections)
    assert "Synthetic mission." in rubric and "Synthetic policy two." in rubric and "Section: Alpha" in rubric and "Reject when: Alpha kill." in rubric
    assert "Beta" not in rubric
    assert rubric_from_sources(doctrine=doctrine_from_context(pack), sections=[], write=lambda draft: f"  finished from {len(draft)}  ").startswith("finished from")


def test_a_site_with_no_mission_or_policy_has_an_empty_rubric_and_nothing_is_sent():
    assert rubric_from_sources(doctrine=[], sections=[{"id": "a", "title": "A", "editorialMission": "m", "editorialPolicy": "p"}]) == ""
    assert prime("", rubric="", send=lambda body: 1 / 0) == ({"state": NO_RUBRIC}, None)


def test_an_empty_live_rubric_is_primed_with_no_expected_fingerprint():
    bodies = []
    outcome, row = prime("", send=lambda body: bodies.append(body) or {"revision": 3, "status": "saved"})
    assert outcome["state"] == SENT and row["primedFingerprint"] == text_fingerprint(NEW_RUBRIC)
    assert bodies[0]["payload"] == {"output": "example-site-relevance", "rubric": NEW_RUBRIC, "expectedFingerprint": None}


def test_a_live_rubric_still_as_primed_is_replaced_and_the_request_names_what_it_expects_to_replace():
    bodies = []
    outcome, row = prime(PRIMED_EARLIER, stored=primed_row(PRIMED_EARLIER), send=lambda body: bodies.append(body) or {"revision": 4, "status": "saved"})
    assert outcome["state"] == SENT and bodies[0]["payload"]["expectedFingerprint"] == text_fingerprint(PRIMED_EARLIER)
    assert row["primedFingerprint"] == text_fingerprint(NEW_RUBRIC)


def test_a_live_rubric_improved_by_votes_is_never_replaced():
    calls = []
    outcome, row = prime(IMPROVED_BY_VOTES, stored=primed_row(PRIMED_EARLIER), send=lambda body: calls.append(body))
    assert outcome == {"state": LEARNED} and row is None and calls == []


def test_a_live_rubric_papyrus_never_primed_is_not_replaced_either():
    assert prime(IMPROVED_BY_VOTES, stored=None, send=lambda body: 1 / 0) == ({"state": LEARNED}, None)


def test_a_live_rubric_equal_to_the_written_one_is_unchanged_and_remembered_as_primed():
    assert prime(NEW_RUBRIC, stored=primed_row(NEW_RUBRIC), send=lambda body: 1 / 0) == ({"state": UNCHANGED}, None)
    outcome, row = prime(NEW_RUBRIC, stored=None, send=lambda body: 1 / 0)
    assert outcome == {"state": UNCHANGED} and row["primedFingerprint"] == text_fingerprint(NEW_RUBRIC)


def test_the_lab_refusing_a_learned_rubric_is_learned_not_a_failure():
    assert prime("", send=lambda body: {"status": "refused_learned", "revision": 9}) == ({"state": LEARNED}, None)


def test_an_unsupported_operation_is_not_available_and_pending_criteria_is_neither_sent_nor_failed():
    def unsupported(body):
        raise OperationNotAvailable()

    def pending(body):
        raise CriteriaPending()
    assert prime("", send=unsupported) == ({"state": NOT_AVAILABLE}, None)
    assert prime("", send=pending) == ({"state": "criteria_pending"}, None)


def test_a_failure_keeps_the_earlier_fingerprint_so_the_next_run_tries_again():
    def broken(body):
        raise RuntimeError("busy")
    outcome, row = prime(PRIMED_EARLIER, stored=primed_row(PRIMED_EARLIER), send=broken)
    assert outcome["state"] == FAILED and row["primedFingerprint"] == text_fingerprint(PRIMED_EARLIER) and "busy" in row["lastFailure"]


def test_a_rubric_over_the_limit_fails_with_a_clear_message_without_being_sent():
    from papyrus_content.cyclotron_rubric import MAXIMUM_RUBRIC_CHARACTERS
    outcome, row = prime("", rubric="x" * (MAXIMUM_RUBRIC_CHARACTERS + 1), send=lambda body: 1 / 0)
    assert outcome["state"] == FAILED and "at most 200000" in outcome["reason"] and row["lastFailure"] == outcome["reason"]


def test_the_request_id_follows_the_rubric_and_what_it_replaces():
    first = prime_rubric_request_body(CONTRACT, "out", NEW_RUBRIC, None)
    assert first["operation"] == "primeRubric" and first["requestId"] == prime_rubric_request_body(CONTRACT, "out", NEW_RUBRIC, None)["requestId"]
    assert first["requestId"] != prime_rubric_request_body(CONTRACT, "out", NEW_RUBRIC + "!", None)["requestId"]
    assert first["requestId"] != prime_rubric_request_body(CONTRACT, "out", NEW_RUBRIC, text_fingerprint(PRIMED_EARLIER))["requestId"]
