"""One page is one Reference however a host's own page controls spell its address (monitoring.canonical_url)."""
from papyrus_content.monitoring import canonical_url
from papyrus_content.reference_identity import canonical_url_key


def test_a_hugging_face_model_page_is_one_address_under_every_page_control():
    model_page = "https://huggingface.co/openai/whisper-large-v3"
    for page_control in ("hardware=gtx-1630", "hardware=t40", "inference_provider=fal-ai", "library=transformers", "local-app=pi"):
        assert canonical_url(f"{model_page}?{page_control}") == model_page
        assert canonical_url_key(f"https://www.huggingface.co/openai/whisper-large-v3?{page_control}") == canonical_url_key(model_page)


def test_a_parameter_that_picks_a_document_is_kept_on_hugging_face():
    assert canonical_url("https://huggingface.co/models?search=whisper&hardware=t40") == "https://huggingface.co/models?search=whisper"
    assert canonical_url("https://huggingface.co/datasets/acme/corpus/viewer?row=12") == "https://huggingface.co/datasets/acme/corpus/viewer?row=12"


def test_the_same_names_are_kept_on_every_other_host():
    for address_that_needs_its_query in ("https://example.org/catalogue?hardware=t40", "https://docs.example.org/guide?library=transformers",
                                         "https://platform.claude.com/docs/en/release-notes/overview?entry=september-30-2026"):
        assert canonical_url(address_that_needs_its_query) == address_that_needs_its_query
