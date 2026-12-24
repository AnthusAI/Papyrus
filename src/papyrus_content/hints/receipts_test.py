"""Guidance receipts: their form, the reads that return one and the writes that quote one (PPY-66fe84)."""
from __future__ import annotations

import pytest

from .receipts import MalformedReceipt, Part, parse, receipt_for, take_guidance


@pytest.mark.parametrize("text", ["figure-rules@4", "figure-rules@4+design@3", "design@neutral", "image@7:news", "style@7:news:cover-photo", "style@7::cover-photo"])
def test_a_receipt_reads_back_as_written(text):
    assert "+".join(str(part) for part in parse(text)) == text


@pytest.mark.parametrize("text", ["nonsense", "", "figure-rules", "rules@4", "design@latest", "style@7:News"])
def test_anything_else_is_refused_saying_what_a_receipt_is(text):
    with pytest.raises(MalformedReceipt, match="is not a guidance receipt"):
        parse(text)


def test_the_figure_reads_name_what_they_read():
    assert receipt_for("figures rules show", {}, {"source": "site", "version": 4, "text": "", "designSystemVersion": 3}) == "figure-rules@4"
    assert receipt_for("figures rules show", {"packaged": True}, {"source": "packaged", "version": None, "text": ""}) == "figure-rules@packaged"
    assert receipt_for("figures rules show", {"withDesignSystem": True}, {"version": 4, "figureDesignSystem": {"stored": True, "version": 3}}) == "figure-rules@4+design@3"
    check = {"ok": True, "rules": {"source": "site", "version": 4}, "designSystemVersion": 3}
    assert receipt_for("figures check", {}, check) == "figure-rules@4+design@3"
    assert receipt_for("figures check", {"neutralDefault": True}, check) == "figure-rules@4+design@neutral"
    assert receipt_for("figures check", {}, {**check, "ok": False}) is None
    assert receipt_for("figures design show", {}, {"designSystem": None}) == "design@none"


def test_image_guidance_names_its_section_and_image_type():
    assert receipt_for("guidelines show", {"kind": "image", "section": "news"}, {"ok": True, "op": "guidelines_get", "result": {"versionNumber": 7}}) == "image@7:news"
    assert receipt_for("guidelines show", {"kind": "writing"}, {"ok": True, "op": "guidelines_get", "result": {"versionNumber": 7}}) is None
    resolved = {"ok": True, "op": "guidelines_resolve", "result": {"section": "news", "layers": [{"scope": "publication", "versionNumber": 7}]}}
    assert receipt_for("guidelines resolve", {"kind": "image", "section": "news"}, resolved) == "image@7:news"
    style = {"ok": True, "op": "image_profile_resolve", "result": {"profile": {"versionNumber": 7}, "imageType": "cover-photo", "layers": []}}
    assert receipt_for("images style resolve", {"sectionId": "news", "use": "cover"}, style) == "style@7:news:cover-photo"


def test_the_context_pack_names_the_guidance_it_held():
    pack = {"scope": {"sectionId": "news"}, "entries": [{"kind": "design-system", "source": {"versionNumber": 3}}, {"kind": "visual-style", "source": {"versionNumber": 7}},
                                                         {"kind": "mission", "source": {"versionNumber": 2}}]}
    assert receipt_for("guidelines context show", {}, pack) == "design@3+image@7:news"


def test_a_write_hands_on_its_receipts_and_keeps_the_rest_of_its_arguments():
    rest, parts = take_guidance("images apply", {"candidateId": "c-1", "guidance": ["figure-rules@4+design@3", "style@7:news:cover-photo"]})
    assert rest == {"candidateId": "c-1"} and parts == [Part("figure-rules", "4"), Part("design", "3"), Part("style", "7", "news", "cover-photo")]
    assert take_guidance("images apply", {"candidateId": "c-1"}) == ({"candidateId": "c-1"}, [])


def test_a_command_that_is_not_a_picture_write_keeps_its_own_guidance_argument():
    arguments = {"guidance": "Open with what changed.", "channel": "x"}
    assert receipts.take_guidance("announcements learned propose", arguments) == (arguments, [])
