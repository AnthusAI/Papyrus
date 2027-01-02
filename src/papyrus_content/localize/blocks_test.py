import pytest

from papyrus_content.localize.blocks import FRONT_MATTER_FIELDS, PlaceholderError, blocks_of, protect
from papyrus_content.localize.record import _front_matter, _source_fields


def test_the_front_matter_fields_are_blocks_after_the_dek():
    blocks = blocks_of("Body.\n", title="T", deck="D", fields=(("blurb", "B"), ("imageAlt", "A")))
    assert [b.kind for b in blocks] == ["title", "deck", "field:blurb", "field:imageAlt", "prose"]
    assert all(b.translated for b in blocks)


def test_a_story_without_the_fields_has_no_field_blocks():
    assert [b.kind for b in blocks_of("Body.\n", title="T", deck="D")] == ["title", "deck", "prose"]


def test_the_source_fields_are_read_from_the_front_matter_and_written_back_translated():
    import json

    row = {"metadata": json.dumps({"frontMatterYaml": "title: T\ndek: D\nblurb: B\nimageAlt: A\nimage: /a.png\nsources:\n- title: S\n  url: https://x.test\n"})}
    assert _source_fields(row) == (("blurb", "B"), ("imageAlt", "A")) and FRONT_MATTER_FIELDS == ("blurb", "imageAlt")
    out = _front_matter(row, "Tt", "Dd", {"blurb": "Bb", "imageAlt": "Aa"})
    assert "blurb: Bb" in out and "imageAlt: Aa" in out and "image: /a.png" in out and "title: S" in out


SOURCE = "This was [a case about who could see](/articles/the-more-a-security-product-watches/) the footage. [@ftc-ring]"


def test_a_link_comes_back_as_text_and_target_together():
    protected = protect(SOURCE)
    assert protected.text == "This was [a case about who could see]⟦1⟧ the footage. ⟦2⟧"
    assert protected.restore("这是[一宗关于谁能看到的案件]⟦1⟧录像。⟦2⟧") == "这是[一宗关于谁能看到的案件](/articles/the-more-a-security-product-watches/)录像。[@ftc-ring]"


@pytest.mark.parametrize("damaged, why", [
    ("这是⟦1⟧一宗关于谁能看到的案件录像。⟦2⟧", "directly after the closing"),
    ("这是[一宗案件]⟦1⟧录像。(/articles/the-more-a-security-product-watches/)⟦2⟧", "directly after|yourself"),
    ("这是[一宗案件]⟦1⟧录像。[@ftc-ring] [@ftc-ring] ⟦2⟧", "yourself"),
    ("这是一宗案件⟦1⟧录像。⟦2⟧", "directly after the closing"),
])
def test_a_translation_that_damages_a_link_is_refused_with_a_reason_the_model_can_act_on(damaged, why):
    with pytest.raises(PlaceholderError, match=why):
        protect(SOURCE).restore(damaged)


def test_what_a_model_is_told_about_a_problem_never_contains_a_link_target():
    protected = protect(SOURCE)
    told = protected.mask("The translation drops the link target “/articles/the-more-a-security-product-watches/” (source: '(/articles/the-more-a-security-product-watches/)')")
    assert "/articles/" not in told and told.count("⟦1⟧") == 2


def test_a_leaf_directive_with_a_blank_line_inside_its_attributes_is_one_block():
    from papyrus_content.localize.blocks import split_body

    directive = '::image{\n  src="a.png"\n \n  alt="A picture."\n  credit="Drafted by AI."\n}'
    assert split_body(f"Before.\n\n{directive}\n\nAfter.\n") == ["Before.", directive, "After."]
    assert [b.kind for b in blocks_of(f"Before.\n\n{directive}\n")] == ["prose", "directive"]


SOURCE_SOFT = ":::note\nOut of office.\nBack on Monday.\n:::"


def test_a_blank_line_where_the_source_has_a_soft_break_is_joined_again():
    from papyrus_content.localize.blocks import keep_soft_breaks

    assert keep_soft_breaks(SOURCE_SOFT, ":::note\nFuera.\n\nVuelve.\n:::") == ":::note\nFuera.\nVuelve.\n:::"
    assert keep_soft_breaks(SOURCE_SOFT, "\n:::note\nFuera.\n\n\nVuelve.\n:::\n") == "\n:::note\nFuera.\nVuelve.\n:::\n"


def test_a_source_without_a_soft_break_leaves_the_translation_alone():
    from papyrus_content.localize.blocks import keep_soft_breaks

    source = ":::note\nOut of office.\n\nBack on Monday.\n:::"
    assert keep_soft_breaks(source, ":::note\nFuera.\n\nVuelve.\n:::") == ":::note\nFuera.\n\nVuelve.\n:::"
    assert keep_soft_breaks("One.", "Uno.") == "Uno."


