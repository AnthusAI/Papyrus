import json

d = json.load(open('.guide-tmp/draft.json'))
lines = []
for path, v in sorted(d.items()):
    if v['usage']:
        usage = v['usage']
        src = 'doc'
    else:
        usage = None
        src = 'none'
    writes = 'writes' if v['applies'] else ('reads' if v['reads'] else '?')
    lines.append((path, usage, writes))
out = ['"""Usage lines drafted once from each command\'s docstring (or, failing that, the option names its code reads).',
       '',
       'Hand-written entries in `command_usage.py` win over these. When you change a command, edit its entry here or move it to',
       '`command_usage.py` with a real summary. `usage` is None when the command documents nothing yet. `writes` is `writes` (it',
       'calls `resolve_mutation_apply`, so it writes unless `--dry-run`), `reads`, or `?` (not stated: assume it writes).',
       '"""',
       'from __future__ import annotations', '', 'GENERATED: dict[str, tuple[str | None, str]] = {']
for path, usage, writes in lines:
    out.append(f'  {path!r}: ({usage!r}, {writes!r}),')
out.append('}')
open('src/papyrus/operator/command_usage_generated.py', 'w').write('\n'.join(out) + '\n')
print(len(lines))
