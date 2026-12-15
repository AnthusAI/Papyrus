"""Who is at the command line: a person, or an agent. This is provenance only: it is recorded on every write (who, and "via agent X") and decides nothing.

Ryan, 2026-12-14: an agent with a person's sign-in may do what that person may. A caller is an agent unless ``PAPYRUS_ACTOR_KIND`` is not ``agent``, no coding-agent runtime marker is set
(``AGENT_RUNTIME_MARKERS``) and the input is an interactive terminal; the answer labels the record and is never a condition of authorization.
"""
from __future__ import annotations

import os
import sys
from typing import Mapping

ACTOR_KIND_VARIABLE = "PAPYRUS_ACTOR_KIND"
AGENT, PERSON = "agent", "person"
AGENT_RUNTIME_MARKERS = (
    "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_REMOTE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID",
    "CURSOR_AGENT", "CURSOR_TRACE_ID", "CODEX_SANDBOX", "CODEX_HOME_SESSION", "CODEX_CI", "GEMINI_CLI", "AIDER_CHAT_HISTORY_FILE",
    "OPENCODE", "COPILOT_AGENT", "GITHUB_COPILOT_AGENT", "WINDSURF_AGENT", "AMP_THREAD_ID", "CI", "GITHUB_ACTIONS",
)


def terminal_is_interactive() -> bool:
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except (ValueError, OSError):
        return False


def actor_kind(environ: Mapping[str, str] | None = None, *, interactive: bool | None = None) -> str:
    from .story_provenance import current_provenance

    environment = os.environ if environ is None else environ
    if (current_provenance() or {}).get("actorKind") == AGENT:
        return AGENT
    if str(environment.get(ACTOR_KIND_VARIABLE, "")).strip().lower() == AGENT:
        return AGENT
    if any(str(environment.get(marker, "")).strip() for marker in AGENT_RUNTIME_MARKERS):
        return AGENT
    is_interactive = terminal_is_interactive() if interactive is None else interactive
    return PERSON if is_interactive else AGENT


PERSON_CLIENT_IDS_VARIABLE = "PERSON_ONLY_CLIENT_IDS"


def person_client_ids(environ: Mapping[str, str] | None = None) -> frozenset[str]:
    """The app clients a person signs in with (the console). A credential issued to any other client, such as the CLI's that an agent shares, is not a person's."""
    raw = (os.environ if environ is None else environ).get(PERSON_CLIENT_IDS_VARIABLE, "")
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def credential_is_person(claims: Mapping[str, object], environ: Mapping[str, str] | None = None) -> bool:
    """True only when the token was issued to a person-only app client. No configured client means no credential is a person's: the rule fails closed."""
    issued_to = {str(claims.get(name)) for name in ("aud", "client_id") if claims.get(name)}
    return bool(issued_to & person_client_ids(environ))
