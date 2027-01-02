"""Read or start a publication's detailed story history at one durable instant."""
from datetime import datetime, timezone

from .tenancy import is_shared_stack, tenant_scoped_value

MODEL = "EditorialCheckSettings"
FIELD = "spimesRolloutAt"
MODE = "spimesMode"
MODES = ("off", "published", "full")


def spime_policy(client) -> tuple[str, str | None]:
    row = client.get_record(MODEL, _settings_id(client)) or {}
    rollout = row.get(FIELD)
    mode = row.get(MODE)
    if mode is None:
        mode = "published" if rollout else "off"
    if mode not in MODES:
        raise ValueError(f"Invalid site story history mode: {mode!r}")
    return mode, rollout


def _settings_id(client) -> str:
    if not is_shared_stack():
        return "settings"
    if not client.tenant_id:
        raise ValueError("Starting or reading shared story history requires a publication tenant.")
    return tenant_scoped_value(client.tenant_id, "settings")


def spime_rollout_at(client) -> str | None:
    row = client.get_record(MODEL, _settings_id(client))
    return (row or {}).get(FIELD)


def start_spime_history(client) -> str:
    """Set only the coverage boundary. Concurrent starts return the same winning timestamp."""
    key = _settings_id(client)
    row = client.get_record(MODEL, key)
    if row and row.get(FIELD):
        return row[FIELD]
    instant = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    payload = {"id": key, FIELD: instant}
    if row is None:
        try:
            client.create_record(MODEL, {**payload, "settings": "{}"})
            return instant
        except Exception:
            # A concurrent site configuration write can win the conditional create.
            if client.get_record(MODEL, key) is None:
                raise
    if client.update_record_if(MODEL, payload, {FIELD: {"attributeExists": False}}):
        return instant
    winner = spime_rollout_at(client)
    if winner is None:
        raise ValueError("The site's history settings changed during activation. Retry the command.")
    return winner


def start_command(argv: list[str]) -> int:
    import argparse
    from .graphql_authoring import create_authoring_client

    parser = argparse.ArgumentParser(prog="papyrus system config start-spime-history",
                                     description="Record when this site's detailed public story history begins.")
    parser.parse_args(argv)
    client, _ = create_authoring_client()
    print(start_spime_history(client))
    return 0


def set_mode_command(argv: list[str]) -> int:
    import argparse
    from .graphql_authoring import create_authoring_client

    parser = argparse.ArgumentParser(prog="papyrus system config set-spime-mode")
    parser.add_argument("mode", choices=MODES)
    mode = parser.parse_args(argv).mode
    client, _ = create_authoring_client()
    set_spime_mode(client, mode)
    print(f"Story history mode: {mode}. Regenerate and invalidate public story pages to apply it.")
    return 0


def set_spime_mode(client, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"Invalid site story history mode: {mode!r}")
    key = _settings_id(client)
    row = client.get_record(MODEL, key)
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if row is None:
        try:
            client.create_record(MODEL, {"id": key, "settings": "{}", MODE: mode, FIELD: now})
            return
        except Exception:
            if client.get_record(MODEL, key) is None:
                raise
    # Keep the original publication capture boundary, including while display is off.
    if not client.update_record_if(MODEL, {"id": key, MODE: mode, FIELD: now}, {FIELD: {"attributeExists": False}}):
        client.update_record(MODEL, {"id": key, MODE: mode})
