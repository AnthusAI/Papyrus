"""Shared by the grammar modules that print text: a renderer that meets a result of another shape prints the result as JSON instead of failing."""
from __future__ import annotations

import json
from functools import wraps
from typing import Callable


def tolerant(render: Callable[[dict, dict], list[str]]) -> Callable[[dict, dict], list[str]]:
    @wraps(render)
    def safe(result: dict, arguments: dict) -> list[str]:
        try:
            return render(result, arguments)
        except (KeyError, TypeError, IndexError):
            return json.dumps(result, indent=2, ensure_ascii=False, default=str).splitlines()

    return safe


__all__ = ["tolerant"]
