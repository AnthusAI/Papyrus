p='src/papyrus_content/newsroom_process.py'
s=open(p).read()
s=s.replace("TEMPLATE_VERSION = 2","TEMPLATE_VERSION = 3",1)
step='''    Step("related_content", "copywriting", "Editor or reviewing agent", "Link related content",
         "papyrus stories suggest-links --story {story}", LIVE, True,
         "Read only: ranked related articles, posts and References from the Story's concepts. Link the good ones with stories link-story (and link-concept for a missing concept); "
         "record the ones skipped with a reason. Mark it done or skipped with stories step --step related_content.", True),
'''
s=s.replace('    Step("fact_check",',step+'    Step("fact_check",',1)
open(p,'w').write(s)
