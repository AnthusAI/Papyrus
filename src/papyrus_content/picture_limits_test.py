import re
from pathlib import Path

from papyrus_content import picture_limits

ROOT = Path(__file__).resolve().parents[2]


def typescript_limit(name: str) -> int:
    text = (ROOT / "lib/images/picture-limits.ts").read_text()
    found = re.search(rf"export const {name} = ([0-9_]+)(?: \* 1024 \* 1024)?;", text)
    return int(found.group(1).replace("_", "")) * (1024 * 1024 if "* 1024" in found.group(0) else 1)


def test_the_python_and_the_typescript_limits_are_one_number_each():
    assert typescript_limit("MAX_PICTURE_BYTES") == picture_limits.MAX_PICTURE_BYTES == 10 * 1024 * 1024
    assert typescript_limit("MAX_PICTURE_PIXELS") == picture_limits.MAX_PICTURE_PIXELS
    assert typescript_limit("MAX_PICTURE_SIDE") == picture_limits.MAX_PICTURE_SIDE


def test_every_place_that_took_its_own_ten_megabytes_uses_the_one_constant():
    from papyrus_content import story_images
    from papyrus_content.figures import checks
    from papyrus_content.images import examples, generation

    assert examples.MAX_EXAMPLE_BYTES == generation.MAX_PICTURE_BYTES == story_images.MAX_IMAGE_BYTES == checks.MAX_PICTURE_BYTES == picture_limits.MAX_PICTURE_BYTES
    for path in ("lib/newsroom-media.ts", "lib/images/visual-style-admin.ts", "amplify/functions/model-attachment-upload/rules.ts"):
        text = (ROOT / path).read_text()
        assert "picture-limits" in text and "10 * 1024 * 1024" not in text, path


def test_the_reason_for_the_limit_is_written_beside_it_with_its_measurement():
    for path in ("src/papyrus_content/picture_limits.py", "lib/images/picture-limits.ts"):
        text = (ROOT / path).read_text()
        assert "Why 10 MB" in text and "3,008 MB" in text and "1,613 MB" in text, path
