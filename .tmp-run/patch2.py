p='src/papyrus_content/link_suggestions.py'
s=open(p).read()
s=s.replace('''min_score: float = 0.0,
                  now: datetime | None = None)''','''min_score: float = 0.0,
                  include_linked: bool = False, now: datetime | None = None)''',1)
s=s.replace('''            if (kind == "item" and owner_lineage in linked_stories) or (kind == "reference" and owner_lineage in linked_references):
                continue''','''            already = (kind == "item" and owner_lineage in linked_stories) or (kind == "reference" and owner_lineage in linked_references)
            if already and not include_linked:
                continue''',1)
s=s.replace('''"subjectId": edge.get("subjectId")})''','''"subjectId": edge.get("subjectId"), "linked": already})''',1)
s=s.replace('''"shared": list(dict.fromkeys(shared)), "path": entry["best"][1], **extra}''','''"shared": list(dict.fromkeys(shared)), "path": entry["best"][1], **({"alreadyLinked": True} if entry.get("linked") else {}), **extra}''',1)
open(p,'w').write(s)
p='src/papyrus_content/link_suggestions_commands.py'
s=open(p).read()
s=s.replace('''min_score=min_score)''','''min_score=min_score, include_linked=bool(options.get("include-linked")))''',1)
s=s.replace("[--min-score S] [--json]\n","[--min-score S] [--include-linked] [--json]\n",1)
s=s.replace("sit unlikely","")
s=s.replace('''item['path']}")''','''item['path']}" + ("\\talready linked" if item.get("alreadyLinked") else ""))''',1)
open(p,'w').write(s)
