"""Which grammar commands the hosted tools function offers on one site, for each combination of the site's facts."""
import itertools

import pytest

from . import hosted_commands as hosted
from .command_registry import BY_PATH, STAFF_COMMAND_WORDS
from .hosted_commands import hosted_commands

READS = {"references show", "references search", "references list"}
DECISIONS = {"references approve", "references reject", "references set-rating"}
WRITES = {"references create", "references clear-rating", "references set-section", "references concepts link", "references concepts unlink", "references related link"}
KNOWLEDGE = {"knowledge proposals list", "knowledge proposals show", "knowledge proposals approve", "knowledge proposals reject", "knowledge related list",
             "knowledge concepts adopt", "knowledge sections list", "knowledge sections show", "knowledge sections create", "knowledge relations list",
             "knowledge sections update", "knowledge sections list-concepts", "knowledge sections link-concept", "knowledge sections unlink-concept"}
UNKEYED_OTHERS = {"knowledge concepts show", "knowledge concepts search", "stories evidence list", "assignments list", "assignments show", "reviews list", "reviews show", "reviews answer"}
LINKS = {"stories references link", "stories references unlink", "stories concepts link", "stories concepts unlink"}
DISCOVERY = {"stories list", "stories search", "references list", "references search"}
NEVER = {"stories save-revision-from-files", "procedures register"}
VISUAL_ONLY_LOCALLY = hosted.HOSTED_UNAVAILABLE_COMMANDS
WIRED = {"PAPYRUS_IMAGE_ROUNDS_ENABLED": "true", "PAPYRUS_AGENT_PUBLICATION_ID": "news", "PAPYRUS_GRAPHQL_ENDPOINT": "https://x", "PAPYRUS_IMAGE_KEY_PARAMETERS": '{"openai": "/k"}'}


def offered(*, tenant=None, single=False, switch=False, bucket=True, draft=False, request=False, **environment):
    env = {"PAPYRUS_MCP_REFERENCE_SINGLE_TENANT": "true" if switch else "", "PAPYRUS_SEARCH_DOCUMENT_BUCKET": "bucket" if bucket else "",
           "PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true" if draft else "", "PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED": "true" if request else "", **environment}
    return hosted_commands(env, tenant=tenant, single_publication=single)


def test_every_command_is_offered_by_default_except_what_a_site_cannot_serve():
    found = offered(switch=True, draft=True, request=True)
    assert found <= STAFF_COMMAND_WORDS
    assert not found & (NEVER | VISUAL_ONLY_LOCALLY | hosted.IMAGE_ROUND_COMMANDS)
    assert STAFF_COMMAND_WORDS - found - NEVER - VISUAL_ONLY_LOCALLY - hosted.IMAGE_ROUND_COMMANDS - hosted.SYSTEM_READ_COMMANDS == set()   # a new grammar command is offered unless a set removes it


@pytest.mark.parametrize("tenant,single,switch", list(itertools.product((None, "t"), (False, True), (False, True))))
def test_tenant_declaration_and_switch_decide_the_reference_and_unkeyed_commands(tenant, single, switch):
    found = offered(tenant=tenant, single=single, switch=switch)
    if tenant is None:
        assert READS <= found and (DECISIONS | WRITES) <= found if switch else not (DECISIONS | WRITES) & found
        assert KNOWLEDGE <= found and UNKEYED_OTHERS <= found and LINKS <= found and "assignments create" in found
        return
    assert "assignments create" not in found
    # rows with no tenant key are offered on a tenant backend only where it declares that it serves one publication
    assert ((KNOWLEDGE | UNKEYED_OTHERS | LINKS) <= found) is single
    assert single or not (KNOWLEDGE | UNKEYED_OTHERS | LINKS) & found
    assert (READS <= found) is single and (not READS & found if not single else True)
    assert ((DECISIONS | WRITES) <= found) is (switch and single)
    assert not (DECISIONS | WRITES) & found if not (switch and single) else True
    assert ("references text show" in found) is single


def test_the_operator_commands_of_references_and_guidelines_are_offered_and_the_link_follows_the_reference_writes():
    assert {"references related link", "guidelines context show"} <= offered(switch=True)
    assert "guidelines context show" in offered() and "guidelines context show" in offered(tenant="t", single=True)
    assert "references related link" not in offered()   # no declaration or switch on a backend that has none: withheld like the other Reference writes
    assert "references related link" not in offered(tenant="t")
    assert "references related link" not in offered(tenant="t", single=True)
    assert "references related link" not in offered(tenant="t", switch=True)
    assert "references related link" in offered(tenant="t", single=True, switch=True)


