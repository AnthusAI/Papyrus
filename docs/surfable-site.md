# Surfable site: relations a page is built from

Epic PPY-6bd9810f. Goal (Ryan, 2026-11-09): keep readers on our site. A page of the standard front end now knows three things about a published Story that
live in `SemanticRelation` rows rather than in its front matter. `papyrus_content/projection/site_relations.py` reads them; the standard projector turns
them into data a page and a site hook can use.

| Fact | Relation | What the page gets |
| --- | --- | --- |
| A Story is based on a Reference | `uses_evidence` from the Story to the Reference, metadata `role: based_on` | A cited source whose address matches an accepted Reference's `sourceUri` links to our newest published Story based on it (`internalUrl`, see [markus content markup](markus-content-markup.md#how-the-bibliography-links-a-source)). |
| A Story is about a concept | `mentions`, `tagged_with` (or the older `related_to`) from the Story to a `SemanticNode` | `page.concept_links`: the concept pages that are published (`entityKey` is the part of `nodeKey` after `editor_concept--`), most used first, then by name. Rejected nodes are skipped. |
| A Reference is linked to a Story, in any role | `uses_evidence` from the Story (an `item`) to a `Reference`, the one link `papyrus stories references link S --reference R [--role LABEL]` writes from the command line and the connector alike (metadata `kind: story.reference`, optional `role`) | `page.related_references`, the Related findings rail: see [the rail](#the-related-findings-rail). |
| A Story is related to another Story | `see_also` between two `item` rows, symmetric | `page.related_stories`: the related published Stories, newest first, each `{itemId, type, section, title, url, image, summary, date}`. Never the Story itself, never an unpublished one. |

A new `see_also`, Reference or concept link only shows on a story's page once that page is rendered again, so the link commands (`stories related link`, `stories references link` and `unlink`, `stories concepts link`) and the agent tools `papyrus_link_stories`, `papyrus_link_story_reference` and `papyrus_link_concepts` re-render the affected published stories right after they write, with `site_rerender_pages` (scope story, `invalidate: false`) one story at a time (a progress line is printed before each; each is a server job the command follows for up to `PAPYRUS_PROJECTION_TIMEOUT_SECONDS`, and one still running is reported as unconfirmed, not failed) and never an edge purge: the HTML lifetime is five minutes and CloudFront bills every purged path. See [Linking stories to each other](story-reporting.md#linking-stories-to-each-other).

`page.concept_links`, `page.related_references` and `page.related_stories` are fields of `StandardPage` on item pages (empty on wiki pages). A hook takes `page` and draws them.

## The Related findings rail

`page.related_references` is what a site draws as its Related findings rail (Machines on Machines does, in `web/hooks.py`). There is one rule, the same whichever tool linked the Reference:

* **Which.** Every Reference with a current `uses_evidence` link from the Story, in any role (`consulted`, `cited`, `based_on`, `see_also`, any label, or none), that is **accepted**. A pending, recommended or rejected Reference is not shown, and a link taken back with `stories references unlink` is gone.
* **Except.** A Reference whose address (`sourceUri`, compared as the citations do: no scheme, tracking parameters, fragment, `www.` or trailing slash) is already in the Story's own front matter `citations:` list is left out, so a source is never shown twice on a page.
* **In what order.** The shared order of `quality_ranking.py`, the same one every list of Stories and References follows: an editor's stars (a person-accepted Reference with no rating counts as three), decayed by the age of its acceptance with the half-life of the site's listing bucket (`listings.bucket`, `week` by default; with `none`, the plain order of stars then newest). The stars are read at projection time and never reach the page.
* **What a hook receives.** Each Reference is `{referenceId, lineageId, title, url, host, image, summary, medium, acceptedAt, note, role}`; `image`, `summary` (the generated card summary), `medium`, `note` and `role` are `None` when there is none. The captured text is never included.

The order depends on the day (a rolling bucket), so it is corrected whenever something already re-renders the page: a link, an unlink, a rating, a release's projection or a reconcile. Specs: `features_backend/stories/story-reference-links.feature`.

## Finding what to link

The links above are written by people or agents; the candidates come from the same relations. `papyrus stories links suggest S` (read only, no model call)
starts from the Story's concept edges (`tagged_with`, `related_to`, accepted `mentions`), adds the concepts near them (confirmed `concept.link` rows, then co-occurrence
on published Stories and accepted References), scans the carriers of those concepts, and prints a ranked **See also** / **Posts** / **Related findings** list with the
shared concepts and the ready `link-story` command. It leaves out what the page already shows (`see_also` between Stories in either direction, and References already linked in any role).
`papyrus knowledge concepts search "text"` finds a concept to tag with when the story has none. See [Suggesting related content](story-reporting.md#suggesting-related-content).

## What the read costs

It is bounded and indexed; nothing scans a table. For N published Stories: `ceil(N/25)` requests on `semanticRelationsBySubjectState` (the Stories'
own relations), the same number on `semanticRelationsByObjectState` (Stories that point at them), one `Reference` read per 25 `based_on` relations and one
`SemanticNode` read per 25 concepts that have a public page. Machines on Machines (about 120 published Stories) is roughly ten to fifteen requests per
site index. The result rides on `SiteIndex.relations`; the directory source (a local checkout) has none.

## How stale pages are rebuilt

`StandardMarkusProjector.shared_inputs` now includes `SiteRelations.digest_input()`. When a Story is published or withdrawn, a concept page appears, or a
relation changes, the digest changes, the engine sets `follow_up_item_pages`, and the item pages are rendered again; a page whose bytes did not change is
not written or purged. Cost: the follow-up renders every item page of the site in memory. A finer dependency (only the pages that cite a given address)
would need a per-page input digest that the engine does not have; none was invented.
