import csv, json, subprocess
D="/private/tmp/claude-502/-Users-home-Projects/f48eecf1-1905-4a55-ae79-973fb25835bd/scratchpad/assoc/"
rows=list(csv.DictReader(open(D+"reference_candidates.tsv"),delimiter="\t"))
print(rows[0].keys())
by={}
for r in rows: by.setdefault(r["article_lineage"],[]).append(r)
for art,rs in by.items():
    out=subprocess.run(["bash",".tmp-run/live.sh","stories","suggest-links","--story",art,"--json","--kinds","references","--limit","100","--budget","3000"],capture_output=True,text=True).stdout
    d=json.JSONDecoder().raw_decode(out[out.index('{\n  "ok"'):])[0]
    refs=d["candidates"]["references"]
    for r in rs:
        rank=next((i for i,c in enumerate(refs,1) if c["id"]==r["reference_id"]),None)
        print(art[:45],"|",r["reference_title"][:50],"| judgment:",r["judgment"],"| rank",rank,"of",len(refs),"| req",d["requests"],flush=True)
