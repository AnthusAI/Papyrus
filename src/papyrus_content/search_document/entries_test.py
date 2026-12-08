from .entries import needs_text, reference_entry, shard_of, story_entry, tokens
from .fakes import reference_row, story_row


def test_story_entry_comes_from_the_head_row_with_dek_blurb_and_stars():
    row = story_row(title="School board votes", slug="school-board-votes", starRating=4, section="local", language="en",
                    metadata='{"frontMatterYaml": "dek: A close call\\nsubtitle: Late night\\nblurb: Short blurb"}', bodyMarkus="Budget talks went long.")
    entry = story_entry(row)
    assert entry["dek"] == "A close call" and entry["subtitle"] == "Late night" and entry["blurb"] == "Short blurb" and entry["starRating"] == 4
    assert entry["id"] == "story-1-v1" and entry["lineageId"] == "story-1" and entry["section"] == "local"
    assert entry["prediction"] is None and entry["curationStatus"] is None
    assert " school " in entry["fieldTokens"] and " close " in entry["fieldTokens"] and " budget " in entry["textTokens"] and " budget " not in entry["fieldTokens"]
    assert story_entry(story_row(head=False)) is None   # a row without headStageKey is not the head
    assert story_entry(story_row(type="doctrine")) is None   # not a Story type
    assert len(story_entry(story_row(metadata='{"frontMatterYaml": "blurb: ' + "x" * 400 + '"}'))["blurb"]) <= 240


def test_tokens_are_distinct_capped_and_skip_stop_words():
    assert tokens("The Café and the café, a 12345678 budget 2026 x", 50) == " cafe budget 2026 "
    assert tokens("alpha beta gamma delta", 2) == " alpha beta "
    assert tokens("alpha beta gamma", 5, exclude=frozenset({"beta"})) == " alpha gamma "
    assert tokens("", 5) == "" and tokens("a the of", 5) == ""
    assert tokens("w" * 41 + " ok", 5) == " ok "


def test_reference_entry_only_for_a_current_reference_in_a_feed():
    row = reference_row(title="Agent memory", cardSummary="A summary " * 50, predictedAcceptProbability=0.8, curationSectionId="sec-1", medium="video")
    entry = reference_entry(row, text="Long captured text about recollection.")
    assert entry["prediction"] == 0.8 and entry["section"] == "sec-1" and entry["type"] == "video" and entry["textIndexed"] is True
    assert len(entry["summary"]) <= 240 and " recollection " in entry["textTokens"] and " memory " in entry["fieldTokens"]
    assert " example " in entry["fieldTokens"] and " https " not in entry["fieldTokens"]   # address noise is dropped
    assert reference_entry(reference_row(feedStateKey=None), text="x") is None   # archived: in no feed
    assert reference_entry(reference_row(versionState="superseded"), text="x") is None
    assert reference_entry(row, text=None)["textIndexed"] is False   # a failed read shows in the entry


def test_reference_text_tokens_survive_a_change_that_does_not_reread_text():
    first = reference_entry(reference_row(), text="Remember recollection")
    rated = reference_entry(reference_row(starRating=5), text=None, previous=first, text_read=False)
    assert rated["starRating"] == 5 and rated["textTokens"] == first["textTokens"] and rated["textIndexed"] is True
    old, new = reference_row(), reference_row()
    assert needs_text(None, new) and not needs_text(old, new)
    assert needs_text(old, reference_row(captureState="failed")) and needs_text(old, reference_row(contentHash="h2")) and needs_text(old, reference_row(version=2))
    assert needs_text(reference_row(feedStateKey=None), new)


def test_a_lineage_always_lands_in_the_same_shard():
    assert shard_of("stories", "story-1") == shard_of("stories", "story-1") and 0 <= shard_of("references", "ref-1") < 64
