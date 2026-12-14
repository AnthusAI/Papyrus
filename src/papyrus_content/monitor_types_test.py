from pathlib import Path

from .monitor_types import TYPES, reference_markdown, settings_of
from .monitoring import SOURCE_TYPES

DOCS = Path(__file__).resolve().parents[2] / "docs" / "sources-and-monitoring.md"


def test_every_source_type_has_a_reference_entry_and_no_entry_is_for_a_type_that_does_not_exist():
    assert set(TYPES) == set(SOURCE_TYPES), (sorted(set(SOURCE_TYPES) - set(TYPES)), sorted(set(TYPES) - set(SOURCE_TYPES)))
    for name, entry in TYPES.items():
        assert entry["collects"].strip() and entry["cost"].strip(), name
        for setting in settings_of(name):
            assert len(setting) == 4 and all(str(part).strip() for part in (setting[0], setting[1], setting[3])), (name, setting)


def test_the_docs_carry_the_generated_reference_of_every_type():
    text = DOCS.read_text()
    missing = [name for name in SOURCE_TYPES if reference_markdown(name) not in text]
    assert missing == [], f"docs/sources-and-monitoring.md lacks the current reference of {missing}: run `python -c 'from papyrus_content.monitor_types import *'` generation (see the section's note)."
