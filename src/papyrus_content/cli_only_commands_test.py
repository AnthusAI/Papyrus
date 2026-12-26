import json

import pytest

from . import parity_ledger as ledger
from .command_registry import CLI_ANY, GRAMMAR, OPERATOR_WRITE, REGISTRY, STAFF_COMMAND_WORDS
from .hosted_commands import hosted_commands
from .staff_system import CMS_APP_ENV, MONITORING_PARAMETER_ENV, TENANT_ENV

LANES_THAT_ARE_COMMAND_LINE_ONLY = {OPERATOR_WRITE, CLI_ANY}
ENVIRONMENT_THAT_SWITCHES_EVERYTHING_ON = {
    "PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED": "true", "PAPYRUS_MCP_STORY_DRAFT_ENABLED": "true", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT": "true",
    "PAPYRUS_SEARCH_DOCUMENT_BUCKET": "bucket", "PAPYRUS_IMAGE_ROUNDS_ENABLED": "true", "PAPYRUS_AGENT_PUBLICATION_ID": "publication",
    "PAPYRUS_GRAPHQL_ENDPOINT": "https://example.test/graphql", "PAPYRUS_IMAGE_KEY_PARAMETERS": json.dumps({"openai": "/parameter"}),
    CMS_APP_ENV: "app", TENANT_ENV: "tenant", MONITORING_PARAMETER_ENV: "/monitoring",
}


@pytest.fixture(scope="module")
def files():
    return ledger.load_ledger_files()


def words_of_command_line_only_verbs() -> dict[str, str]:
    return {verb.words: verb.lane for verb in GRAMMAR if verb.lane in LANES_THAT_ARE_COMMAND_LINE_ONLY}


def registered_verbs_withheld_on_every_site() -> set[str]:
    offered: set[str] = set()
    for tenant in (None, "tenant"):
        for single_publication in (True, False):
            for shared_stack in (True, False):
                offered |= hosted_commands(ENVIRONMENT_THAT_SWITCHES_EVERYTHING_ON, tenant=tenant, single_publication=single_publication, shared_stack=shared_stack)
    return set(STAFF_COMMAND_WORDS) - offered


def cli_flags_that_are_not_local_inputs() -> dict[str, list[str]]:
    return {verb.words: sorted(name for name in verb.cli_flags if name not in verb.local_inputs) for verb in GRAMMAR if any(name not in verb.local_inputs for name in verb.cli_flags)}


def test_every_ledger_file_is_named_for_its_item_and_no_key_is_in_two_files(files):
    wrong_names = [stem for stem, body in files.items() if body.get("item") != stem]
    assert wrong_names == [], f"These ledger files hold another item than their name says: {wrong_names}"
    assert ledger.duplicated_keys(files) == []


def test_every_command_line_only_verb_has_exactly_one_entry(files):
    missing = sorted(set(words_of_command_line_only_verbs()) - set(ledger.entries_of("verbs", files)))
    assert missing == [], (
        f"These verbs exist only on the command line (or need AWS credentials) and have no entry in data/cli_only/: {missing}. "
        "Give the verb a hosted route so the connector has it too, or add an entry to the file of its work item that says why it cannot."
    )


def test_a_verb_that_moved_onto_both_surfaces_is_removed_from_the_ledger(files):
    still_command_line_only = words_of_command_line_only_verbs()
    stale = sorted(words for words in ledger.entries_of("verbs", files) if words not in still_command_line_only)
    assert stale == [], f"These verbs are on both surfaces now; remove them from their file in data/cli_only/: {stale}"


def test_each_verb_entry_has_a_known_category_a_written_reason_and_what_its_category_needs(files):
    lanes = words_of_command_line_only_verbs()
    problems = []
    for words, (_, entry) in ledger.entries_of("verbs", files).items():
        problems += ledger.problems_with_verb_entry(words, entry, lanes.get(words))
    assert problems == []


def test_the_temporary_categories_stay_under_a_ceiling_that_only_goes_down(files):
    ceiling = ledger.stored_ceiling(files)
    assert ceiling <= ledger.HIGHEST_CEILING_EVER, f"The ceiling may only be lowered: it is {ceiling} and was never above {ledger.HIGHEST_CEILING_EVER}."
    count = ledger.temporary_entry_count(files)
    assert count <= ceiling, f"{count} verbs are in the temporary categories (move, delete) but the ceiling is {ceiling}. Move the verb or give it a lasting category."


def test_every_registered_verb_the_hosted_tools_withhold_everywhere_has_a_written_reason(files):
    withheld = registered_verbs_withheld_on_every_site()
    entries = ledger.entries_of("hosted_withheld", files)
    assert sorted(withheld - set(entries)) == [], "These registered verbs are removed by hosted_commands on every site and have no entry in hosted_withheld."
    assert sorted(set(entries) - withheld) == [], "These verbs are offered by the hosted tools now; remove them from hosted_withheld."
    assert [words for words, (_, entry) in entries.items() if not ledger.is_a_written_reason(entry.get("reason"))] == []


def test_every_cli_flag_that_is_not_a_local_input_has_a_written_reason(files):
    flags = cli_flags_that_are_not_local_inputs()
    entries = ledger.entries_of("non_local_cli_flags", files)
    assert sorted(set(flags) - set(entries)) == [], "These verbs declare cli_flags that are not local files and have no entry in non_local_cli_flags."
    assert sorted(set(entries) - set(flags)) == [], "These verbs no longer declare such flags; remove their entries."
    problems = [words for words, (_, entry) in entries.items() if entry["flags"] != flags[words] or not ledger.is_a_written_reason(entry.get("reason"))]
    assert problems == []


def test_no_new_operator_branch_appears_outside_the_recorded_list(files):
    recorded = files["GW1"]["operator_branches"]
    found = ledger.operator_branch_counts()
    new_files = sorted(set(found) - set(recorded))
    assert new_files == [], f"New principal.is_operator branches in {new_files}. Write the reason in operator_branches of GW1.json, or do not branch on the operator."
    grown = {path: count for path, count in found.items() if count > recorded[path]["count"]}
    assert grown == {}, f"These files have more principal.is_operator branches than recorded: {grown}"
    assert [path for path, entry in recorded.items() if not ledger.is_a_written_reason(entry.get("reason"))] == []
    assert [path for path in recorded if path not in found] == [], "These files no longer branch on the operator; remove them from operator_branches."


def test_every_registered_command_without_a_command_line_form_has_a_written_reason(files):
    unavailable = {command.route for command in REGISTRY if not command.cli_available}
    entries = ledger.entries_of("cli_unavailable_commands", files)
    assert sorted(unavailable - set(entries)) == [], "These registered commands have cli_available=False and no written reason."
    assert sorted(set(entries) - unavailable) == [], "These commands have a command-line form now; remove their entries."
    assert [route for route, (_, entry) in entries.items() if not ledger.is_a_written_reason(entry.get("reason"))] == []
