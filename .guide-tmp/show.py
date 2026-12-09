import json, sys
e = json.load(open('/private/tmp/claude-502/-Users-home-Projects/f48eecf1-1905-4a55-ae79-973fb25835bd/scratchpad/extract.json'))
for k in sys.argv[1:]:
    print(k, e.get(k))
