"""Renditions a page render makes for itself when the upload's have not arrived (features_backend/site/renditions.feature has the end to end scenarios)."""

from papyrus_content.markus_renderer.images import ImagePipeline
from papyrus_content.renditions import (
    DirectoryRenditionStore,
    RenditionCatalog,
    RenditionSettings,
    make_missing_renditions,
    media_store_from_environment,
    meta_key,
)


def _png() -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(out, "PNG")
    return out.getvalue()


def _setup(tmp_path, with_original=True):
    settings = RenditionSettings(pipeline=ImagePipeline())
    site, media = DirectoryRenditionStore(tmp_path / "site"), DirectoryRenditionStore(tmp_path / "media")
    if with_original:
        media.put("media/assets/1/figure.png", _png(), cache_control="no-store")
    catalog = RenditionCatalog(site, settings.pipeline)
    catalog.prefetch(["assets/1/figure.png", "assets/1/figure.dark.png"])
    return settings, site, media, catalog


def test_missing_renditions_are_made_from_the_stored_original(tmp_path):
    settings, site, media, catalog = _setup(tmp_path)
    made = make_missing_renditions(catalog, settings, site, ["assets/1/figure.png", "assets/1/figure.dark.png"], media)
    assert made == ["assets/1/figure.png"]   # the dark twin was never stored: left alone
    assert site.get(meta_key(settings.pipeline, "assets/1/figure.png")) is not None
    catalog.prefetch(["assets/1/figure.png"])
    assert catalog.record("assets/1/figure.png")["source"] == "assets/1/figure.png"


def test_a_picture_with_no_original_stays_missing(tmp_path):
    settings, site, media, catalog = _setup(tmp_path, with_original=False)
    assert make_missing_renditions(catalog, settings, site, ["assets/1/figure.png"], media) == []
    assert catalog.missing(["assets/1/figure.png"]) == ["assets/1/figure.png"]


def test_no_media_store_makes_nothing(tmp_path):
    settings, site, _, catalog = _setup(tmp_path)
    assert make_missing_renditions(catalog, settings, site, ["assets/1/figure.png"], None) == []


def test_a_media_store_that_cannot_be_read_leaves_the_picture_missing(tmp_path):
    settings, site, _, catalog = _setup(tmp_path)

    class Denied:
        def get(self, key):
            raise PermissionError(key)

    assert make_missing_renditions(catalog, settings, site, ["assets/1/figure.png"], Denied()) == []


def test_the_media_store_is_named_by_the_environment():
    assert media_store_from_environment({}) is None
    assert media_store_from_environment({"PAPYRUS_MEDIA_BUCKET_NAME": " "}) is None
