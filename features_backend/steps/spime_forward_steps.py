"""Assertions at the local real-write export and published-reader boundaries."""

import base64
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from behave import given, then
from PIL import Image

from features_backend.fixtures.spime_forward import LINEAGE, SENTINEL, generate


@given("the newsroom captures its calibration article from the first draft forward")
def capture_article(context):
    output = TemporaryDirectory()
    context.add_cleanup(output.cleanup)
    context.forward_dir = Path(output.name)
    context.forward = generate(context.forward_dir)


@then("its paginated staff history identifies the seven drafts and both chart uploads")
def staff_history(context):
    rows = context.forward["events"]
    assert all(row["lineageId"] == LINEAGE for row in rows)
    assert [row["eventKey"] for row in rows] == sorted({row["eventKey"] for row in rows}, reverse=True)
    private = [row for row in rows if row["visibility"] == "private"]
    kinds = Counter(row["kind"] for row in private)
    assert kinds == {"revision_saved": 7, "image_changed": 4, "checklist_changed": 1, "stage_changed": 1}, kinds
    # The caption change and the unpublished draft each carry the replacement asset forward.
    uploads = [row for row in private if row["kind"] == "image_changed"]
    assert {"probe.png", "probe-reference.png"} == {row["after"]["storagePath"].rsplit("/", 1)[1] for row in uploads}
    initial, replacement = uploads[-1], uploads[-2]
    assert initial["occurredAt"].endswith("09:18:00.000Z")
    assert replacement["occurredAt"].endswith("09:23:00.000Z")
    assert initial["provenance"]["agentProduct"] == replacement["provenance"]["agentProduct"] == "Bench notebook"


@then("its reader timeline dates only the six publications")
def reader_dates(context):
    data = context.forward
    publications = [row for row in data["events"] if row["visibility"] == "public"]
    assert [row["kind"] for row in publications] == [
        "revision_published",
        "revision_published",
        "revision_published",
        "public_metadata_changed",
        "revision_published",
        "first_publication",
    ]
    story = data["story"]
    assert story["versionNumber"] == 6 and story["rolloutAt"] < story["publishedAt"] < story["updatedAt"]
    assert story["publishedAt"] == "2026-12-01T09:05:00Z" and story["updatedAt"] == "2026-12-07T09:30:00.000Z"
    assert data["events"][0]["occurredAt"] == "2026-12-08T09:33:00.000Z"
    checks = data["checkpoints"]
    assert [(step["publicEvents"], step["staffEvents"]) for step in checks] == [
        (1, 4),
        (2, 6),
        (3, 8),
        (3, 10),
        (4, 11),
        (4, 13),
        (5, 14),
        (6, 17),
        (6, 19),
    ]
    assert checks[0]["readerUpdatedAt"] is None
    for index in (3, 5, 8):
        assert checks[index]["readerUpdatedAt"] == checks[index - 1]["readerUpdatedAt"]


@then("the comparisons show the published text, byline, figure replacement and caption")
def reader_comparisons(context):
    shots = context.forward["snapshots"]
    assert [shot["number"] for shot in shots] == list(range(1, 7))
    assert len({shot["snapshotId"] for shot in shots}) == 6
    assert [shot["byline"] for shot in shots[:3]] == ["Bench team", "Bench team", "Calibration team"]
    raw = (context.forward_dir / "reader-spime.html").read_text()
    assert SENTINEL not in raw
    from features_backend.fixtures.spime_page import opened_history

    page = opened_history("<main>" + raw + "</main>", lambda key: (context.forward_dir / key).read_bytes())
    history, = page.xpath('.//details[@class="spime"]')
    assert "open" in history.attrib and not history.xpath(".//li/details[@open]")
    entries = history.xpath(".//ol/li")
    dates = [entry.xpath(".//time/@datetime")[0] for entry in entries]
    assert len(dates) == 6 and dates == sorted(dates, reverse=True)
    caption, replacement, addition, byline, text, first = entries
    assert "First published" in first.text_content()
    assert "26 °C" in text.text_content() and "Version 2" in text.text_content()
    assert "Bench notebook" in text.text_content() and "Model version unavailable" in text.text_content()
    assert byline.xpath('.//section[@class="spime-before"]//dd/text()') == ["Bench team"]
    assert byline.xpath('.//section[@class="spime-after"]//dd/text()') == ["Calibration team"]
    assert "The reference sensor stayed at 21 °C throughout the warm-up." in caption.text_content()

    def thumbnails(entry):
        return [base64.b64decode(src.split(",", 1)[1], validate=True) for src in entry.xpath(".//img/@src")]

    (original,) = thumbnails(addition)
    before, after = thumbnails(replacement)
    assert before == original and after != original
    assert thumbnails(caption) == [after, after]
    assert replacement.xpath(".//img/@alt") == [
        "The probe rises from 22 to 26 degrees.",
        "The probe warms while the reference holds at 21 degrees.",
    ]
    for shot, expected in zip(shots[3:], (original, after, after)):
        (img,) = shot["media"].values()
        path = context.forward_dir / img["file"]
        assert path.read_bytes() == expected
        with Image.open(path) as rendition:
            assert rendition.format == "WEBP" and rendition.size == (720, 360)
    (final_source,) = context.forward["assets"]
    uploaded = (context.forward_dir / context.forward["assets"][final_source]).read_bytes()
    assert sha256(uploaded).hexdigest() == shots[-1]["media"][final_source]["assetId"]
    private = context.forward_dir / "staff"
    assert SENTINEL in (private / "unpublished-draft.md").read_text()
    for shot in shots[3:5]:
        (source,) = shot["media"]
        assert sha256((private / Path(source).name).read_bytes()).hexdigest() == shot["media"][source]["assetId"]


@then("a second local run reproduces the captured history and image bytes")
def reproducible(context):
    def contents(directory):
        return {file.relative_to(directory): file.read_bytes() for file in directory.rglob("*") if file.is_file()}

    with TemporaryDirectory() as repeat:
        generate(repeat)
        assert contents(context.forward_dir) == contents(Path(repeat))
