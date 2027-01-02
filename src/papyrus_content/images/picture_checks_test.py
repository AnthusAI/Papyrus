import io

import pytest
from PIL import Image

from papyrus_content.picture_limits import MAX_PICTURE_BYTES, MAX_PICTURE_PIXELS

from .picture_checks import PictureProblem, inspect_picture, shape_problem, sniff_type

SVG = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="160" height="90" viewBox="0 0 160 90"><rect width="160" height="90"/></svg>'


def encoded(width, height, fmt):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (10, 20, 30)).save(buffer, fmt)
    return buffer.getvalue()


@pytest.mark.parametrize("fmt, media_type", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("GIF", "image/gif"), ("WEBP", "image/webp"), ("AVIF", "image/avif")])
def test_each_story_picture_type_is_read_from_its_first_bytes_and_decodes(fmt, media_type):
    data = encoded(64, 32, fmt)
    assert sniff_type(data) == media_type
    found = inspect_picture(data, media_type)
    assert (found.media_type, found.width, found.height) == (media_type, 64, 32)


def test_an_svg_is_a_picture_with_a_shape_and_a_pdf_is_not():
    assert inspect_picture(SVG, "image/svg+xml").width == 160 and sniff_type(b"%PDF-1.4") is None


def test_the_type_is_the_stored_bytes_not_the_claim():
    with pytest.raises(PictureProblem, match="image/jpeg, not the image/png"):
        inspect_picture(encoded(8, 8, "JPEG"), "image/png")


def test_an_svg_that_declares_entities_or_has_no_size_is_refused():
    with pytest.raises(PictureProblem, match="entities"):
        inspect_picture(b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"></svg>', "image/svg+xml")
    with pytest.raises(PictureProblem, match="width and height"):
        inspect_picture(b'<svg xmlns="http://www.w3.org/2000/svg"></svg>', "image/svg+xml")


def test_a_truncated_picture_does_not_decode():
    with pytest.raises(PictureProblem, match="does not decode"):
        inspect_picture(encoded(64, 64, "PNG")[:60], "image/png")


def test_the_size_and_pixel_limits_are_the_measured_ones():
    with pytest.raises(PictureProblem, match="size limit is 10 MB"):
        inspect_picture(b"\x89PNG\r\n\x1a\n" + b"0" * MAX_PICTURE_BYTES, "image/png")
    wide = encoded(MAX_PICTURE_PIXELS // 8000 + 1, 8000, "PNG")
    with pytest.raises(PictureProblem, match="million pixels"):
        inspect_picture(wide, "image/png")


def test_a_dark_twin_must_have_the_light_pictures_shape_within_half_a_percent():
    light = inspect_picture(encoded(1000, 500, "PNG"), "image/png")
    assert shape_problem(light, inspect_picture(encoded(1002, 500, "PNG"), "image/png")) is None
    assert "differ by more than 0.5%" in shape_problem(light, inspect_picture(encoded(1010, 500, "PNG"), "image/png"))
