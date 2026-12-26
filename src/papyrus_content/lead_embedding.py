"""Embed a free-text lead so it can be placed into the topic clusters like a Reference's summary vector (PPY-1ef7bb).

The stored summary vectors were written by ``papyrus_knowledge_query.vector_index`` with OpenAI's ``text-embedding-3-small`` (``PAPYRUS_EMBEDDING_MODEL`` when the site sets
another), at the model's own dimension. A lead is embedded with that same model and no ``dimensions`` override, from the first ``MAX_CHARACTERS`` characters of its text (the
slice of a page's text a summary vector takes), so its vector is comparable with the cluster centres. ``topic_evidence`` refuses a vector whose dimension differs from the
centres', so a mismatched model never places a lead silently.

The key is read the way the server-side calls read theirs: ``OPENAI_API_KEY`` when the process has one, else the SSM SecureString named by
``PAPYRUS_OPENAI_KEY_PARAMETER`` (the site's ``/amplify/shared/<appId>/OPENAI_API_KEY``; the hosted tools function is given it and the grant to read it; an operator on the
command line sets it and reads with their own AWS credentials). There is no other path and no substitute: a lead that cannot be embedded fails the lookup with the reason.

The call is billed to the site: its tokens go to the Prospectus usage sender (``papyrus_cost_usage``) like every other embedding, and the answer reports the model, the tokens
and the cost (``monitoring_vectors.EMBEDDING_USD_PER_MILLION_TOKENS``).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Callable, NamedTuple

from .monitoring_vectors import EMBEDDING_USD_PER_MILLION_TOKENS
from .model_defaults import DEFAULT_EMBEDDING_MODEL

MAX_CHARACTERS = 2400
KEY_PARAMETER_ENV = "PAPYRUS_OPENAI_KEY_PARAMETER"
DEFAULT_MODEL = DEFAULT_EMBEDDING_MODEL
TIMEOUT_SECONDS = 20


class LeadEmbedding(NamedTuple):
    vector: list[float]
    model: str
    tokens: int
    cost_usd: float


class EmbeddingUnavailable(RuntimeError):
    """The lead could not be embedded; the message says why and is shown as the topic source's error."""


def model_name() -> str:
    return os.environ.get("PAPYRUS_EMBEDDING_MODEL", DEFAULT_MODEL)


def openai_key(*, ssm: Any = None) -> str:
    """The OpenAI key from the process (``OPENAI_API_KEY``) or from the SSM parameter ``PAPYRUS_OPENAI_KEY_PARAMETER`` names. Raises ``EmbeddingUnavailable`` saying which is missing."""
    direct = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if direct and not (direct.startswith("<") and "will be resolved" in direct):
        return direct
    parameter = (os.environ.get(KEY_PARAMETER_ENV) or "").strip()
    if not parameter:
        raise EmbeddingUnavailable(f"No OpenAI key is available here to embed the lead: set OPENAI_API_KEY, or {KEY_PARAMETER_ENV} to the SSM parameter that holds the site's key "
                                   "(the hosted tools are given it; on the command line it needs AWS credentials that can read it).")
    try:
        if ssm is None:
            import boto3

            ssm = boto3.client("ssm")
        value = str(ssm.get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"]).strip()
    except Exception as error:   # noqa: BLE001 - said as the reason the lead was not embedded
        raise EmbeddingUnavailable(f"The OpenAI key could not be read from SSM parameter {parameter}: {type(error).__name__}: {str(error)[:200]}") from error
    if not value:
        raise EmbeddingUnavailable(f"SSM parameter {parameter} holds no value.")
    return value


def _post(key: str, body: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request("https://api.openai.com/v1/embeddings", data=json.dumps(body).encode("utf-8"),
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # nosec B310 - fixed OpenAI endpoint
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise EmbeddingUnavailable(f"The embedding request failed: HTTP {error.code}") from error
    except Exception as error:   # noqa: BLE001 - the network, a timeout or a bad answer
        raise EmbeddingUnavailable(f"The embedding request failed: {type(error).__name__}: {str(error)[:200]}") from error


def embed_lead(text: str, *, key: str | None = None, post: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None) -> LeadEmbedding:
    """The lead's vector, the model, the tokens billed and the cost. ``key`` and ``post`` are for tests; the defaults read the key and call OpenAI."""
    cut = " ".join(str(text).split())[:MAX_CHARACTERS]
    if not cut:
        raise EmbeddingUnavailable("The lead has no text to embed.")
    model = model_name()
    payload = (post or _post)(key or openai_key(), {"model": model, "input": cut})
    try:
        vector = [float(value) for value in payload["data"][0]["embedding"]]
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise EmbeddingUnavailable("The embedding answer held no vector.") from error
    usage = payload.get("usage") or {}
    tokens = int(usage.get("total_tokens") or usage.get("prompt_tokens") or 0)
    try:
        from papyrus_knowledge_query.services import _record_embedding_usage

        _record_embedding_usage(payload)   # the site's usage ledger, as every other embedding
    except Exception:   # noqa: BLE001 - recording the usage never fails the check; the answer still reports the cost
        pass
    return LeadEmbedding(vector, model, tokens, round(tokens / 1_000_000 * EMBEDDING_USD_PER_MILLION_TOKENS, 8))
