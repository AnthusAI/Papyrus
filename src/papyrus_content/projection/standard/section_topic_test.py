"""A Story saved with a newsroom section's whole id is in the same section as one saved with its slug (Machines on Machines, 2026-12-11)."""

from .entries import local_section


def test_a_section_id_is_named_by_its_local_part():
    assert local_section("machines-on-machines#ai-safety") == "ai-safety"


def test_a_slug_and_no_section_are_unchanged():
    assert local_section("ai-safety") == "ai-safety"
    assert local_section(None) is None
    assert local_section("") == ""