def test_the_search_commands_stay_offered_without_the_search_document_bucket_and_say_so_when_called():
    assert DISCOVERY <= offered()
    assert DISCOVERY <= offered(bucket=False)
    assert DISCOVERY <= offered(bucket=False, tenant="t", single=True, switch=True)


def test_the_lists_read_table_indexes_and_stay_offered_without_the_search_document_bucket():
    assert {"stories list", "references list"} <= offered(bucket=False)
    assert {"stories list", "references list"} <= offered(bucket=False, tenant="t", single=True, switch=True)


def test_save_and_request_publish_need_their_switches_and_request_needs_no_tenant():
    assert "stories save-revision" not in offered() and "stories save-revision" in offered(draft=True)
    assert "stories request-publish" not in offered() and "stories request-publish" in offered(request=True)
    assert "stories request-publish" not in offered(request=True, tenant="t") and "stories save-revision" in offered(draft=True, tenant="t")


def test_visual_commands_need_a_single_publication_on_a_tenant_backend():
    visual = hosted.VISUAL_COMMANDS - hosted.HOSTED_UNAVAILABLE_COMMANDS - hosted.IMAGE_ROUND_COMMANDS
    assert visual and visual <= offered()
    assert not visual & offered(tenant="t")
    assert visual <= offered(tenant="t", single=True)


def test_images_generate_is_offered_only_where_the_site_hands_rounds_to_its_runner():
    assert not hosted.IMAGE_ROUND_COMMANDS & offered()
    assert hosted.IMAGE_ROUND_COMMANDS <= offered(**WIRED)
    for missing in ("PAPYRUS_AGENT_PUBLICATION_ID", "PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_IMAGE_KEY_PARAMETERS", "PAPYRUS_IMAGE_ROUNDS_ENABLED"):
        assert not hosted.IMAGE_ROUND_COMMANDS & offered(**{**WIRED, missing: ""})
    assert not hosted.IMAGE_ROUND_COMMANDS & offered(tenant="t", **WIRED)   # a backend that serves several publications has no round of its own


def test_a_system_read_needs_its_source_to_be_configured():
    assert offered() & hosted.SYSTEM_READ_COMMANDS == {"system config show", "system corpora show"}
    found = offered(PAPYRUS_CMS_AMPLIFY_APP_ID="app", PAPYRUS_TENANT_ID="t", PAPYRUS_MONITORING_TABLE_PARAMETER="/p")
    assert found & hosted.SYSTEM_READ_COMMANDS == hosted.SYSTEM_READ_COMMANDS


def test_a_phrase_that_is_not_a_grammar_verb_is_refused_when_a_set_is_built():
    from .command_registry import verb_words

    assert verb_words("stories show") == {"stories show"}
    with pytest.raises(ValueError, match="Not grammar words"):
        verb_words("stories_show")
    assert all(tuple(phrase.split()) in BY_PATH for found in hosted.ALL_SETS for phrase in found)


def test_a_publish_request_needs_the_switch_and_a_backend_that_owns_its_rows():
    assert "stories request-publish" in offered(request=True)
    assert "stories request-publish" not in offered()
    assert "stories request-publish" not in offered(tenant="t", request=True)
    assert "stories request-publish" not in offered(tenant="t", single=False)
    assert "stories request-publish" in offered(tenant="t", single=True, request=True)
    assert "stories request-publish" not in offered(tenant="t", single=True)


def test_a_shared_stack_offers_search_of_the_tenants_own_document_where_the_bucket_is_wired():
    from .hosted_commands import TENANT_DOCUMENT_SEARCH, hosted_commands

    wired = hosted_commands({"PAPYRUS_SEARCH_DOCUMENT_BUCKET": "bucket"}, tenant="alpha", single_publication=False, shared_stack=True)
    assert TENANT_DOCUMENT_SEARCH <= wired and "references list" not in wired and "references show" not in wired
    assert "references search" not in hosted_commands({}, tenant="alpha", single_publication=False, shared_stack=True)
    # a dedicated tenant backend that declares no publication is unchanged
    assert "references search" not in hosted_commands({"PAPYRUS_SEARCH_DOCUMENT_BUCKET": "bucket"}, tenant="alpha", single_publication=False, shared_stack=False)
