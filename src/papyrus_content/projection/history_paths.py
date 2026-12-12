"""Public story history responses live separately from searchable article pages."""

from hashlib import sha256
import re

DIRECTORY = "_story-history"
_PAYLOAD = re.compile(r"(?:^|/)" + DIRECTORY + r"/[a-f0-9]{32}/[^/]+\.json$")


def history_directory(site_root: str, lineage: str, language: str) -> str:
    identity = sha256(f"{language}\0{lineage}".encode()).hexdigest()[:32]
    return f"{site_root}{DIRECTORY}/{identity}/"


def is_history_payload(key: str) -> bool:
    return bool(_PAYLOAD.search(key))
