import json
from pathlib import Path

from .command_registry import CLI_ANY, GRAMMAR, OPERATOR_WRITE

BASELINE_PATH = Path(__file__).parent / "data" / "cli_only_commands.json"
LANES_THAT_ARE_COMMAND_LINE_ONLY = {OPERATOR_WRITE, CLI_ANY}


def load_baseline() -> dict:
    return json.loads(BASELINE_PATH.read_text())


def words_of_command_line_only_verbs() -> dict[str, str]:
    return {verb.words: verb.lane for verb in GRAMMAR if verb.lane in LANES_THAT_ARE_COMMAND_LINE_ONLY}


def test_every_command_line_only_verb_has_a_written_category_and_a_board_item():
    baseline = load_baseline()
    missing = sorted(set(words_of_command_line_only_verbs()) - set(baseline["verbs"]))
    assert missing == [], (
        f"These verbs exist only on the command line (or need AWS credentials) and have no entry in {BASELINE_PATH.name}: {missing}. "
        "Give the verb a hosted route so the connector has it too, or add an entry that says why it cannot, with the board item that tracks it."
    )


def test_a_verb_that_moved_onto_both_surfaces_is_removed_from_the_list():
    baseline = load_baseline()
    still_command_line_only = words_of_command_line_only_verbs()
    stale = sorted(words for words in baseline["verbs"] if words not in still_command_line_only)
    assert stale == [], f"These verbs are on both surfaces now; remove them from {BASELINE_PATH.name}: {stale}"


def test_each_entry_names_a_known_category_the_lane_it_has_and_a_board_item():
    baseline = load_baseline()
    lanes = words_of_command_line_only_verbs()
    problems = []
    for words, entry in baseline["verbs"].items():
        if entry["category"] not in baseline["categories"]:
            problems.append(f"{words}: unknown category {entry['category']}")
        if words in lanes and entry["lane"] != lanes[words]:
            problems.append(f"{words}: listed as lane {entry['lane']} but is {lanes[words]}")
        if not entry["tracked"].startswith("PPY-"):
            problems.append(f"{words}: no board item")
    assert problems == []
