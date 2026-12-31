import datetime as dt

import boto3
import pytest
from moto import mock_aws

from .ledger import FAILED, RUNNING, SUCCEEDED, RunLedger
from .state import StateStore, StateTransferError


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    for name, value in {"AWS_ACCESS_KEY_ID": "t", "AWS_SECRET_ACCESS_KEY": "t", "AWS_DEFAULT_REGION": "us-east-1"}.items():
        monkeypatch.setenv(name, value)
    with mock_aws():
        yield


def store():
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket="state")
    return StateStore(client, "state", "publications/shipped/")


def test_upload_then_download_round_trips_and_skips_unchanged_files(tmp_path):
    state = store()
    source = tmp_path / "a"
    (source / "raw").mkdir(parents=True)
    (source / "raw" / "one.md").write_text("one")
    (source / "knowledge-run.json").write_text("{}")
    assert state.upload("corpus/", source) == 2
    assert state.upload("corpus/", source) == 0
    target = tmp_path / "b"
    assert state.download("corpus/", target) == 2
    assert (target / "raw" / "one.md").read_text() == "one"
    assert state.download("corpus/", target) == 0


def test_prune_makes_the_prefix_mirror_the_directory(tmp_path):
    state = store()
    state.write_text("corpus/raw/gone.md", "x")
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "kept.md").write_text("k")
    state.upload("corpus/", tmp_path, prune=True)
    assert state.read_text("corpus/raw/gone.md") is None
    assert state.read_text("corpus/raw/kept.md") == "k"


def test_a_missing_object_reads_as_none():
    assert store().read_text("config/nothing.txt") is None


def ledger(execution="e1"):
    table = boto3.resource("dynamodb", region_name="us-east-1")
    if "ledger" not in [t.name for t in table.tables.all()]:
        table.create_table(
            TableName="ledger",
            KeySchema=[{"AttributeName": "publication", "KeyType": "HASH"}, {"AttributeName": "runKey", "KeyType": "RANGE"}],
            AttributeDefinitions=[{"AttributeName": "publication", "AttributeType": "S"}, {"AttributeName": "runKey", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
    return RunLedger(table.Table("ledger"), "shipped", "2026-W44", execution, clock=lambda: dt.datetime(2026, 10, 26, 5, tzinfo=dt.timezone.utc))


def test_ledger_rows_are_keyed_by_publication_week_execution_and_stage():
    book = ledger()
    assert book.status("snapshot") is None
    assert book.begin("snapshot") == 1
    assert book.status("snapshot") == RUNNING
    assert book.begin("snapshot") == 2
    book.finish("snapshot", {"entities": 3})
    assert book.status("snapshot") == SUCCEEDED
    item = book.table.get_item(Key={"publication": "shipped", "runKey": "2026-W44#e1#snapshot"})["Item"]
    assert item["details"] == {"entities": 3} and item["attempts"] == 2 and item["expiresAt"] > 0


def test_a_failure_is_recorded_with_its_error_and_a_retry_clears_it():
    book = ledger()
    book.begin("archive")
    book.fail("archive", "boom")
    assert book.status("archive") == FAILED
    book.begin("archive")
    item = book.table.get_item(Key={"publication": "shipped", "runKey": "2026-W44#e1#archive"})["Item"]
    assert "error" not in item and item["status"] == RUNNING


def test_executions_do_not_share_stage_rows():
    assert ledger("e1").status("snapshot") is None
    first = ledger("e1")
    first.begin("snapshot")
    first.finish("snapshot")
    assert ledger("e2").status("snapshot") is None


def populate_state(state, tmp_path, file_count):
    source = tmp_path / "source"
    (source / "raw").mkdir(parents=True)
    for index in range(file_count):
        (source / "raw" / f"file-{index}.md").write_text(f"content {index}")
    state.upload("corpus/", source)
    return source


def test_many_files_round_trip_in_parallel(tmp_path):
    state = store()
    populate_state(state, tmp_path, 120)
    target = tmp_path / "target"
    assert state.download("corpus/", target) == 120
    assert (target / "raw" / "file-119.md").read_text() == "content 119"
    assert state.download("corpus/", target) == 0


def test_a_missing_object_fails_the_whole_download_and_names_it(tmp_path):
    state = store()
    populate_state(state, tmp_path, 5)
    state.sleep = lambda seconds: None
    real_download = state.client.download_file

    def download_with_one_object_gone(bucket, key, filename, *arguments, **keywords):
        if key.endswith("file-3.md"):
            raise state.client.exceptions.NoSuchKey({"Error": {"Code": "NoSuchKey", "Message": "gone"}}, "GetObject")
        return real_download(bucket, key, filename, *arguments, **keywords)

    state.client = ClientWithDownload(state.client, download_with_one_object_gone)
    with pytest.raises(StateTransferError, match=r"1 of 5 files failed to download.*file-3\.md"):
        state.download("corpus/", tmp_path / "target")


def test_a_transient_failure_is_retried_and_then_succeeds(tmp_path):
    state = store()
    populate_state(state, tmp_path, 3)
    state.sleep = lambda seconds: None
    real_download = state.client.download_file
    attempts_by_key: dict[str, int] = {}

    def download_failing_once(bucket, key, filename, *arguments, **keywords):
        attempts_by_key[key] = attempts_by_key.get(key, 0) + 1
        if attempts_by_key[key] == 1:
            raise ConnectionError("reset")
        return real_download(bucket, key, filename, *arguments, **keywords)

    state.client = ClientWithDownload(state.client, download_failing_once)
    assert state.download("corpus/", tmp_path / "target") == 3


def test_a_failing_upload_fails_the_whole_upload(tmp_path):
    state = store()
    source = populate_state(state, tmp_path, 2)
    (source / "raw" / "new.md").write_text("new")
    state.sleep = lambda seconds: None

    def upload_always_failing(filename, bucket, key, *arguments, **keywords):
        raise ConnectionError("down")

    state.client = ClientWithUpload(state.client, upload_always_failing)
    with pytest.raises(StateTransferError, match=r"1 of 3 files failed to upload.*new\.md"):
        state.upload("corpus/", source)


class ClientWithDownload:
    def __init__(self, client, download_file):
        self.wrapped = client
        self.download_file = download_file

    def __getattr__(self, name):
        return getattr(self.wrapped, name)


class ClientWithUpload:
    def __init__(self, client, upload_file):
        self.wrapped = client
        self.upload_file = upload_file

    def __getattr__(self, name):
        return getattr(self.wrapped, name)
