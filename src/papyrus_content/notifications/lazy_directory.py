from __future__ import annotations

from typing import Any, List, Optional

from caducus.notify.directory import Directory, Recipient, StaticDirectory


class LazyOperatorDirectory(Directory):
    """Reads the operators' list from SSM the first time something asks for an operator, so a function that never mails an operator needs no grant on that list."""

    def __init__(self, client: Any, operators_parameter: str, key_secret: str) -> None:
        self._client = client
        self._operators_parameter = operators_parameter
        self._key_secret = key_secret
        self._loaded: StaticDirectory | None = None
        self._connected_accounts: dict[str, Any] = {}

    def _directory(self) -> StaticDirectory:
        if self._loaded is None:
            raw = self._client.get_parameter(Name=self._operators_parameter, WithDecryption=True)["Parameter"]["Value"]
            addresses = [address.strip() for address in raw.split(",") if address.strip()]
            self._loaded = StaticDirectory(addresses, self._key_secret, None, list(self._connected_accounts.values()))
        return self._loaded

    def probe(self) -> Optional[Recipient]:
        return None

    def account(self, key: str) -> Any:
        return self._connected_accounts.get(key)

    def connect(self, account: Any) -> None:
        self._connected_accounts[account.key] = account
        if self._loaded is not None:
            self._loaded.connect(account)

    def operators(self) -> List[Recipient]:
        return self._directory().operators()

    def get(self, key: str) -> Optional[Recipient]:
        return self._directory().get(key)
