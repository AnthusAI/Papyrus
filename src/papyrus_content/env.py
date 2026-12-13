from __future__ import annotations

import atexit
import json
import os
from contextlib import ExitStack
from importlib import resources
from pathlib import Path
from typing import Any

_STEERING_CONFIG_RELATIVE = Path("corpora") / "papyrus-steering.yml"


def resolve_papyrus_root() -> Path:
    """Repo root in dev; Lambda task root when corpora/ is bundled beside papyrus_content/."""
    explicit = os.environ.get("PAPYRUS_ROOT", "").strip()
    if explicit:
        return Path(explicit)
    module_parent = Path(__file__).resolve().parent.parent
    if (module_parent / _STEERING_CONFIG_RELATIVE).exists():
        return module_parent
    return Path(__file__).resolve().parents[2]


PAPYRUS_ROOT = resolve_papyrus_root()

_PACKAGED_CORPORA = ("data", "corpora")
_resource_files = ExitStack()
atexit.register(_resource_files.close)


def packaged_corpora_file(name: str) -> Path | None:
    """A default config shipped inside the wheel (``papyrus_content/data/corpora/``), or None if it is not packaged."""
    reference = resources.files(__package__).joinpath(*_PACKAGED_CORPORA, name)
    if not reference.is_file():
        return None
    return Path(_resource_files.enter_context(resources.as_file(reference)))


_PACKAGED_PROCEDURES = ("data", "procedures")
_PROCEDURES_RELATIVE = Path("procedures") / "newsroom"


def packaged_procedures_directory():
    """The Tactus procedures shipped inside the wheel (``papyrus_content/data/procedures/``), as an importlib.resources directory."""
    return resources.files(__package__).joinpath(*_PACKAGED_PROCEDURES)


def packaged_procedure_file(name: str) -> Path | None:
    reference = packaged_procedures_directory().joinpath(name)
    if not reference.is_file():
        return None
    return Path(_resource_files.enter_context(resources.as_file(reference)))


def resolve_procedure_file(name: str) -> Path:
    """``<PAPYRUS_ROOT>/procedures/newsroom/<name>`` when it exists (a checkout, or PAPYRUS_ROOT pointing at a folder of overrides),
    else the copy packaged in the wheel, else the root path (which may not exist)."""
    rooted = PAPYRUS_ROOT / _PROCEDURES_RELATIVE / name
    if rooted.exists():
        return rooted
    return packaged_procedure_file(name) or rooted


def resolve_corpora_file(relative: str | Path) -> Path:
    """``<PAPYRUS_ROOT>/<relative>`` when it exists (a checkout, the Lambda task root or PAPYRUS_ROOT),
    else the copy packaged in the wheel for a ``corpora/<name>`` path, else the root path (which may not exist)."""
    relative = Path(relative)
    rooted = PAPYRUS_ROOT / relative
    if rooted.exists() or len(relative.parts) != 2 or relative.parts[0] != "corpora":
        return rooted
    return packaged_corpora_file(relative.name) or rooted


def required_environment_value(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"{name} is required.")
    return value


def load_dotenv() -> None:
    for filename in (".env", ".env.local"):
        path = PAPYRUS_ROOT / filename
        if not path.exists():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if not key:
                continue
            if key in os.environ:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
            os.environ[key] = value


# The CLI installs `papyrus_content.site_selection` here at start. A Lambda never does, so it never reaches the sign-in
# registry (and this module imports nothing of it, which keeps the Lambda bundles free of the CLI sign-in library).
_site_selection: Any = None


def install_site_selection(selection: Any) -> None:
    global _site_selection
    _site_selection = selection


def selected_site_endpoint() -> str | None:
    """The GraphQL endpoint of the signed-in site the CLI selected (an explicit site, the working directory's site or the
    only signed-in site), or None when the environment or an amplify_outputs.json decides. Raises when a choice is needed."""
    return _site_selection.endpoint() if _site_selection is not None else None


def site_tenant_id(endpoint: str | None = None) -> str | None:
    """The tenant the signed-in site that owns this endpoint (default: the selected endpoint) publishes; None for a Lambda."""
    return _site_selection.tenant_for(endpoint) if _site_selection is not None else None


def site_single_publication(endpoint: str | None = None) -> bool:
    """Whether the signed-in site that owns this endpoint declares in its public site file that it serves one publication; False for a Lambda
    and for a site that does not declare it. Never read from a flag or the caller's environment."""
    return _site_selection.single_publication_for(endpoint) if _site_selection is not None else False


