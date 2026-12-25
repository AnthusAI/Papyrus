import pytest

from ..command_registry import PARITY
from ..hosted_commands import hosted_commands, moved_reference_writes

SWITCH_ON = {"PAPYRUS_MCP_REFERENCE_SINGLE_TENANT": "true", "PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql"}

LIVE_DEDICATED_SITES = {
    "machines-on-machines": {"tenant": "mom-tenant", "single_publication": True, "reference_switch": True},
    "distinctive-mark": {"tenant": "distinctive-tenant", "single_publication": True, "reference_switch": True},
    "shipped": {"tenant": "shipped-tenant", "single_publication": True, "reference_switch": True},
    "anth-us": {"tenant": None, "single_publication": False, "reference_switch": False},
    "threat-intelligence": {"tenant": None, "single_publication": False, "reference_switch": True},
}
SITE_ENVIRONMENT_WITHOUT_SWITCH = {"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql"}


def moved_words_a_site_offers(site: str, environ: dict) -> frozenset[str]:
    description = LIVE_DEDICATED_SITES[site]
    offered = hosted_commands(environ, tenant=description["tenant"], single_publication=description["single_publication"], shared_stack=False)
    return frozenset(PARITY.declarations) & offered


def words_declared_off_the_hosted_tools() -> frozenset[str]:
    return frozenset(words for words, declaration in PARITY.declarations.items() if not declaration.offered_on_hosted_tools)


@pytest.mark.parametrize("site", sorted(LIVE_DEDICATED_SITES))
def test_a_live_dedicated_site_offers_every_moved_verb_except_those_declared_off_the_hosted_tools(site):
    offered = moved_words_a_site_offers(site, SWITCH_ON)
    assert offered == frozenset(PARITY.declarations) - words_declared_off_the_hosted_tools()


@pytest.mark.parametrize("site", sorted(LIVE_DEDICATED_SITES))
def test_without_the_reference_switch_a_site_loses_only_the_moved_reference_writes(site):
    offered = moved_words_a_site_offers(site, {"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql"})
    expected = frozenset(PARITY.declarations) - words_declared_off_the_hosted_tools() - moved_reference_writes()
    assert offered == expected


def test_a_shared_stack_offers_only_the_verbs_declared_for_it():
    offered = hosted_commands(SWITCH_ON, tenant="shared-tenant", single_publication=True, shared_stack=True)
    declared_for_the_shared_stack = frozenset(words for words, declaration in PARITY.declarations.items() if declaration.offered_on_shared_stack)
    assert frozenset(PARITY.declarations) & offered <= declared_for_the_shared_stack


@pytest.mark.parametrize("site", sorted(LIVE_DEDICATED_SITES))
def test_each_live_site_offers_the_number_of_moved_verbs_its_reference_switch_allows(site):
    description = LIVE_DEDICATED_SITES[site]
    environment = SWITCH_ON if description["reference_switch"] else SITE_ENVIRONMENT_WITHOUT_SWITCH
    total = len(PARITY.declarations) - len(words_declared_off_the_hosted_tools())
    expected = total if description["reference_switch"] else total - len(moved_reference_writes())
    assert len(moved_words_a_site_offers(site, environment)) == expected
