"""One reading of each record for the length of one request.

A request that resolves several layers of guidelines, language packs and settings asks the site for the same index partition or record more than once, one after
another, and each answer takes a round trip. Wrapped in :class:`ReadsOnce`, the client answers a repeated ``get_record`` or ``list_by_index`` from what it already
read, as a copy so a caller that changes its answer changes nothing for the next. Only reads are remembered. Use it for a stage that reads and never writes."""
from __future__ import annotations

from copy import deepcopy
from typing import Any


class ReadsOnce:
    def __init__(self, client: Any):
        self._client = client
        self._answers: dict[tuple, Any] = {}
        self.repeated_reads_saved = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    def _remembered(self, kind: str, arguments: tuple, keywords: dict[str, Any], read) -> Any:
        key = (kind, arguments, tuple(sorted((name, repr(value)) for name, value in keywords.items())))
        if key in self._answers:
            self.repeated_reads_saved += 1
        else:
            self._answers[key] = read(*arguments, **keywords)
        return deepcopy(self._answers[key])

    def get_record(self, *arguments: Any, **keywords: Any) -> Any:
        return self._remembered("get_record", arguments, keywords, self._client.get_record)

    def list_by_index(self, *arguments: Any, **keywords: Any) -> Any:
        return self._remembered("list_by_index", arguments, keywords, self._client.list_by_index)
