"""Opt-in and X permission required for native cover images (native-cover-announcement.feature)."""
from unittest.mock import patch

from behave import given, then, when

from papyrus_content.announcements import actions
from papyrus_content.announcements.fakes import MemoryDocument
from papyrus_content.announcements.settings import DEFAULT_PRICES, AnnouncementSettings
from papyrus_content.appsync_event import amplify_function_event, user_pool_identity


class Accounts:
    def __init__(self, scopes):
        self.scopes = list(scopes)

    def status(self):
        return {"connection": "connected", "accountId": "42", "handle": "@example", "scopes": self.scopes}


def _connected(context, scopes):
    context.accounts = Accounts(scopes)
    context.store = MemoryDocument()
    context.settings = AnnouncementSettings(context.store, lambda: 1_800_000_000)


@given("an X account connected without media upload permission")
def step_connected_without_media(context):
    _connected(context, ["tweet.write", "tweet.read", "users.read", "offline.access"])


@given("an X account connected with media upload permission")
def step_connected_with_media(context):
    _connected(context, ["tweet.write", "tweet.read", "users.read", "media", "offline.access"])


@given("an X account connected with the legacy media.write permission")
def step_connected_with_legacy_media(context):
    _connected(context, ["tweet.write", "tweet.read", "users.read", "media.write", "offline.access"])


@when("the administrator enables required native covers with a configured price")
def step_enable_required_covers(context):
    settings = {**context.settings.read(), "requireNativeImage": True,
                "prices": {**DEFAULT_PRICES, "mediaUpload": 0.005}}
    event = amplify_function_event("Mutation", "announcementsSaveSettings", {"input": {"settings": settings}},
                                   user_pool_identity("editor", ["admin"], "editor@example.test"))
    context.answer = actions.handle_event(event, context.accounts, context.settings)


@then("Papyrus refuses the setting and explains that the permission to upload media is needed")
def step_scope_refused(context):
    assert context.answer["ok"] is False
    assert context.answer["error"] == "media_scope_needed"
    assert "permission to upload media" in context.answer["message"]
    assert "media.write" not in context.answer["message"]


@then("the existing setting remains disabled")
def step_setting_stays_disabled(context):
    assert context.settings.read()["requireNativeImage"] is False


@then("the setting requires a native cover for each automated single-Story announcement")
def step_native_cover_enabled(context):
    assert context.answer["ok"] is True
    assert context.settings.read()["requireNativeImage"] is True


@then("the configured upload price is saved")
def step_upload_price_saved(context):
    assert context.settings.read()["prices"]["mediaUpload"] == 0.005


@given("the installed Caducus transport supports native covers")
def installed_transport_supports_native_covers(context):
    capability = patch.object(actions, "native_image_upload_supported", return_value=True)
    capability.start()
    context.add_cleanup(capability.stop)
