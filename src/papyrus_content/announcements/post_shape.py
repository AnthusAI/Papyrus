"""What a channel measures a post by: its name in words, the UTM source its links carry, how long a post may be and how that length is counted.

X counts a post by weight (links 23, wide characters 2, at most 280). LinkedIn counts characters and allows 3000, but a feed post is read in its first lines and then cut, so
Papyrus holds a LinkedIn announcement to a shorter house limit. A channel's drafting, length check and preview take its shape instead of knowing X's numbers.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Callable

from . import post as x_post

LINKEDIN_HOUSE_MAXIMUM_CHARACTERS = 1300
LINKEDIN_LINK_RESERVE = 140
LINKEDIN_UTM_SOURCE = "linkedin"


@dataclass(frozen=True)
class PostShape:
    channel: str
    display_name: str
    utm_source: str
    maximum_weight: int
    link_weight: int
    weigh: Callable[[str], int]
    limit_sentence: str

    @property
    def draft_weight(self) -> int:
        """What the drafted words may weigh: the limit less the link and the blank line before it."""
        return self.maximum_weight - self.link_weight - len(x_post.SEPARATOR)

    def too_long_by(self, post: str) -> int:
        return max(0, self.weigh(post) - self.maximum_weight)

    def tagged_link(self, url: str) -> str:
        return x_post.tagged_link(url, source=self.utm_source)


def _characters(text: str) -> int:
    return len(unicodedata.normalize("NFC", text))


X_SHAPE = PostShape(channel="x", display_name="X", utm_source="x", maximum_weight=x_post.MAXIMUM_WEIGHT, link_weight=x_post.LINK_WEIGHT,
                    weigh=x_post.weighted_length, limit_sentence="weigh at most {limit} on X (most letters count 1, emoji and many non-Latin characters count 2)")
LINKEDIN_SHAPE = PostShape(channel="linkedin", display_name="LinkedIn", utm_source=LINKEDIN_UTM_SOURCE, maximum_weight=LINKEDIN_HOUSE_MAXIMUM_CHARACTERS,
                           link_weight=LINKEDIN_LINK_RESERVE, weigh=_characters, limit_sentence="be at most {limit} characters")
SHAPES = {shape.channel: shape for shape in (X_SHAPE, LINKEDIN_SHAPE)}