def site_published(name: str) -> str | None:
    """A public value (`media_bucket`, `identity_pool_id`) the signed-in site in use publishes in its site file; None for a Lambda
    and for a site that does not publish it."""
    return _site_selection.published(name) if _site_selection is not None else None


def site_host_in_use() -> str | None:
    return _site_selection.host_for() if _site_selection is not None else None


def outputs_belong_to_selection(parsed: dict) -> bool:
    """False when an explicit site choice names a different backend than this file: its bucket and pool are not that site's."""
    return _site_selection is None or _site_selection.accepts_outputs(parsed)


def amplify_outputs_path() -> Path:
    """The site's amplify_outputs.json: PAPYRUS_SITE_ROOT, then the working directory, then the Papyrus root."""
    candidates = []
    site_root = os.environ.get("PAPYRUS_SITE_ROOT", "").strip()
    if site_root:
        candidates.append(Path(site_root))
    candidates.append(Path.cwd())
    for root in candidates:
        if (root / "amplify_outputs.json").exists():
            return root / "amplify_outputs.json"
    return PAPYRUS_ROOT / "amplify_outputs.json"


def load_amplify_outputs() -> dict:
    path = amplify_outputs_path()
    if not path.exists():
        raise ValueError(
            "No site is selected and there is no amplify_outputs.json. Sign in to a deployed site with `papyrus login <site>` "
            "(then name it with `papyrus --site <site> ...` or PAPYRUS_SITE, or run from its checkout); "
            "for a sandbox, run `npm run sandbox` first."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def graphql_endpoint() -> str:
    selected = selected_site_endpoint()
    if selected:
        return selected
    explicit = os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT", "").strip()
    if explicit:
        return explicit
    outputs = load_amplify_outputs()
    endpoint = outputs.get("data", {}).get("url") or outputs.get("aws_appsync_graphqlEndpoint")
    if not endpoint:
        raise ValueError("Could not determine GraphQL endpoint from amplify_outputs.json.")
    return str(endpoint)


def graphql_timeout_seconds(default: float = 30.0) -> float:
    raw = os.environ.get("PAPYRUS_GRAPHQL_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def storage_bucket_from_amplify_outputs(filepath: str | Path | None = None) -> str | None:
    """The media bucket: from the outputs file when it belongs to the site in use, else (signed in) the one the site publishes."""
    found = _storage_bucket_from_file(filepath)
    return found if found or filepath else site_published("media_bucket")


def vector_index_arn() -> str:
    """The site's knowledge vector index ARN, resolved one way for the hosted tools and the command line: the function's own environment
    (PAPYRUS_S3_VECTOR_INDEX_ARN), else the outputs file that belongs to the site in use, else (signed in, or the operator named the site) the ARN the
    site publishes in its site file. Empty when none is known."""
    found = (os.environ.get("PAPYRUS_S3_VECTOR_INDEX_ARN") or "").strip()
    if found:
        return found
    path = amplify_outputs_path()
    if path.exists():
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            parsed = None
        if isinstance(parsed, dict) and outputs_belong_to_selection(parsed):
            found = (((parsed.get("custom") or {}).get("knowledgeQuery") or {}).get("s3VectorIndexArn") or "").strip()
            if found:
                return found
    return (site_published("vector_index_arn") or "").strip()


def _storage_bucket_from_file(filepath: str | Path | None) -> str | None:
    path = Path(filepath) if filepath else amplify_outputs_path()
    if not path.is_absolute():
        path = PAPYRUS_ROOT / path
    if not path.exists():
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not filepath and not outputs_belong_to_selection(parsed):
        return None
    storage = parsed.get("storage") or {}
    return storage.get("bucket_name") or storage.get("bucketName")


def identity_pool_id_from_amplify_outputs(filepath: str | Path | None = None) -> str | None:
    """The Cognito identity pool the signed-in user lane trades its ID token with for S3 credentials."""
    explicit = (os.environ.get("PAPYRUS_IDENTITY_POOL_ID") or "").strip()
    if explicit:
        return explicit
    found = _identity_pool_from_file(filepath)
    return found if found or filepath else site_published("identity_pool_id")


def _identity_pool_from_file(filepath: str | Path | None) -> str | None:
    path = Path(filepath) if filepath else amplify_outputs_path()
    if not path.is_absolute():
        path = PAPYRUS_ROOT / path
    if not path.exists():
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not filepath and not outputs_belong_to_selection(parsed):
        return None
    auth = parsed.get("auth") or {}
    return auth.get("identity_pool_id") or auth.get("identityPoolId")
