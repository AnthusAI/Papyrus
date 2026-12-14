"""The site's public address, as the deploy knows it.

The stack sets ``PAPYRUS_SITE_ORIGIN`` (the site's configured public host) on every function and build step that starts an agent run: the change feeds, Run now, and
the build's ``sync-schedules``. Each puts it on the wake request as ``siteOrigin``; the procedure runner gives it to the run as ``SITE_ORIGIN`` (``procedure_runner.child_environment``),
which is what a procedure that links to a Story reads (the announce agent, the newsletter assembler). One name, one reader, so no wake leaves a run without the address.
"""
from __future__ import annotations

import re
from collections.abc import Mapping

ENVIRONMENT = "PAPYRUS_SITE_ORIGIN"
_PLAIN_HTTPS_ORIGIN = re.compile(r"https://[A-Za-z0-9.-]+(:[0-9]+)?")


def is_plain_https_origin(value: object) -> bool:
    return isinstance(value, str) and _PLAIN_HTTPS_ORIGIN.fullmatch(value) is not None


def from_environment(environment: Mapping[str, str]) -> str | None:
    """The site's public origin the deploy named, or None when it named none or not a plain https origin (a wake then carries none, and the run says so)."""
    value = (environment.get(ENVIRONMENT) or "").strip()
    return value if is_plain_https_origin(value) else None
