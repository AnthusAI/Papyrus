from papyrus_content.cyclotron_contract_names import answer_matches_scope, answer_says_binding_changed, binding_named_by

SCOPE = dict(account_id="account-1", binding_id="example-binding", binding_revision="3")


def answer(**overrides):
    return {"contractVersion": "cyclotron-decision/v1", "accountId": "account-1", "bindingId": "example-binding", "bindingRevision": "3", **overrides}


def test_the_neutral_and_the_legacy_answer_both_match_their_own_scope():
    assert answer_matches_scope(answer(), **SCOPE)
    legacy = {"contractVersion": "cyclotron-publication/v1", "accountId": "account-1", "publicationId": "example-binding", "bindingRevision": "3"}
    assert answer_matches_scope(legacy, **SCOPE)


def test_a_different_account_binding_revision_or_contract_does_not_match():
    assert not answer_matches_scope(answer(accountId="account-2"), **SCOPE)
    assert not answer_matches_scope(answer(bindingId="other"), **SCOPE)
    assert not answer_matches_scope(answer(bindingRevision="4"), **SCOPE)
    assert not answer_matches_scope(answer(contractVersion="cyclotron-other/v9"), **SCOPE)


def test_an_answer_naming_two_different_bindings_names_none():
    assert binding_named_by(answer(publicationId="other")) is None
    assert binding_named_by(answer(publicationId="example-binding")) == "example-binding"


def test_the_binding_changed_conflict_is_known_in_both_wordings_and_only_as_a_409():
    assert answer_says_binding_changed(409, {"detail": "binding changed"})
    assert answer_says_binding_changed(409, {"detail": "publication binding changed"})
    assert not answer_says_binding_changed(400, {"detail": "binding changed"})
    assert not answer_says_binding_changed(409, {"detail": "something else"})
