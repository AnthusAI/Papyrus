"""``REFERENCE_INDEX_KEY_FIELDS`` covers every attribute that is a key of a Reference secondary index in amplify/data/schema.ts, and both lists agree."""
from __future__ import annotations

import re
from pathlib import Path

from .reference_feed_keys import REFERENCE_INDEX_KEY_FIELDS, without_null_index_keys

ROOT = Path(__file__).resolve().parents[2]


def schema_index_keys() -> set[str]:
    schema = (ROOT / "amplify/data/schema.ts").read_text()
    block = schema[schema.index("Reference: modelWithoutSubscriptions") if "Reference: modelWithoutSubscriptions" in schema else schema.index("  Reference:"):]
    block = block[:block.index(".authorization(")]
    keys: set[str] = set()
    for partition, sorts in re.findall(r'index\("(\w+)"\)(?:\.sortKeys\(\[([^\]]*)\]\))?', block):
        keys.add(partition)
        keys.update(re.findall(r'"(\w+)"', sorts))
    return keys


def test_the_list_covers_every_key_of_a_reference_index():
    keys = schema_index_keys()
    assert "topicScopeKey" in keys and "sourcePublishedAt" in keys
    assert keys <= set(REFERENCE_INDEX_KEY_FIELDS), sorted(keys - set(REFERENCE_INDEX_KEY_FIELDS))


def test_the_typescript_list_is_the_same():
    source = (ROOT / "lib/reference-feed-keys.ts").read_text()
    block = source[source.index("REFERENCE_INDEX_KEY_FIELDS"):]
    assert tuple(re.findall(r'"(\w+)"', block[:block.index("];")])) == REFERENCE_INDEX_KEY_FIELDS


def test_a_new_row_drops_a_null_index_key_and_keeps_other_nulls():
    assert without_null_index_keys({"id": "r", "sourcePublishedAt": None, "reviewedFeedKey": None, "title": None, "corpusId": "c"}) == {"id": "r", "title": None, "corpusId": "c"}
