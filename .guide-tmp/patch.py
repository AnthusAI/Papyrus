import re
p='.guide-tmp/draft.py'
s=open(p).read()
s=s.replace("    elif fl:\n        fl = sorted(x for x in fl if x not in ('h', 'help'))\n        usage = ' '.join(f'[--{x}]' for x in fl)\n","")
open(p,'w').write(s)
