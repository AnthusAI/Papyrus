import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from . import x_post_read
from .settings import DEFAULT_SETTINGS, validate
from .x_account import AnnouncementError

POST = {"id": "7", "author_id": "1", "text": "Look https://t.co/v", "attachments": {"media_keys": ["7_1"]},
        "entities": {"urls": [{"url": "https://t.co/v", "display_url": "pic.x.com/v"}]}}
INCLUDES = {"users": [{"id": "1", "name": "A", "username": "a", "protected": False}],
            "media": [{"media_key": "7_1", "type": "video", "preview_image_url": "https://pbs.twimg.com/still.jpg"}]}


def syndicated(post=None, author=None):
    return x_post_read.as_syndicated_post({"data": {**POST, **(post or {})}, "includes": {**INCLUDES, "users": [{**INCLUDES["users"][0], **(author or {})}]}}, "7")


def test_a_video_is_shown_by_its_still_and_the_link_to_it_is_dropped():
    answer = syndicated()
    assert answer["mediaDetails"] == [{"media_url_https": "https://pbs.twimg.com/still.jpg", "type": "video", "ext_alt_text": None}]
    assert answer["entities"]["urls"] == [{"url": "https://t.co/v", "display_url": ""}]


@pytest.mark.parametrize("post, author", [
    ({"id": "8"}, {}), ({"withheld": {"country_codes": ["XX"]}}, {}), ({"author_id": "2"}, {}), ({"text": ""}, {}),
    ({}, {"protected": True}), ({}, {"protected": None}), ({}, {"withheld": {"country_codes": ["XX"]}}),
])
def test_a_post_that_is_not_public_everywhere_is_refused(post, author):
    with pytest.raises(AnnouncementError, match="deleted, protected or not available"):
        syndicated(post, author)


@pytest.mark.parametrize("event", [
    {"task": "x-post-read"}, {"task": "x-post-read", "postId": 7}, {"task": "x-post-read", "postId": "7/../users"},
    {"task": "x-post-read", "postId": "7", "identity": {}},
])
def test_only_one_post_id_is_accepted(event):
    assert x_post_read.x_post_read(event, None, None, None)["error"] == "forbidden"


class Opener:
    def __init__(self, status):
        self.status, self.requests = status, []

    def open(self, request, timeout):
        self.requests.append(request)
        raise HTTPError(request.full_url, self.status, "refused", {}, None)


@pytest.mark.parametrize("status, code", [(401, "x_post_not_authorized"), (402, "x_post_billing"), (404, "x_post_unavailable"), (429, "x_post_rate_limited"), (500, "x_post_refused")])
def test_a_refusal_is_told_once_and_never_retried(monkeypatch, status, code):
    opener = Opener(status)
    monkeypatch.setattr(x_post_read, "build_opener", lambda *_: opener)
    with pytest.raises(AnnouncementError) as refusal:
        x_post_read.fetch_post("7", "secret-token")
    assert refusal.value.code == code and "secret-token" not in refusal.value.message
    assert len(opener.requests) == 1
    address = urlsplit(opener.requests[0].full_url)
    assert (address.hostname, address.path) == ("api.x.com", "/2/tweets/7")
    assert parse_qs(address.query)["expansions"] == ["author_id,attachments.media_keys"]


def test_the_allowance_is_checked_when_the_settings_are_saved():
    proposed = json.loads(json.dumps(DEFAULT_SETTINGS))
    assert validate(proposed, "connected")["embeddedPosts"] == DEFAULT_SETTINGS["embeddedPosts"]
    proposed["embeddedPosts"]["budget"] = "2.50"
    assert validate(proposed, "connected")["embeddedPosts"]["budget"] == "2.50"
    proposed["embeddedPosts"]["budget"] = "-1"
    with pytest.raises(AnnouncementError, match="The embedded post budget"):
        validate(proposed, "connected")
