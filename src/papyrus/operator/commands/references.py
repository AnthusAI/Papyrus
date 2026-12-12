from __future__ import annotations

from papyrus_content.publication import normalize_corpus_key

from ..config import OperatorConfig, parse_operator_flags, resolve_default_corpus_key
from ..errors import OperatorError
from ..output import format_meta_line, print_tabular
from ..backends.base import create_backend

REFERENCE_LIST_COLUMNS = ("kind", "status", "id", "title", "corpus", "url")
ASSIGNMENT_LIST_COLUMNS = ("kind", "status", "id", "type", "title")


def list_assignments_from_backend(config: OperatorConfig, *, limit: int, status: str, assignment_type: str) -> None:
  """Print the Assignment rows of the configured operator backend (the local pod, or the operator fixture) after the backend line."""
  rows = create_backend(config).list_assignments(limit=limit, status=status, assignment_type=assignment_type)
  print(format_meta_line(backend=config.backend))
  if config.backend == "local":
    print("hint=Use kbs for board columns and transitions")
  print_tabular(rows, columns=ASSIGNMENT_LIST_COLUMNS)


def list_references_from_backend(config: OperatorConfig, *, limit: int, status: str) -> None:
  """Print the Reference rows of the configured operator backend (the local pod, or the operator fixture) after the backend line, newest first, in the publication's default corpus."""
  corpus_key = normalize_corpus_key(resolve_default_corpus_key(config))
  rows = create_backend(config).list_references(corpus_key=corpus_key, limit=limit, status=status, order="newest")
  print(format_meta_line(backend=config.backend, corpusKey=corpus_key))
  print_tabular(rows, columns=REFERENCE_LIST_COLUMNS)


def run_references_register(config: OperatorConfig, flags: list[str]) -> int:
  options, _ = parse_operator_flags(flags)
  active_config = _with_overrides(config, options)
  backend_name = str(options.get("backend") or active_config.backend)
  if backend_name != "local":
    raise OperatorError("papyrus references add-to-local-pod is only supported for --backend local")

  url = str(options.get("url") or "").strip()
  title = str(options.get("title") or "").strip()
  status = str(options.get("status") or "pending").strip().lower()
  why = str(options.get("why") or "")
  story_id = str(options.get("story") or "").strip() or None
  corpus_key = str(options.get("corpus-key") or resolve_default_corpus_key(active_config))
  reference_id = str(options.get("id") or "").strip() or None

  if not url:
    raise OperatorError("papyrus references add-to-local-pod requires --url")
  if not title:
    raise OperatorError("papyrus references add-to-local-pod requires --title")

  backend = create_backend(active_config)
  backend.register_reference(
    story_id=story_id,
    url=url,
    title=title,
    status=status,
    why=why,
    corpus_key=corpus_key,
    reference_id=reference_id,
  )
  return 0


def accepted_flags_for(command: str) -> set[str]:
  if command == "papyrus references add-to-local-pod":
    return {"--url", "--title", "--status", "--why", "--story", "--corpus-key", "--backend", "--id"}
  if command == "papyrus assignments list":
    return {"--limit", "--status", "--type", "--backend"}
  if command == "papyrus references list":
    return {"--limit", "--status", "--backend"}
  return set()


def _with_overrides(config: OperatorConfig, options: dict[str, str | int | bool]) -> OperatorConfig:
  from ..config import load_operator_config

  backend_override = str(options["backend"]) if "backend" in options else None
  corpus_override = str(options["corpus-key"]) if "corpus-key" in options else None
  if backend_override or corpus_override:
    return load_operator_config(
      config_path=str(config.config_path) if config.config_path else None,
      backend_override=backend_override,
      corpus_key_override=corpus_override,
    )
  return config
