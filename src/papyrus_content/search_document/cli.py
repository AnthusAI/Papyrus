"""``papyrus system search-document rebuild [--tenant ID] [--kind stories|references|all] [--corpus-key KEY[,KEY...]] [--no-text] [--write]`` (PPY-388a28).

An operator command: it needs AWS credentials (``papyrus --auth iam``) because it writes the site's storage bucket. It previews by default, printing what
it would write, and writes only with ``--write``. A deploy that wires the search document builds it once by itself (``ensure.py``); run this to build it by hand,
or again whenever the document must be rebuilt (it is derived data). Output is tab-separated lines ``system<TAB>search-document<TAB>...``.

On a shared stack each tenant has its own document, and the rebuild reads and writes one tenant's: the tenant the operator names (``--tenant``, else
``PAPYRUS_TENANT_ID`` or the named site's). With none it refuses; there is no default tenant and no rebuild of every tenant at once.
"""
from __future__ import annotations

from typing import Any

from ..options import normalize_string, parse_boolean_option, parse_options
from ..tenancy import is_shared_stack, tenant_id_from_options
from . import KINDS

USAGE = ("papyrus system search-document rebuild [--tenant ID] [--kind stories|references|all] [--corpus-key KEY[,KEY...]] [--no-text] [--write]\n"
         "  Builds the document that stories list/search and references list/search read. Previews unless --write is given.\n"
         "  On a shared stack it rebuilds one tenant's document and needs the tenant.")


def _line(*parts: Any) -> None:
    print("\t".join(["system", "search-document", *(str(part) for part in parts)]))


def command(argv: list[str]) -> int:
    """Run the command with the words after ``rebuild`` (or after ``search-document``). Returns the exit code."""
    words = list(argv)
    if words[:1] == ["rebuild"]:
        words = words[1:]
    if "--help" in words or "-h" in words:
        print(USAGE)
        return 0
    try:
        options = parse_options(words, values={"kind": "stories, references or all", "corpus-key": "a corpus key", "tenant": "a tenant id"})
        unknown = sorted(set(options) - {"kind", "corpus-key", "no-text", "write", "dry-run", "tenant"})
        if unknown:
            raise ValueError(f"Unknown flag --{unknown[0]}.\n{USAGE}")
        kind = str(options.get("kind") or "all")
        if kind not in (*KINDS, "all"):
            raise ValueError("--kind must be stories, references or all.")
        write = parse_boolean_option(options.get("write"), default=False, label="--write") and not parse_boolean_option(options.get("dry-run"), default=False, label="--dry-run")
        with_text = not parse_boolean_option(options.get("no-text"), default=False, label="--no-text")
        tenant = tenant_id_from_options(options) if is_shared_stack() else None
        if is_shared_stack() and tenant is None:
            raise ValueError("This is a shared stack: each tenant has its own search document. Name the tenant with --tenant ID; nothing was read.")
        explicit = normalize_string(options.get("tenant"))
        if not is_shared_stack() and explicit:
            # A dedicated stack acts for its fixed tenant (docs/multi-tenancy.md): an explicit tenant that differs is refused, never ignored.
            from ..tenant_context import build_invocation_tenant_context

            build_invocation_tenant_context(explicit)
    except ValueError as error:
        print(str(error))
        return 2
    from ..graphql_authoring import create_authoring_client
    from ..operator_errors import require_operator_lane
    from .backfill import rebuild
    from .reference_text import reference_text
    from .store import SearchDocumentWriter

    require_operator_lane("system search-document rebuild", "the search document", writing=write)
    kinds = KINDS if kind == "all" else (kind,)
    client, _ = create_authoring_client(tenant) if tenant else create_authoring_client()
    writer = SearchDocumentWriter.available(tenant)
    if writer is None:
        print("The site's storage bucket is not known here. Use papyrus --auth iam with the site's amplify_outputs.json.")
        return 1
    corpora: list[str] = []
    if "references" in kinds:
        from ..reference_feed_backfill import corpus_ids_for

        # With no --corpus-key the rebuild covers every corpus the site has: a site's References sit in corpora named for something other than the site.
        corpora = corpus_ids_for(client, site=None, corpus_keys=normalize_string(options.get("corpus-key")), all_corpora=normalize_string(options.get("corpus-key")) is None) \
            if tenant is None else _tenant_corpora(client, tenant, normalize_string(options.get("corpus-key")))
    _line("mode", "write" if write else "preview (nothing is written; add --write)")
    if tenant is not None:
        _line("tenant", tenant)
    counts = rebuild(client, writer, kinds=kinds, dry_run=not write, with_text=with_text, corpus_ids=corpora,
                     reference_text=lambda row: reference_text(client, writer.s3, writer.bucket, row), progress=lambda line: _line("read", line))
    for name, value in counts.items():
        _line(name, value)
    return 0


def _tenant_corpora(client: Any, tenant: str, corpus_keys: str | None) -> list[str]:
    """A shared stack's corpora of one tenant: its own ``<tenant>.knowledge-corpus-...`` ids, never another tenant's, whatever the listing returns."""
    from ..reference_feed_backfill import corpus_ids_for
    from ..tenant_knowledge_keys import corpus_id_for_key, own_corpora

    if corpus_keys is not None:
        return [corpus_id_for_key(key.strip(), tenant) for key in dict.fromkeys(corpus_keys.split(",")) if key.strip()]
    return [row["id"] for row in own_corpora([{"id": found} for found in corpus_ids_for(client, site=None, corpus_keys=None, all_corpora=True)], tenant)]
