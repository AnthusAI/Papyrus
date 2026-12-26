import json

import pytest

from .. import parity_ledger as ledger
from . import probe


@pytest.fixture(scope="module")
def fresh_results():
    return probe.run_probe()


@pytest.fixture(scope="module")
def committed_report():
    return probe.load_report()


def test_every_wrapped_command_line_only_verb_in_the_ledger_is_probed(fresh_results):
    from ..command_registry import GRAMMAR

    listed = set(ledger.entries_of("verbs"))
    wrapped = {verb.words for verb in GRAMMAR if verb.cli_function}
    assert set(fresh_results) == listed & wrapped
    assert set(fresh_results) == listed, f"These ledger verbs run no wrapped function and cannot be probed: {sorted(listed - set(fresh_results))}"


def test_the_results_file_names_the_same_verbs_and_the_same_aws_reaches_as_a_fresh_probe(fresh_results, committed_report):
    fresh = json.loads(json.dumps(fresh_results))
    assert set(committed_report["verbs"]) == set(fresh), "data/cli_only/_probe_results.json lists other verbs than the ledger. Regenerate it: PYTHONPATH=src python3 -m papyrus_content.parity.probe --write"
    reached_in_file = {words for words, record in committed_report["verbs"].items() if record["outcome"] == probe.REACHED_AWS}
    assert reached_in_file == {words for words, record in fresh.items() if record["outcome"] == probe.REACHED_AWS}


def test_a_verb_the_ledger_says_runs_on_the_callers_token_never_reaches_aws_unless_accepted(fresh_results, committed_report):
    reached = set(probe.reached_aws_without_a_reason(fresh_results))
    accepted = set(committed_report["accepted"]["reached_aws_on_the_callers_token"])
    new = sorted(reached - accepted)
    assert new == [], f"These verbs run on the caller's token by the ledger but created an AWS client: { {words: fresh_results[words]['aws_calls'] for words in new} }"
    assert sorted(accepted - reached) == [], f"These verbs no longer reach AWS; remove them from accepted.reached_aws_on_the_callers_token: {sorted(accepted - reached)}"


def test_a_verb_that_ends_offline_for_another_cause_than_the_operator_lane_is_in_the_accepted_list(fresh_results, committed_report):
    found = set(probe.inconclusive_words(fresh_results))
    accepted = set(committed_report["accepted"]["inconclusive"])
    assert sorted(found - accepted) == [], f"These verbs now end for another cause than the operator lane and are not in the accepted list: {sorted(found - accepted)}"


def test_a_verb_that_reaches_aws_is_found_whatever_else_it_does(fresh_results):
    recorder = probe.Recorder()
    recorder.aws_calls.append("boto3.client at somewhere")
    record = probe.classify(recorder, exit_code=1, error_name="AwsReached", timed_out=False, refused_as_operator_only=False, printed_usage_only=False,
                            first_stderr_line="", example="papyrus x y")
    assert record["outcome"] == probe.REACHED_AWS


def test_a_run_that_stops_early_is_never_called_clean():
    quiet = probe.Recorder()
    quiet.site_requests = 3
    for exit_code, usage in ((2, False), (1, False), (0, True)):
        record = probe.classify(quiet, exit_code=exit_code, error_name="", timed_out=False, refused_as_operator_only=False, printed_usage_only=usage,
                                first_stderr_line="", example="papyrus x y")
        assert record["outcome"] == probe.COULD_NOT_RUN_OFFLINE
    finished = probe.classify(quiet, exit_code=0, error_name="", timed_out=False, refused_as_operator_only=False, printed_usage_only=False, first_stderr_line="", example="papyrus x y")
    assert finished["outcome"] == probe.SITE_API_ONLY


def test_the_poisoned_world_refuses_boto3_sockets_and_programs_and_records_each():
    import socket
    import subprocess

    import boto3

    recorder = probe.Recorder()
    with probe.poisoned_world(recorder):
        with pytest.raises(probe.AwsReached):
            boto3.client("s3")
        with pytest.raises(probe.AwsReached):
            boto3.Session()
        with pytest.raises(probe.AwsReached):
            boto3.session.Session().client("s3")
        with pytest.raises(probe.NetworkRefused):
            socket.create_connection(("example.test", 443))
        with pytest.raises(probe.ProgramRefused):
            subprocess.run(["true"])
    assert len(recorder.aws_calls) == 3 and recorder.network_attempts == 1 and recorder.program_attempts == 1
    assert boto3.client.__module__ != probe.__name__


def test_the_fake_site_answers_every_request_with_empty_pages_and_counts_them():
    from ..graphql_authoring import PapyrusGraphQLAuthoringClient

    recorder = probe.Recorder()
    with probe.poisoned_world(recorder):
        client = PapyrusGraphQLAuthoringClient()
        answer = client.graphql("query { listItems { items { id } nextToken } }")
        assert answer["listItems"]["items"] == [] and answer["listItems"]["nextToken"] is None
    assert recorder.site_requests == 1


def test_a_verb_that_creates_a_boto3_client_is_reported_where_it_did(monkeypatch):
    import boto3

    verb = next(verb for verb in probe.probed_verbs() if verb.words == "system newsroom hold")

    def asks_for_a_client(arguments, **_keywords):
        boto3.client("dynamodb")
        return 0

    from .. import grammar_cli

    monkeypatch.setattr(grammar_cli, "run", asks_for_a_client)
    record = probe.probe_verb(verb)
    assert record["outcome"] == probe.REACHED_AWS and "boto3.client" in record["aws_calls"][0]
