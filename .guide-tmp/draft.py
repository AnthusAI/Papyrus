import ast, sys, json, pathlib, re
sys.path.insert(0, 'src')
from papyrus.operator.help_dispatch import all_routes, route_tree
from papyrus.operator.group_commands import COMMAND_USAGE

root = pathlib.Path('src/papyrus_content')
funcs = {}
mods = {}
for p in root.rglob('*.py'):
    try:
        t = ast.parse(p.read_text())
    except Exception:
        continue
    mf = {n.name: n for n in ast.walk(t) if isinstance(n, ast.FunctionDef)}
    mods[p] = mf
    for n, node in mf.items():
        funcs.setdefault(n, []).append((p, node, ast.get_docstring(node) or ''))

OPT = ('options', 'opts', 'parsed')


def flags_of(node, mf, depth=1, seen=None):
    seen = seen if seen is not None else set()
    out = set()
    uses_apply = False
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name) and f.id == 'resolve_mutation_apply':
                uses_apply = True
            if isinstance(f, ast.Attribute) and f.attr == 'get' and isinstance(f.value, ast.Name) and f.value.id in OPT:
                if n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                    out.add(n.args[0].value)
            if isinstance(f, ast.Name) and f.id == 'parse_repeated_option' and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant):
                out.add(n.args[1].value)
            if depth > 0 and isinstance(f, ast.Name) and f.id in mf and f.id not in seen:
                if any(isinstance(a, ast.Name) and a.id in ('options', 'flags', 'opts') for a in n.args):
                    seen.add(f.id)
                    o, u = flags_of(mf[f.id], mf, depth - 1, seen)
                    out |= o
                    uses_apply = uses_apply or u
        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id in OPT and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
            out.add(n.slice.value)
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str) and any(isinstance(o, ast.In) for o in n.ops):
            c = n.comparators[0]
            if isinstance(c, ast.Name) and c.id in ('options', 'flags'):
                out.add(n.left.value)
    return out, uses_apply


READ = re.compile(r'^(list|show|status|inspect|inspect-page|check.*|export.*|search|related|query|versions|next|events|packets|profiles?|preflight|policies|labels|audit|quality|schema-check|graph-artifacts|reindex-plan|preview-reindex|validate-profiles|context|pack|get|history|resolve|diff|review-queue|capabilities|brief|prompt|runs|signals|duplicates|packets|for-object|build-context)$')
OPERATOR_GROUPS = {'reporting', 'research', 'sections', 'procedures', 'analysis', 'editions', 'batch', 'videos', 'cyclotron'}

out = {}
for r in all_routes():
    node = route_tree()
    for w in r:
        node = node[w]
    if node:
        continue
    path = ' '.join(r)
    cmd = r[-1].replace('-', '_')
    grp = r[-2] if len(r) > 1 else ''
    cands = [f"{grp}_{cmd}", f"{r[0]}_{cmd}", f"{'_'.join(r[:-1])}_{cmd}", cmd, f"{grp}_{cmd}_command", f"content_{cmd}"]
    found = None
    for c in cands:
        if c in funcs:
            found = (c, funcs[c])
            break
    usage = None
    fl = set()
    applies = False
    doc = ''
    if found:
        for p, nd, d in found[1]:
            o, u = flags_of(nd, mods[p])
            fl |= o
            applies = applies or u
            if d and not doc:
                doc = d
    first = doc.strip().splitlines()[0] if doc.strip() else ''
    if first.lower().startswith('papyrus '):
        m = re.match(r'papyrus\s+(?:[a-z0-9-]+\s+){1,3}?(.*)$', first)
        rest = first
        # strip the leading words that name the command
        words = ['papyrus'] + r
        toks = first.split()
        i = 0
        while i < len(toks) and i < len(words) and toks[i] == words[i]:
            i += 1
        rest = ' '.join(toks[i:])
        # drop trailing explanation after ': '
        usage = rest
    reads = bool(READ.match(r[-1]))
    out[path] = {
        'usage': usage, 'doc': first if not first.lower().startswith('papyrus ') else '', 'applies': applies, 'reads': reads,
        'fn': found[0] if found else None,
    }
json.dump(out, open('.guide-tmp/draft.json', 'w'), indent=1)
print(len(out), sum(1 for v in out.values() if v['usage']), 'with usage')
