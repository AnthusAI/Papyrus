from types import SimpleNamespace

import pytest

from papyrus_content.announcements.operations import _check_native_image_connection
from papyrus_content.announcements.x_account import AnnouncementError


def test_native_cover_enablement_requires_media_write_without_changing_existing_connection():
    connection = {"connection": "connected", "scopes": ["tweet.write", "tweet.read"]}
    services = SimpleNamespace(control=SimpleNamespace(connection=lambda: connection))
    with pytest.raises(AnnouncementError) as error:
        _check_native_image_connection(services, {"requireNativeImage": True})
    assert error.value.code == "media_scope_needed" and "media.write" in error.value.message
    assert connection["scopes"] == ["tweet.write", "tweet.read"]


def test_disabled_native_cover_does_not_require_reconnect():
    services = SimpleNamespace(control=SimpleNamespace(connection=lambda: {"scopes": []}))
    _check_native_image_connection(services, {"requireNativeImage": False})
