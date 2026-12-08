from types import SimpleNamespace

import pytest

from papyrus_content.announcements import operations
from papyrus_content.announcements.x_account import AnnouncementError


def test_native_cover_enablement_requires_media_write_without_changing_existing_connection(monkeypatch):
    monkeypatch.setattr(operations, "native_image_upload_supported", lambda: True)
    connection = {"connection": "connected", "scopes": ["tweet.write", "tweet.read"]}
    services = SimpleNamespace(control=SimpleNamespace(connection=lambda: connection))
    with pytest.raises(AnnouncementError) as error:
        operations._check_native_image_connection(services, {"requireNativeImage": True})
    assert error.value.code == "media_scope_needed" and "media.write" in error.value.message
    assert connection["scopes"] == ["tweet.write", "tweet.read"]


def test_disabled_native_cover_does_not_require_reconnect():
    services = SimpleNamespace(control=SimpleNamespace(connection=lambda: {"scopes": []}))
    operations._check_native_image_connection(services, {"requireNativeImage": False})
