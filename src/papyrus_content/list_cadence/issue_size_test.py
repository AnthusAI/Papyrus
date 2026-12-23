from papyrus_content.announcements.assembly import TOO_BIG

from . import issue_size
from .settings import validate_list

ENTRY = {"name": "The daily", "cadence": "daily"}


def block(n, words=400):
    return f"[Story {n}](https://example.com/s/{n}) " + ("word " * words).strip()


def test_the_html_grows_with_each_story_and_the_limit_is_in_the_list():
    one, three = issue_size.html_bytes([block(1)], ENTRY), issue_size.html_bytes([block(i) for i in range(3)], ENTRY)
    assert 0 < one < three
    assert issue_size.limit_of(ENTRY) == issue_size.DEFAULT_MAX_EMAIL_BYTES
    assert issue_size.limit_of({**ENTRY, "maxEmailBytes": 50_000}) == 50_000


def test_fits_stops_between_the_stories_that_fit_and_the_ones_that_do_not():
    blocks = [block(i) for i in range(40)]
    limit = issue_size.html_bytes(blocks[:7], ENTRY)
    fits = issue_size.fits_for({**ENTRY, "maxEmailBytes": limit})
    assert fits(blocks[:7]) and not fits(blocks[:8])


def test_a_list_may_set_the_size_between_the_bounds_only():
    base = {"name": "Daily", "cadence": "daily", "sendAt": {"time": "07:00"}, "timeZone": "America/New_York", "rule": {"minStars": 3}, "template": "roundup", "agent": "announce"}
    assert validate_list("daily", {**base, "maxEmailBytes": 90_000})["maxEmailBytes"] == 90_000
    for bad in (500, 200_000, "big", True):
        try:
            validate_list("daily", {**base, "maxEmailBytes": bad})
        except Exception as refused:
            assert "maxEmailBytes" in str(refused)
        else:
            raise AssertionError(bad)
    assert TOO_BIG
