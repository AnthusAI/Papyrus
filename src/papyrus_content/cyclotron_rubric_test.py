from papyrus_content.cyclotron_machine_answers import CriteriaPending, OperationNotAvailable
from papyrus_content.cyclotron_rubric import (FAILED, LEARNED, NO_RUBRIC, NOT_AVAILABLE, SENT, SWITCH_ENVIRONMENT_VARIABLE, UNCHANGED, doctrine_from_context,
                                              prime_rubric_for_publication, priming_is_switched_on, rubric_from_sources, prime_rubric_request_body,
                                              text_fingerprint)

PUBLICATION = {"publicationId": "example-site", "output": "example-site-relevance"}
NEW_RUBRIC = "Synthetic rubric for tests."
PRIMED_EARLIER = "Synthetic rubric primed earlier."
IMPROVED_BY_VOTES = "Synthetic rubric improved by votes."
CONTRACT = "test-contract"


def lab_answer(status="saved", outcome="filled", revision=3):
    return {"revision": revision, "status": status, "outcome": outcome, "liveDecisionsChanged": False}


def prime(*, rubric=NEW_RUBRIC, stored=None, send=lambda body: lab_answer()):
    return prime_rubric_for_publication(publication=PUBLICATION, rubric=rubric, stored_row=stored, send=send,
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
    assert "Synthetic mission." in rubric and "Synthetic policy two." in rubric and "Category: Alpha" in rubric and "Reject when: Alpha kill." in rubric
    assert "Beta" not in rubric
    assert rubric_from_sources(doctrine=doctrine_from_context(pack), sections=[], write=lambda draft: f"  finished from {len(draft)}  ").startswith("finished from")


NEWSROOM_WORDS = ("policy", "policies", "mission", "publication", "section", "story", "stories", "editor", "newsroom", "papyrus")


def test_the_rubric_holds_only_classification_terms_around_the_sites_own_text_and_never_copies_policy_wording_in_labels():
    pack = {"entries": [{"scope": "publication", "kind": "mission", "text": "Synthetic purpose text."},
                        {"scope": "publication", "kind": "policy", "text": "Synthetic rule one.\n\nSynthetic rule two."}]}
    sections = [{"id": "alpha", "title": "Alpha", "editorialMission": "Alpha purpose.", "editorialPolicy": "Alpha rule.",
                 "assignmentGuidance": "Alpha guidance.", "killCriteria": "Alpha kill."}]
    rubric = rubric_from_sources(doctrine=doctrine_from_context(pack), sections=sections)
    own_text = ("Synthetic purpose text.", "Synthetic rule one.", "Synthetic rule two.", "Alpha", "Alpha purpose.", "Alpha rule.", "Alpha guidance.", "Alpha kill.")
    scaffolding = rubric
    for text in own_text:
        scaffolding = scaffolding.replace(text, "")
    assert not [word for word in NEWSROOM_WORDS if word in scaffolding.lower()]
    assert {line.split(":")[0] for line in scaffolding.splitlines() if ":" in line} == {"Purpose", "Rules", "Categories", "Category", "Guidance", "Reject when"}


def test_a_site_with_no_mission_or_policy_has_an_empty_rubric_and_nothing_is_sent():
    assert rubric_from_sources(doctrine=[], sections=[{"id": "a", "title": "A", "editorialMission": "m", "editorialPolicy": "p"}]) == ""
    assert prime(rubric="", send=lambda body: 1 / 0) == ({"state": NO_RUBRIC}, None)


def test_the_request_is_exactly_the_contract_with_only_output_and_rubric_in_the_payload():
    bodies = []
    outcome, row = prime(send=lambda body: bodies.append(body) or lab_answer())
    assert bodies[0] == {"contractVersion": CONTRACT, "operation": "primeRubric", "requestId": bodies[0]["requestId"],
                         "payload": {"output": "example-site-relevance", "rubric": NEW_RUBRIC}}
    assert outcome == {"state": SENT, "revision": 3, "labStatus": "saved", "labOutcome": "filled"}
    assert row["primedFingerprint"] == text_fingerprint(NEW_RUBRIC) and row["revision"] == 3 and row["liveDecisionsChanged"] is False


def test_every_saved_outcome_is_sent_and_every_unchanged_outcome_is_unchanged():
    for lab_outcome in ("filled", "replaced"):
        assert prime(send=lambda body: lab_answer("saved", lab_outcome))[0]["state"] == SENT
    assert prime(send=lambda body: lab_answer("unchanged", "primed"))[0]["state"] == UNCHANGED


def test_a_hint_means_a_retrain_wrote_the_live_rubric_so_the_text_is_kept_only_as_a_hint_and_not_sent_again():
    for lab_status in ("saved", "unchanged"):
        outcome, row = prime(send=lambda body: lab_answer(lab_status, "hint", 7))
        assert outcome["state"] == LEARNED and outcome["revision"] == 7
        assert row["primedFingerprint"] == text_fingerprint(NEW_RUBRIC) and row["labOutcome"] == "hint"


def test_a_rubric_already_primed_with_the_same_text_is_not_sent_again_but_changed_text_is():
    assert prime(stored=primed_row(NEW_RUBRIC), send=lambda body: 1 / 0) == ({"state": UNCHANGED}, None)
    bodies = []
    prime(rubric="A changed synthetic rubric.", stored=primed_row(NEW_RUBRIC), send=lambda body: bodies.append(body) or lab_answer("saved", "replaced", 4))
    assert len(bodies) == 1


def test_an_unknown_status_from_the_lab_is_a_failure_that_is_retried():
    outcome, row = prime(send=lambda body: {"status": "surprise", "revision": 1})
    assert outcome["state"] == FAILED and "surprise" in outcome["reason"] and "primedFingerprint" not in row


def test_an_unsupported_operation_is_not_available_and_pending_criteria_is_neither_sent_nor_failed():
    def unsupported(body):
        raise OperationNotAvailable()

    def pending(body):
        raise CriteriaPending()
    assert prime(send=unsupported) == ({"state": NOT_AVAILABLE}, None)
    assert prime(send=pending) == ({"state": "criteria_pending"}, None)


def test_each_error_is_a_failure_that_names_the_status_and_keeps_the_earlier_fingerprint_so_the_next_run_tries_again():
    for status, detail in ((400, "bad payload"), (403, "output outside the binding"), (409, "no such classifier"), (503, "busy")):
        def broken(body, status=status, detail=detail):
            raise RuntimeError(f"{status}: {detail}")
        outcome, row = prime(stored=primed_row(PRIMED_EARLIER), send=broken)
        assert outcome["state"] == FAILED and str(status) in outcome["reason"] and detail in row["lastFailure"]
        assert row["primedFingerprint"] == text_fingerprint(PRIMED_EARLIER)


def test_a_rubric_over_the_limit_fails_with_a_clear_message_without_being_sent_and_one_at_the_limit_is_sent():
    from papyrus_content.cyclotron_rubric import MAXIMUM_RUBRIC_CHARACTERS
    outcome, row = prime(rubric="x" * (MAXIMUM_RUBRIC_CHARACTERS + 1), send=lambda body: 1 / 0)
    assert outcome["state"] == FAILED and "at most 200000" in outcome["reason"] and row["lastFailure"] == outcome["reason"]
    assert prime(rubric="x" * MAXIMUM_RUBRIC_CHARACTERS)[0]["state"] == SENT


def test_the_request_id_depends_only_on_the_output_and_the_rubric_so_a_retry_after_a_503_reuses_it():
    first = prime_rubric_request_body(CONTRACT, "out", NEW_RUBRIC)
    assert first["requestId"] == prime_rubric_request_body("another-contract", "out", NEW_RUBRIC)["requestId"]
    assert first["requestId"] != prime_rubric_request_body(CONTRACT, "out", NEW_RUBRIC + "!")["requestId"]
    assert first["requestId"] != prime_rubric_request_body(CONTRACT, "other-out", NEW_RUBRIC)["requestId"]
