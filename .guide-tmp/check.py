import json, sys
sys.path.insert(0,'src')
from papyrus.operator.command_usage import _ENTRIES
d=json.load(open('.guide-tmp/draft.json'))
for k,u in _ENTRIES.items():
    v=d.get(k)
    if v is None: print('NO ROUTE', k); continue
    has_dry='--dry-run' in u.usage
    if u.writes=='dry-run' and not v['applies'] and not has_dry: print('claims dry-run, handler has no resolve_mutation_apply:',k,v['fn'])
    if u.writes in('writes','reads') and v['applies']: print('claims',u.writes,'but handler resolves apply:',k,v['fn'])
