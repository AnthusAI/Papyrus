# Stories: from idea to published page

A Story is the one content item a publication makes. It keeps one identity from its first idea through research, writing, pictures, checks, review and publication. Editors and agents work it through one ordered procedure and one checklist, from the newsroom or the `papyrus stories` commands. These specs describe what they can rely on at each step and what stops a Story from publishing too early.

Documentation: [Story procedure](../../docs/story-procedure.md), [Content item lifecycle](../../docs/content-item-lifecycle.md), [Story reporting](../../docs/story-reporting.md), [Fact-checking](../../docs/fact-checking.md), [Editorial checks](../../docs/editorial-checks.md), [Images](../../docs/images.md), [Review requests](../../docs/review-requests.md), [Story spimes](../../docs/story-spimes.md)
Guide: `papyrus guide revise-story`

## A Story has one lifecycle

This group covers what a Story is, what types it can have, and how it is created, described and deleted.

- [A Story is one content item with one lifecycle](story-lifecycle.feature)
- [The Story board is idea, reporting, review, published, held and spiked](board-stages.feature)
- [A site defines its own Story types](story-types.feature)
- [An editor chooses a Story's type from the command line](story-type-flag.feature)
- [A Story's deck is always the dek of its front matter](item-deck.feature)
- [A Story based on a Reference is linked to it and written in our own words](story-from-reference.feature)
- [A source that already has a Story is not given a second one](story-from-source-dedupe.feature)
- [An operator links Stories to their References in bulk, with the declared provenance](story-references-link-in-bulk.feature)
- [A Story made with a Reference keeps the link and says when it could not be made](story-create-with-assignment.feature)
- [An editor deletes an unpublished Story with a record of why](story-delete.feature)

## The procedure and checklist say what remains

One ordered list of steps and one stored checklist per Story record what was done, by whom and why a step was skipped.

- [One definition of the Story procedure](story-procedure.feature)
- [A site defines its own Story procedure](story-procedure-site.feature)
- [The editorial checklist of a Story](story-checklist.feature)
- [A checklist step's record says whether it needs a note](checklist-step-note-rule.feature)
- [next-steps gives one answer about what remains](stories-next-one-answer.feature)
- [A skipped step keeps the version it was skipped for](story-skip-carry.feature)
- [Check what the newsroom already covers before pitching a lead](existing-coverage-lookup.feature)
- [Every Story's checklist starts with checking what the newsroom already covers](coverage-check-step.feature)

## Commands and the board

Editors and agents reach Stories through one command grammar, and the lists match what the board shows.

- [The stories group on the unified grammar](stories-grammar.feature)
- [A Story told in several languages is one row in the Stories list](story-list-language-groups.feature)
- [The remaining stories commands run on the unified grammar](stories-operator-verbs.feature)
- [stories list lists the same Stories the board shows](stories-list-board-parity.feature)
- [A Story keeps its star rating through every new version](story-stars.feature)
- [Editors find Stories by star rating from the command line](story-stars-cli.feature)
- [A rating whose page rewrite fails is rewritten on the retry](story-stars-retry.feature)
- [A site writes what a good Story is, for each Story type, and the star suggestion starts from it](quality-rubric.feature)
- [Rating is part of publishing](story-rated.feature)
- [People write notes on a Story as themselves, agents write agent notes](story-notes.feature)
- [Machine processes write no Messages](messages-only-from-people-writers.feature)
- [A Story can hold several variations to choose from](story-variations.feature)
- [Basic content measurements of a Story](story-measurements.feature)
- [A Story with pictures is saved through the site](story-save-keeps-pictures.feature)
- [A new Story's first save from its empty draft is accepted](story-first-save-from-empty.feature)

## Assignments hand work between responsibilities

An Assignment is a request one person or agent makes of another on a Story.

- [Assignments are created, listed, read and updated the same way every time](assignment-management.feature)
- [A signed-in editor moves an Assignment with status mutations](assignment-status-commands.feature)
- [An Assignment is the request one responsibility makes of another](assignment-handoff.feature)
- [Multi-search asks several providers about one Assignment](assignment-multi-search.feature)

## Research and writing work from shared context

Agents research and write from the publication's policy and one context pack, and keep their sources and pictures with each version.

- [Agents work from the publication's current editorial policy](editorial-context.feature)
- [The stored guidance reaches every model request](editorial-model-context.feature)
- [A reporting agent works from a context pack](newsroom-context-pack.feature)
- [An outline and a draft come from the standard context packs](story-writing.feature)
- [An editor marks a consulted source as cited](story-reference-role.feature)
- [An editor links a Story to related Stories](story-links.feature)
- [A Reference linked to a Story shows on its Related findings rail](story-reference-links.feature)
- [Saving a Story version with the pictures its text uses, signed in](story-version-images.feature)
- [Saving a new version keeps its images](story-version-media.feature)
- [Moving a Story on the board keeps everything the Story carries](story-move-keeps-its-record.feature)

## Checks before anyone relies on the text

Code proves what it can and agents or people judge the rest.

- [Editors check a Story against editorial policies](editorial-checks.feature)
- [The editorial check reads a saved version's language](editorial-check-input.feature)
- [The copy-edit gate fixes only what is mechanical](copy-edit-gate.feature)
- [Everything a model writes from sources is fact checked in layers](fact-check.feature)
- [Every citation is checked before a Story publishes](story-fact-check.feature)
- [The fact-check reads the citations a Story really makes](story-citation-components.feature)
- [A Story cites in one syntax, and a Gatsby component is converted to it](story-citation-convert.feature)
- [An agent closes the checklist steps it did, under the checklist's own rules](agent-completes-checklist-steps.feature)
- [A Story a run makes from a finding closes direction, research and outline by their records](story-real-steps.feature)
- [check-lenses reports what code can check for the four audiences](lens-check.feature)

## Pictures and figures

A Story that needs a cover or a figure cannot publish without it, and every picture is made and kept the same way.

- [Illustration is a checklist step and a publish gate](story-illustration.feature)
- [The Illustration lifecycle is data](illustration-lifecycle.feature)
- [One table of image operations that every front end is generated from](image-operations.feature)
- [An editor brings a picture in with sign-in only, with its dark twin and its credit](image-upload-candidates.feature)
- [An agent brings a picture in from a web address, which the image function fetches safely](image-candidate-from-url.feature)
- [An editor puts a candidate picture on a Story as its cover or an inline picture with sign-in only, and takes it off again](image-apply-signed-in.feature)
- [The image operations have one door](image-door.feature)
- [The exact request to the image model is shown before anything is made](image-prompt-preview.feature)
- [Pictures are generated only where a person approved spending](image-generate.feature)
- [Rounds and pictures are kept as catalog rows and private files](image-generate-persistence.feature)
- [Figures are drawn once, rendered in light and dark, and checked](figures.feature)
- [An X post written into a Story is shown as a card the page serves itself](embedded-posts.feature)
- [An embedded X post is translated into the language of the page, and the original stays the post's own words](embedded-post-translation.feature)

## People review before publishing

Review requests and approval gates put a person in the path where a site wants one.

- [Human review points let any step ask a person](review-requests.feature)
- [A soft review's deadline is a timer](review-deadline-timers.feature)
- [The human review stamp is read from the lineage being published](story-review-stamp.feature)
- [The reviewer of a published version is on the published record](published-reviewer.feature)
- [A site can require a person's approval before anything publishes](publish-approval-gate.feature)
- [An agent's change to a live Story follows the site's approval setting](agent-live-story-change.feature)
- [A publish request works for a Story that was never saved](publish-request-never-saved.feature)
- [Approving a publish request also confirms the review and the suggested stars](publish-review-and-rating-together.feature)
- [A publish refused by the checklist says so in a way a script can read](publish-checklist-open.feature)

## Publishing and scheduling

Publishing makes a draft readable to guests, reports each stage, and can happen at a time an editor chose.

- [Publishing makes a draft readable and unpublishing takes it back](publish-item.feature)
- [A publish is answered at once and its page follows](publish-jobs.feature)
- [Publishing reports each stage on its own](publish-stages.feature)
- [Publishing several versions builds their pages once](publish-batch.feature)
- [Publishing a new version replaces the pictures of the one it supersedes](publish-prunes-unstamped-media.feature)
- [A new Item version is created with its language](item-create-keeps-language.feature)
- [The item-pages pass is done in parts](item-pages-in-parts.feature)
- [A Story goes live at the time an editor chose](scheduled-publishing.feature)
- [The command line and agents schedule Stories and read the schedule](scheduled-publishing-cli.feature)
- [The newsroom suggests a time from the publication's own rhythm](scheduled-publishing-suggestion.feature)

## Editing history stays traceable

Editors can trace every change to a Story and its source, while readers see only what went live.

- [A Story enters the reader's history with its first publication](spime-forward.feature)
- [Editing a live Story preserves the previous public version](spime-console.feature)
- [A Story revision identifies the editor that made it](spime-provenance.feature)
- [Papyrus records who operated the client](spime-sessions.feature)
- [A Story published outside the console still has a public history](spime-publication-feed.feature)
- [A newsroom reads one Story's private editing history](spime-event-pages.feature)
- [An editor suppresses earlier comparisons after a correction](spime-suppression.feature)
- [A reader can follow a correction after the old comparison is withdrawn](spime-correction-journey.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [A review done for one version stays done when a later version changes only pictures](story-done-carry.feature)
- [Linking one Story to another means an inline hyperlink and a stored relation](link-means-both.feature)
- [A Story with many long versions is read across every page of its version index](story-versions-span-pages.feature)
- [The citation check reads a draft's sources at the same time](story-fact-check-reads-sources-together.feature)
- [The dek an editor changes is the dek the page draws](story-dek-field.feature)
- [A Story's pictures are stored under its id, not its slug](story-picture-folder.feature)
- [A rating is judged against the Story's true current version however long its history is](story-rating-long-history.feature)
- [An agent signed in as an editor finishes a Story by itself](agent-finishes-story-alone.feature)
- [Related content is measured from the Story's links, never marked](story-related-content.feature)
- [A text edit reopens the steps that reviewed the old text](story-text-edit-reopens-reviews.feature)
- [A citation prints an organization author whole and a person author inverted](story-citation-author-kinds.feature)
- [A Story is opened by its web address or public id](story-by-address.feature)
- [Story tools run from the command line and the hosted tools on the caller's own sign-in](parity-a08.feature)
- [The newsroom screen lists the flags the copy-edit step waits on, and dismisses one with a reason](copy-edit-flags.feature)
- [A site can require a note on every change to a live Story](live-change-note.feature)
<!-- /generated:chapter-features -->
