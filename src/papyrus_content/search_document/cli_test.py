import io

import pytest

from .. import grammar_cli, graphql_authoring, operator_errors, reference_feed_backfill
from . import cli, store
from .backfill_test import fixture
from .fakes import FakeS3

BUCKET = "bucket"


@pytest.fixture
def operator(monkeypatch):
    s3 = FakeS3()
    writer = store.SearchDocumentWriter(s3, BUCKET, sleep=lambda seconds: None)
    client = fixture()
    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda *a, **k: (client, {}))
    monkeypatch.setattr(store.SearchDocumentWriter, "available", classmethod(lambda cls, tenant=None: writer))
    monkeypatch.setattr(operator_errors, "require_operator_lane", lambda *a, **k: None)
    monkeypatch.setattr(reference_feed_backfill, "corpus_ids_for", lambda *a, **k: ["knowledge-corpus-x"])
    monkeypatch.setattr("papyrus_content.search_document.reference_text.reference_text", lambda *a, **k: "text")
    return s3, client


def lines(capsys):
    return [line.split("\t") for line in capsys.readouterr().out.splitlines()]


def test_the_rebuild_previews_by_default_and_writes_with_write(operator, capsys):
    s3, _ = operator
    assert cli.command(["rebuild"]) == 0
    out = lines(capsys)
    assert out[0][:3] == ["system", "search-document", "mode"] and "preview" in out[0][3] and s3.puts == []
    assert ["system", "search-document", "storiesWritten", "3"] in out
    assert cli.command(["rebuild", "--write"]) == 0
    assert store.BUILT_KEY in s3.puts and ["system", "search-document", "references", "2"] in lines(capsys)


def test_the_kind_limits_the_rebuild_and_a_bad_flag_is_refused(operator, capsys):
    s3, client = operator
    assert cli.command(["--kind", "stories", "--write"]) == 0
    assert not any(key.startswith("search/v1/references") for key in s3.puts)
    capsys.readouterr()
    assert cli.command(["--kind", "everything"]) == 2 and "--kind must be" in capsys.readouterr().out
    assert cli.command(["--bogus"]) == 2
    assert cli.command(["--help"]) == 0 and "papyrus system search-document rebuild" in capsys.readouterr().out


def test_the_verb_is_an_operator_command_that_runs_only_with_aws_credentials(monkeypatch):
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.delenv("PAPYRUS_GRAPHQL_AUTH", raising=False)
    status = grammar_cli.run(["system", "search-document", "rebuild"], client=object(), out=out, err=err)
    assert status == 1 and "operator command" in err.getvalue() and "--auth iam" in err.getvalue()


def test_a_shared_stack_rebuild_needs_the_tenant_and_rebuilds_only_that_tenant(monkeypatch, capsys):
    from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

    monkeypatch.setenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, "shared")
    monkeypatch.delenv("PAPYRUS_TENANT_ID", raising=False)
    monkeypatch.setattr("papyrus_content.tenancy.configured_tenant_id", lambda endpoint=None: None)
    s3, asked = FakeS3(), []
    client = fixture()
    monkeypatch.setattr(graphql_authoring, "create_authoring_client", lambda *a, **k: asked.append(a) or (client, {}))
    monkeypatch.setattr(store.SearchDocumentWriter, "available", classmethod(lambda cls, tenant=None: store.SearchDocumentWriter(s3, BUCKET, tenant=tenant)))
    monkeypatch.setattr(operator_errors, "require_operator_lane", lambda *a, **k: None)
    monkeypatch.setattr(reference_feed_backfill, "corpus_ids_for", lambda *a, **k: ["alpha.knowledge-corpus-x", "beta.knowledge-corpus-x"])
    monkeypatch.setattr("papyrus_content.search_document.reference_text.reference_text", lambda *a, **k: "text")
    assert cli.command(["rebuild", "--write"]) == 2
    assert "--tenant" in capsys.readouterr().out and asked == [] and s3.puts == [] and s3.gets == []
    seen = []
    monkeypatch.setattr("papyrus_content.search_document.backfill.rebuild", lambda client, writer, **k: seen.append((writer.tenant, k["corpus_ids"])) or {})
    assert cli.command(["rebuild", "--tenant", "alpha", "--write"]) == 0
    assert asked == [("alpha",)] and seen == [("alpha", ["alpha.knowledge-corpus-x"])]


def test_a_dedicated_stack_refuses_a_tenant_other_than_its_fixed_one(operator, monkeypatch, capsys):
    from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

    s3, _ = operator
    monkeypatch.delenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, raising=False)
    monkeypatch.setenv("PAPYRUS_TENANT_ID", "mom")
    assert cli.command(["rebuild", "--tenant", "other", "--write"]) == 2
    assert "other than this stack's fixed tenant" in capsys.readouterr().out and s3.puts == []
    assert cli.command(["rebuild", "--tenant", "mom", "--write"]) == 0 and store.BUILT_KEY in s3.puts
    monkeypatch.delenv("PAPYRUS_TENANT_ID")
    assert cli.command(["rebuild", "--tenant", "mom"]) == 2   # a dedicated stack with no tenant names none