@pytest.mark.parametrize("target", [
    ":::note\nFuera.\n\nVuelve.\n\nInventado.\n:::",   # an extra paragraph: the lines do not line up
    ":::note\nFuera. Vuelve.\n:::",                    # merged
    "Fuera.\n\nVuelve.",                               # the container lines are gone: the kinds differ
])
def test_a_translation_whose_lines_do_not_line_up_is_never_guessed_at(target):
    from papyrus_content.localize.blocks import keep_soft_breaks

    assert keep_soft_breaks(SOURCE_SOFT, target) == target


def test_blank_lines_of_the_source_must_stay_blank_in_the_translation():
    from papyrus_content.localize.blocks import keep_soft_breaks

    source = "A\nB\n\nC\nD"
    broken = "A2\n\nB2\nC2\n\nD2"   # the same number of lines, broken elsewhere: which line to join is not certain
    assert keep_soft_breaks(source, broken) == broken
    assert keep_soft_breaks(source, "A2\n\nB2\n\nC2\n\nD2") == "A2\nB2\n\nC2\nD2"


GOOD = "这是[一宗关于谁能看到的案件](/articles/the-more-a-security-product-watches/)录像。[@ftc-ring]"


@pytest.mark.parametrize("slip", [
    "这是[一宗关于谁能看到的案件] ⟦1⟧录像。⟦2⟧",                      # a space between the link text and its target
    "这是[一宗关于谁能看到的案件]（⟦1⟧）录像。⟦2⟧",                    # the target in fullwidth brackets
    "这是⟦1⟧[一宗关于谁能看到的案件]录像。⟦2⟧",                        # the target before the text
    "这是[一宗关于谁能看到的案件⟦1⟧]录像。⟦2⟧",                        # the target inside the brackets
    "这是[一宗关于谁能看到的案件](/articles/the-more-a-security-product-watches/)⟦1⟧录像。⟦2⟧",   # the target written out and its placeholder as well
    "这是[一宗关于谁能看到的案件]⟦1⟧录像。⟦2⟧ [@ftc-ring]",           # the citation written out beside its placeholder
    "这是[一宗关于谁能看到的案件]⟦1⟧录像。[@ftc-ring]",                # the citation written out and its placeholder missing
])
def test_a_slip_with_one_right_reading_is_repaired_and_the_block_finishes(slip):
    assert protect(SOURCE).restore(slip) == GOOD


def test_the_punctuation_between_a_link_text_and_its_target_moves_after_the_target():
    assert protect(SOURCE).restore("这是[一宗案件]，⟦1⟧录像。⟦2⟧") == "这是[一宗案件](/articles/the-more-a-security-product-watches/)，录像。[@ftc-ring]"


def test_a_repair_never_guesses():
    protected = protect(SOURCE)
    with pytest.raises(PlaceholderError, match="missing"):
        protected.restore("这是[一宗案件]⟦1⟧录像。")                      # a placeholder the model dropped is not invented
    with pytest.raises(PlaceholderError, match="yourself"):
        protected.restore("这是[一宗案件]⟦1⟧[@ftc-ring]录像。 ⟦2⟧，参见[@ftc-ring]")   # a copy that is not beside its placeholder stays, and is refused


VIDEO = '::video{src="https://www.youtube.com/watch?v=x2jU5W4ehPE" title="Why This Rocket Went Sideways" credit="Scott Manley" caption="Scott Manley on why this rocket went sideways."}'


def test_a_name_held_as_a_credit_may_stand_in_the_caption_too():
    """The 2026-12-03 failure: a caption names the person the credit names, and the check took the name for the held credit written out."""
    protected = protect(VIDEO)
    assert protected.text == '::video{src="⟦1⟧" title="Why This Rocket Went Sideways" credit="⟦2⟧" caption="Scott Manley on why this rocket went sideways."}'
    translated = '::video{src="⟦1⟧" title="Por qué este cohete se fue de lado" credit="⟦2⟧" caption="Scott Manley explica por qué este cohete se fue de lado."}'
    assert protected.restore(translated) == translated.replace("⟦1⟧", "https://www.youtube.com/watch?v=x2jU5W4ehPE").replace("⟦2⟧", "Scott Manley")


def test_an_address_held_in_a_directive_still_may_not_be_written_out():
    protected = protect(VIDEO)
    with pytest.raises(PlaceholderError, match="yourself"):
        protected.restore('::video{src="⟦1⟧" title="Por qué" credit="⟦2⟧" caption="Mira https://www.youtube.com/watch?v=x2jU5W4ehPE ahora."}')
