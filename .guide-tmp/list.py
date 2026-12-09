import sys
sys.path.insert(0,'src')
from papyrus.operator.command_usage import _ENTRIES, GENERATED
print('writes-no-dry-run:', [k for k,v in _ENTRIES.items() if v.writes=='writes'])
print('gen applies:', [k for k,v in GENERATED.items() if v[1]=='writes' and k not in _ENTRIES][:200])
