"""The public id and address shown beside the lineage id in stories show, list and search (PPY-1db4fe9c)."""
import json

from . import command_registry  # noqa: F401  (loads the grammar groups in order)
from . import story_public_mapping as mapping
from .grammar.search_verbs import _story_lines
from .grammar.stories import _show_lines
from .search_document.entries import story_entry
from .search_document.query import story_row
from .story_public_id import computed_public_id

LINEAGE = "content-item-the-sound-1a2b3c4d"
ID = computed_public_id(LINEAGE)


def settings(tmp_path):
    (tmp_path / "projection.json").write_text(json.dumps({"site": {"productionUrl": "https://machines.example/"},
                                                           "urls": {"storyAddress": "id", "style": "directory", "types": {"article": {"base": "articles"}}}}))
    return {"PAPYRUS_SITE_STATIC_DIR": str(tmp_path)}


def test_the_public_id_of_a_row_is_the_hash_of_its_group_or_its_pin():
    assert mapping.public_id_of({"lineageId": LINEAGE}) == ID
    assert mapping.public_id_of({"lineageId": f"{LINEAGE}--es", "languageGroupId": f"acme#{LINEAGE}"}) == ID
    assert mapping.public_id_of({"lineageId": f"{LINEAGE}--es", "sourceLineageId": LINEAGE}) == ID
    assert mapping.public_id_of({"lineageId": LINEAGE, "metadata": json.dumps({"publicId": "0a0a0a0a"})}) == "0a0a0a0a"
    assert mapping.public_id_of({"lineageId": LINEAGE, "publicId": "0b0b0b0b"}) == "0b0b0b0b"


def test_the_address_comes_from_the_sites_own_url_settings(tmp_path):
    [row] = mapping.with_public_mapping([{"lineageId": LINEAGE, "type": "article", "slug": "the-sound"}], settings(tmp_path))
    assert row["publicId"] == ID and row["publicPath"] == f"/articles/{ID}/the-sound/" and row["publicUrl"] == f"https://machines.example/articles/{ID}/the-sound/"


def test_a_site_whose_settings_are_not_known_still_gives_the_id(tmp_path):
    [row] = mapping.with_public_mapping([{"lineageId": LINEAGE, "type": "article", "slug": "the-sound"}], {"PAPYRUS_SITE_STATIC_DIR": str(tmp_path)})
    assert row["publicId"] == ID and row["publicUrl"] is None and row["publicPath"] is None


def test_a_translation_shares_the_id_and_has_no_address_here(tmp_path):
    [row] = mapping.with_public_mapping([{"lineageId": f"{LINEAGE}--es", "sourceLineageId": LINEAGE, "type": "article", "slug": "el-sonido"}], settings(tmp_path))
    assert row["publicId"] == ID and row["publicUrl"] is None


def test_a_search_entry_stores_only_a_pinned_id():
    plain = story_entry({"headStageKey": "k", "lineageId": LINEAGE, "type": "article", "id": "v1"})
    pinned = story_entry({"headStageKey": "k", "lineageId": LINEAGE, "type": "article", "id": "v1", "metadata": {"publicId": "0a0a0a0a"}})
    assert "publicId" not in plain and story_row(plain, 1.0, None)["publicId"] == ID
    assert story_row(pinned, 1.0, None)["publicId"] == "0a0a0a0a"


def test_the_cli_text_shows_the_public_id_and_address_beside_the_lineage_id():
    story = {"lineageId": LINEAGE, "title": "T", "stage": "idea", "status": "draft", "id": "v1", "revision": "r", "publicId": ID, "publicUrl": f"https://m.example/articles/{ID}/t/"}
    lines = _show_lines({"story": story}, {})
    assert f"stories\tshow\tpublic\t{ID}\thttps://m.example/articles/{ID}/t/" in lines
    row = {"starRating": 3, "stage": "published", "status": "published", "publishedAt": "2026-12-01", "updatedAt": None, "title": "T", "headline": None, "lineageId": LINEAGE,
           "publicId": ID, "publicUrl": "https://m.example/x/"}
    [line, _footer] = _story_lines({"stories": [row], "total": 1}, {})
    assert f"\t{LINEAGE}\t{ID}\thttps://m.example/x/\t" in line
