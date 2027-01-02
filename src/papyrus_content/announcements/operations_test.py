from types import SimpleNamespace

import pytest

from papyrus_content.announcements import operations
from papyrus_content.announcements.x_account import AnnouncementError


def test_native_cover_enablement_requires_media_permission_without_changing_existing_connection():
    connection = {"connection": "connected", "scopes": ["tweet.write", "tweet.read"], "capabilities": {"nativeImageUpload": True}}
    services = SimpleNamespace(control=SimpleNamespace(connection=lambda: connection))
    with pytest.raises(AnnouncementError) as error:
        operations._check_native_image_connection(services, {"requireNativeImage": True})
    assert error.value.code == "media_scope_needed" and "permission to upload media" in error.value.message
    assert connection["scopes"] == ["tweet.write", "tweet.read"]


def test_either_media_scope_counts_as_permission_to_upload_media():
    from papyrus_content.announcements.x_account import has_media_permission
    assert has_media_permission(["tweet.write", "media"]) and has_media_permission(["tweet.write", "media.write"])
    assert not has_media_permission(["tweet.write", "tweet.read"]) and not has_media_permission(None) and not has_media_permission([])
    for scope in ("media", "media.write"):
        connection = {"scopes": [scope], "capabilities": {"nativeImageUpload": True}}
        operations._check_native_image_connection(SimpleNamespace(control=SimpleNamespace(connection=lambda: connection)), {"requireNativeImage": True})


def test_disabled_native_cover_does_not_require_reconnect():
    services = SimpleNamespace(control=SimpleNamespace(connection=lambda: {"scopes": []}))
    operations._check_native_image_connection(services, {"requireNativeImage": False})


def _services(connection):
    return SimpleNamespace(control=SimpleNamespace(connection=lambda: connection))


def test_the_x_status_reports_what_the_installed_caducus_can_send(monkeypatch):
    """The function serves this status, so the answer is the deployed backend's Caducus (announcementsXStatus)."""
    from papyrus_content.announcements import channel
    from papyrus_content.announcements.x_account import XAccounts

    monkeypatch.setattr(channel, "thread_supported", lambda: True)
    monkeypatch.setattr(channel, "native_image_upload_supported", lambda: False)
    accounts = XAccounts.__new__(XAccounts)
    accounts.connection = SimpleNamespace(get=lambda: {})
    assert accounts.status()["capabilities"] == {"articleThreads": True, "nativeImageUpload": False}
