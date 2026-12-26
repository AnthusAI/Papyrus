from __future__ import annotations

# The one place that names the models Papyrus calls when a caller supplies none. Every module that needs a model name
# or the embedding price imports it from here.
HOUSE_LLM_MODEL = "gpt-6-luna"

DEFAULT_REFERENCE_FILTER_MODEL = HOUSE_LLM_MODEL
DEFAULT_REFERENCE_SUMMARY_MODEL = HOUSE_LLM_MODEL
DEFAULT_EDITORIAL_REWRITE_MODEL = HOUSE_LLM_MODEL
DEFAULT_LLM_MODEL = DEFAULT_REFERENCE_FILTER_MODEL
DEFAULT_SMALL_LLM_MODEL = DEFAULT_REFERENCE_SUMMARY_MODEL

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_EMBEDDING_USD_PER_MILLION_TOKENS = 0.02

DEFAULT_OPENAI_TTS_MODEL = "gpt-4o-mini-tts"
