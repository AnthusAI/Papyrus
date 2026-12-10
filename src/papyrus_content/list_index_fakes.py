"""A site that has table indexes and no search document: it records every index it is asked for and refuses anything else (PPY-27f8fb)."""
from __future__ import annotations

from typing import Any


class TrapSearchDocument:
    """Stands in for the search document reader: any use of it fails the test."""

    def __getattr__(self, name: str):
        raise AssertionError(f"The list read the search document ({name}).")


class IndexOnlyClient:
    """Serves ``index_page_newest_first`` from rows held by partition, newest first, a page at a time; every other way into the table raises."""
    tenant_id = None
    endpoint = "https://site.example/graphql"

    def __init__(self, partitions: dict[tuple[str, str], list[dict[str, Any]]], corpus_id: str = "knowledge-corpus-site"):
        self.partitions, self.corpus_id, self.index_calls, self.other_calls = partitions, corpus_id, [], []

    def index_page_newest_first(self, index_name, key_value, *, limit, next_token=None, sort_at_least=None):
        self.index_calls.append((index_name, key_value, limit, next_token, sort_at_least))
        rows = self.partitions.get((index_name, key_value), [])
        start = int(next_token or 0)
        page = rows[start:start + limit]
        return page, (str(start + limit) if start + limit < len(rows) else None)

    def list_by_index(self, index_name, key_value, **options):
        self.other_calls.append(("list_by_index", index_name))
        if index_name != "knowledgeCorporaByRoleAndName":
            raise AssertionError(f"Unexpected index {index_name}.")
        return [{"id": self.corpus_id, "name": "Site", "role": "canonical"}]

    def __getattr__(self, name: str):
        raise AssertionError(f"The list reached the table through {name}.")
