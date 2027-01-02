from unittest.mock import MagicMock
import pytest

from .spime_settings import FIELD, MODEL, spime_rollout_at, start_spime_history
from .tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE


def test_activation_preserves_settings_and_uses_the_winning_timestamp_on_retry(monkeypatch):
    monkeypatch.setenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, "shared")
    client = MagicMock(tenant_id="north")
    client.get_record.side_effect = [{"settings": '{"primary":"en"}'}, {FIELD: "2026-12-08T16:00:00.000Z"}]
    client.update_record_if.return_value = False
    assert start_spime_history(client) == "2026-12-08T16:00:00.000Z"
    model, payload, condition = client.update_record_if.call_args.args
    assert model == MODEL and set(payload) == {"id", FIELD}
    assert payload["id"] == "north#settings"
    assert condition == {FIELD: {"attributeExists": False}}
    client.create_record.assert_not_called()


def test_missing_settings_created_and_second_activation_returns_original(monkeypatch):
    monkeypatch.delenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, raising=False)
    client = MagicMock(tenant_id=None)
    client.get_record.return_value = None
    instant = start_spime_history(client)
    client.create_record.assert_called_once_with(MODEL, {"id": "settings", "settings": "{}", FIELD: instant})
    client.get_record.return_value = {FIELD: instant}
    assert start_spime_history(client) == instant
    client.update_record_if.assert_not_called()


def test_shared_lookup_requires_a_tenant(monkeypatch):
    monkeypatch.setenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, "shared")
    with pytest.raises(ValueError, match="tenant"):
        spime_rollout_at(MagicMock(tenant_id=None))


@pytest.mark.parametrize(("mode", "rollout", "expected"), [
    (None, None, "off"),
    (None, "2026-12-08T00:00:00Z", "published"),
    ("off", "2026-12-08T00:00:00Z", "off"),
    ("full", "2026-12-08T00:00:00Z", "full"),
])
def test_site_history_mode(mode, rollout, expected):
    from .spime_settings import MODE, spime_policy

    client = MagicMock()
    client.get_record.return_value = {FIELD: rollout, MODE: mode}
    assert spime_policy(client) == (expected, rollout)


def test_changing_site_mode_preserves_capture_boundary():
    from .spime_settings import MODE, set_spime_mode

    client = MagicMock()
    client.get_record.return_value = {"id": "settings", FIELD: "2026-12-08T00:00:00Z"}
    client.update_record_if.return_value = False
    set_spime_mode(client, "full")
    client.update_record.assert_called_once_with(MODEL, {"id": "settings", MODE: "full"})
