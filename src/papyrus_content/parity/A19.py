"""Work item A19: filing a catalog's sources as pending References, moved onto the caller's own site sign-in.

Moved: ``references create-from-catalog``, as a signed-in intake only. A shim in this file runs the existing intake function (``register_pending_catalog``, which calls the
``intakePendingReferences`` action that already admits an editor's token) on the caller's client, so the AWS-lane plan-and-apply branch of the old function is never reached.
A call files at most ``SOURCES_PER_CALL`` sources and prints a ``next-token`` for the rest; asking for more in one call (``--limit`` above the cap) needs an admin.
The flags that need a local steering file or an operator's identity (``--config``, ``--actor``, ``--reason-code``, ``--classifier``, ``--title-subtitle-enrichment``) are not offered.

Not moved, and left in ``data/cli_only/A19.json`` with the reason:

* ``references create-from-catalog-split`` needs the local steering config for its research corpus key, builds a client of its own and writes scratch files in the temp folder.
* ``system corpora register-catalog-in-batches`` needs the local steering config and a local catalog path and run folder, and starts ``poetry run papyrus`` for each batch.
* ``system corpora enrich-references-in-batches`` starts ``poetry run papyrus references curate-recent`` for each batch, which makes paid model calls the hosted tools hold no key for.
"""
from __future__ import annotations

import json
import tempfile
from dataclasses import replace
from pathlib import Path

from ..grammar import references
from .adapter import PagingRule, module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration, role_of_caller

SOURCES_PER_CALL = 20
CREATE_FROM_CATALOG_WORDS = "references create-from-catalog"
SHIM_FUNCTION = "papyrus_content.parity.A19:file_catalog_sources_as_pending_on_callers_token"
KEPT_OPTIONS = ("catalog", "corpus-key", "status", "ingestion-rationale", "dry-run")
PAGING = PagingRule(token_flag="next-token", batch_flag="limit", batch_size=SOURCES_PER_CALL, token_pattern=r"next-token\W+(\d+)")


def file_catalog_sources_as_pending_on_callers_token(flags: list[str]) -> None:
    """File one capped slice of the catalog through the signed-in intake and print the ``next-token`` that continues it."""
    from ..graphql_authoring import create_authoring_client
    from ..options import parse_options, resolve_mutation_apply
    from ..reference_intake_cli import register_pending_catalog

    options = parse_options(flags)
    apply = resolve_mutation_apply(options, CREATE_FROM_CATALOG_WORDS)
    if not options.get("catalog"):
        raise ValueError("references create-from-catalog requires --catalog <catalog.json>.")
    catalog = json.loads(Path(options["catalog"]).read_text(encoding="utf-8"))
    if not isinstance(catalog, dict) or not isinstance(catalog.get("items"), list):
        raise ValueError("The catalog must contain an items array.")
    offset = int(options.get("next-token") or 0)
    size = int(options.get("limit") or SOURCES_PER_CALL)
    if size < 1 or offset < 0:
        raise ValueError("--limit must be a positive number and --next-token a number from an earlier answer.")
    items = catalog["items"]
    with tempfile.TemporaryDirectory(prefix="papyrus-catalog-slice-") as folder:
        slice_path = Path(folder) / "catalog-slice.json"
        slice_path.write_text(json.dumps({**catalog, "items": items[offset:offset + size]}), encoding="utf-8")
        client, _ = create_authoring_client()
        register_pending_catalog(client, {**options, "catalog": str(slice_path)}, apply=apply)
    if offset + size < len(items):
        print(f"references\tcreate-from-catalog\tnext-token\t{offset + size}\tremaining={len(items) - offset - size}")


def _refuse_a_call_above_the_cap_unless_admin(move_handler):
    def run(staff, principal, **arguments):
        from ..command_runner import ToolForbidden

        if int(arguments.get("limit") or 0) > SOURCES_PER_CALL and role_of_caller(principal, staff) != ADMIN:
            raise ToolForbidden(f"papyrus {CREATE_FROM_CATALOG_WORDS} files at most {SOURCES_PER_CALL} sources in one call for an editor; filing more in one call is for the "
                                "site's admin group (admin). Continue with the next-token instead.")
        return move_handler(staff, principal, **arguments)

    return run


def _create_from_catalog_move():
    original = next(verb for verb in references.VERBS if verb.words == CREATE_FROM_CATALOG_WORDS)
    options = {name: original.options[name] for name in KEPT_OPTIONS}
    options |= {"limit": {"type": "integer", "minimum": 1}, "next-token": {"type": "string", "pattern": "^[0-9]+$"}}
    shim_verb = replace(original, cli_function=SHIM_FUNCTION, options=options, required=("catalog",),
                        help="File a catalog's sources as pending References through the signed-in intake, at most 20 sources a call; the answer's next-token continues it. "
                             "Safe to re-run: the id comes from the URL. Every item holds only a source address, an item id, a title, a media type and an ingestion rationale. "
                             "Writes unless --dry-run.")
    move = move_wrapped_verb(shim_verb, ParityDeclaration(least_role=EDITOR, file_inputs={"catalog": "catalog"}), paging=PAGING)
    return replace(move, handler=_refuse_a_call_above_the_cap_unless_admin(move.handler))


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_create_from_catalog_move(),))
