from __future__ import annotations

from typing import Any, Mapping


def parse_options(flags: list[str], *, values: Mapping[str, str] | None = None) -> dict[str, Any]:
    """``--key value`` pairs and bare ``--key`` switches (a bare switch is ``True``). ``values`` names the flags of the command that take a value, each with what the
    value is (``{"automation": "an automation ID"}``): one of them given bare is refused here, saying what it expects, instead of becoming ``True`` and travelling
    on as the text "True"."""
    values = values or {}
    options: dict[str, Any] = {}
    index = 0
    while index < len(flags):
        token = flags[index]
        if not token.startswith("--"):
            raise ValueError(f"Unexpected argument {token}.")
        key = token[2:]
        next_value = flags[index + 1] if index + 1 < len(flags) else None
        if not next_value or next_value.startswith("--"):
            if key in values:
                raise ValueError(f"--{key} needs a value: {values[key]}.")
            options[key] = True
            index += 1
            continue
        options[key] = next_value
        index += 2
    return options


def parse_boolean_option(value: Any, default: bool, label: str) -> bool:
    if value is None or value is True or value is False:
        if value is True:
            return True
        if value is False:
            return False
        return default
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{label} must be a boolean value.")


def resolve_mutation_apply(options: dict[str, Any], command_label: str) -> bool:
    if options.get("apply") is not None:
        raise ValueError(
            f"{command_label} no longer accepts --apply. "
            "Writes now run by default; use --dry-run to preview."
        )
    dry_run = parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
    return not dry_run


def normalize_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def normalize_positive_integer(value: Any, label: str) -> int | None:
    if value is None or value is True:
        return None
    parsed = int(str(value).strip())
    if parsed <= 0:
        raise ValueError(f"{label} must be a positive integer.")
    return parsed


def parse_comma_list(value: Any) -> list[str] | None:
    if value is None or value is True:
        return None
    parts = [part.strip() for part in str(value).split(",")]
    cleaned = [part for part in parts if part]
    return cleaned or None


def parse_repeated_option(flags: list[str], key: str) -> list[str]:
    prefix = f"--{key}"
    values: list[str] = []
    index = 0
    while index < len(flags):
        if flags[index] == prefix and index + 1 < len(flags):
            values.append(flags[index + 1])
            index += 2
        else:
            index += 1
    return values


def normalize_non_negative_integer(value: Any, label: str) -> int | None:
    if value is None or value is True:
        return None
    parsed = int(str(value).strip())
    if parsed < 0:
        raise ValueError(f"{label} must be a non-negative integer.")
    return parsed
