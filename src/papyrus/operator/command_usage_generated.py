"""Usage lines drafted once from each command's docstring (or, failing that, the option names its code reads).

Hand-written entries in `command_usage.py` win over these. When you change a command, edit its entry here or move it to
`command_usage.py` with a real summary. `usage` is None when the command documents nothing yet. `writes` is `writes` (it
calls `resolve_mutation_apply`, so it writes unless `--dry-run`), `reads`, or `?` (not stated: assume it writes).
"""
from __future__ import annotations

GENERATED: dict[str, tuple[str | None, str]] = {
  'system content adopt-tenant-data': (None, '?'),
  'system content backfill-body-attachments': (None, 'writes'),
  'system content backfill-tenant-id': (None, '?'),
  'system content convert-bodies': (None, '?'),
  'system content copy-backend': (None, '?'),
  'system content export-published': (None, 'reads'),
  'system content import-markus': (None, 'writes'),
  'system config check-access': (None, 'reads'),
  'system pages inspect': (None, 'reads'),
  'system content list-published': (None, 'reads'),
  'system content derive-markus': (None, '?'),
  'system pages project': (None, '?'),
  'system config set-publish-approval': (None, '?'),
  'system deployments start-rebuild': (None, '?'),
  'system pages create-renditions': (None, 'writes'),
  'system pages rerender': (None, '?'),
  'system config check-schema': (None, 'reads'),
  'system content scrub-inline-bodies': (None, 'writes'),
  'system content seed-edition': (None, '?'),
  'system pages update-live': (None, '?'),
  'system deployments upload-preview': (None, '?'),
  'system corpora check-local': (None, 'reads'),
  'system corpora sync-from-cloud': (None, '?'),
  'system corpora sync-to-cloud': (None, '?'),
  'system corpora bootstrap-worker': (None, '?'),
  'system site copy': (None, '?'),
  'auth': (None, '?'),
  'doctor': (None, '?'),
  'guidelines check-unchecked-drafts': (None, 'reads'),
  'help': (None, '?'),
  'login': (None, '?'),
  'logout': (None, '?'),
  'references request-delegation': ('--agent <your name> [--hours N] [--wait] [--token-file <path>]', '?'),
  'whoami': (None, '?'),
}
