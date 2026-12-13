import pytest

from . import lead_embedding
from .lead_embedding import EmbeddingUnavailable, embed_lead


def answer(tokens=12):
    return {"data": [{"embedding": [0.1, 0.2, 0.3]}], "usage": {"prompt_tokens": tokens, "total_tokens": tokens}}


def test_the_lead_is_embedded_with_the_summary_vectors_model_and_the_cost_is_returned(monkeypatch):
    monkeypatch.delenv("PAPYRUS_EMBEDDING_MODEL", raising=False)
    sent = []
    result = embed_lead("  Stuff   treated\nan updated release as new  ", key="k", post=lambda key, body: sent.append((key, body)) or answer(1_000_000))
    assert sent == [("k", {"model": "text-embedding-3-small", "input": "Stuff treated an updated release as new"})]   # no dimensions override: the summary vectors have none
    assert result.vector == [0.1, 0.2, 0.3] and result.model == "text-embedding-3-small" and result.tokens == 1_000_000 and result.cost_usd == 0.02


def test_the_site_embedding_model_is_used_when_it_names_one(monkeypatch):
    monkeypatch.setenv("PAPYRUS_EMBEDDING_MODEL", "text-embedding-3-large")
    assert embed_lead("x", key="k", post=lambda key, body: answer()).model == "text-embedding-3-large"


def test_only_the_first_characters_a_summary_vector_takes_are_sent():
    sent = []
    embed_lead("word " * 2000, key="k", post=lambda key, body: sent.append(body) or answer())
    assert len(sent[0]["input"]) == lead_embedding.MAX_CHARACTERS


def test_an_answer_with_no_vector_and_an_empty_lead_are_refused():
    with pytest.raises(EmbeddingUnavailable, match="no vector"):
        embed_lead("x", key="k", post=lambda key, body: {"data": []})
    with pytest.raises(EmbeddingUnavailable, match="no text"):
        embed_lead("   ", key="k", post=lambda key, body: answer())


def test_the_key_comes_from_the_process_else_the_named_ssm_parameter_and_nothing_else(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv(lead_embedding.KEY_PARAMETER_ENV, raising=False)
    with pytest.raises(EmbeddingUnavailable, match="PAPYRUS_OPENAI_KEY_PARAMETER"):
        lead_embedding.openai_key()
    monkeypatch.setenv(lead_embedding.KEY_PARAMETER_ENV, "/amplify/shared/app/OPENAI_API_KEY")
    asked = []
    ssm = type("Ssm", (), {"get_parameter": lambda self, **kw: asked.append(kw) or {"Parameter": {"Value": " sk-test "}}})()
    assert lead_embedding.openai_key(ssm=ssm) == "sk-test" and asked == [{"Name": "/amplify/shared/app/OPENAI_API_KEY", "WithDecryption": True}]
    monkeypatch.setenv("OPENAI_API_KEY", "sk-direct")
    assert lead_embedding.openai_key(ssm=ssm) == "sk-direct"


def test_an_unreadable_parameter_says_so(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv(lead_embedding.KEY_PARAMETER_ENV, "/p")

    class Denied:
        def get_parameter(self, **kw):
            raise PermissionError("AccessDenied")

    with pytest.raises(EmbeddingUnavailable, match="could not be read from SSM parameter /p: PermissionError"):
        lead_embedding.openai_key(ssm=Denied())
