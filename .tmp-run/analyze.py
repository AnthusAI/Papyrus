import csv, json, subprocess, sys
D="/private/tmp/claude-502/-Users-home-Projects/f48eecf1-1905-4a55-ae79-973fb25835bd/scratchpad/assoc/"
rows=list(csv.DictReader(open(D+"story_pairs.tsv"),delimiter="\t"))
want=[1,2,5,8,11,12]
def run(story, *extra):
    out=subprocess.run(["bash",".tmp-run/live.sh","stories","suggest-links","--story",story,"--json","--include-linked","--limit","100","--budget","3000",*extra],capture_output=True,text=True).stdout
    i=out.index('{\n  "ok"')
    return json.JSONDecoder().raw_decode(out[i:])[0]
res={}
for n in want:
    r=rows[n-1]
    for a,b in ((r["story_a_lineage"],r["story_b_lineage"]),(r["story_b_lineage"],r["story_a_lineage"])):
        d=run(a,"--kinds","articles,posts")
        rank=None
        for kind in ("articles","posts"):
            for idx,c in enumerate(d["candidates"][kind],1):
                if c["id"]==b: rank=(kind,idx,c["score"],c["path"],c.get("alreadyLinked",False))
        print(n,a[:40],"->",b[:40],rank,"requests",d["requests"],flush=True)
