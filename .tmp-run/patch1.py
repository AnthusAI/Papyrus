p='src/papyrus_content/link_suggestions.py'
s=open(p).read()
s=s.replace('''            self._published = {str(row["itemLineageId"]): row for row in self.client.list_published_item_summaries()
                               if row.get("itemLineageId") and row.get("type") in STORY_TYPES}''','''            from . import request_meter

            with request_meter.sweep("link-suggestions-published"):   # the one read of the published summaries (a few hundred rows), as stories check-links does
                rows = self.client.list_published_item_summaries()
            self._published = {str(row["itemLineageId"]): row for row in rows if row.get("itemLineageId") and row.get("type") in STORY_TYPES}''')
s=s.replace('''    node = resolve_concept_exact(current_concept_nodes(client), concept)''','''    from . import request_meter

    with request_meter.sweep("link-suggestions-concept-catalogue"):   # the exact resolver of `stories link-concept` reads the concept catalogue once
        catalogue = current_concept_nodes(client)
    node = resolve_concept_exact(catalogue, concept)''')
open(p,'w').write(s)
