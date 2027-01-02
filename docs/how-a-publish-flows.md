# How a publish flows

This page is for editors. It explains what happens when you press a button in the newsroom, and what to do when something looks wrong.

## Save is live

On a Markus site (for example pilobol.us or anth.us), saving a live article puts the change on the website within a few seconds. There is no Republish button and nothing to wait for in the background. When Save finishes, the notice says the item is live and shows its address. Open that address to check it.

What the system does for you on a save:

1. It stores your change.
2. It rewrites the article's page, and only the other pages that show the article: the home page, the lists of articles, tag pages and the sitemap.
3. It tells the website's cache to forget exactly those pages, so visitors get the new version.

If the change is not visible after about a minute, see "If something looks stale" below.

## Drafts, publishing and unpublishing

- **Draft.** A new article starts as a draft. A draft is private. It is not on the website and nobody outside the newsroom can read it. The buttons are **Save** and **Publish**. Nothing saves by itself: while you have unsaved changes, a bar at the bottom of the editor offers **Save** and **Cancel**.
- **Publish.** Publish makes the article live. The page appears on the site and in the lists, tag pages and sitemap.
- **Save on a live article.** **Save** stores your edit as a new draft version. The live page does not change until you publish that version.
- **Unpublish.** The page leaves the website and the lists, and its address stops working (visitors see the "not found" page). The article and all its versions stay in the newsroom, and you can publish it again.
- **Changing the address (slug).** The old address stops working (visitors see the "not found" page); nothing redirects to the new one.

## A site can require a person's approval to publish

Each site has a **publish approval** setting, stored as site data in its backend (not in a repository and not in an environment variable). It has two values:

- `not_required` (the default, and what a site has when nothing is stored): publishing works as described above, for a person and for an agent alike.
- `required`: nothing publishes unless an editor approved that version of the article.

When it is `required`:

- **An editor publishing, in any signed-in session, is the approval.** Pressing **Publish**, or **Save** on a live article, in the newsroom, or running `papyrus stories publish` signed in (an agent working in an editor's sign-in included), is an editor's decision, so the gate never blocks it, and the record names who approved. If a request for that same version was already waiting in the Notification Center, your publish answers it as approved.
- **Everything else is held for a person.** A publish from an automation or procedure, from an unattended scheduled run, from an import, or from the content-actions function without a signed-in editor does not publish. It raises one **hard gate** review request about that version of the article ("Approve publishing: ...") and stops with the code `approval-required`. Trying again reuses the same request.
- **Approving the request in the Notification Center publishes that version.** The caller's next run finds it already published. Approval covers the words that were approved: if the text changes, approving publishes nothing and the next publish asks again. A rejected version stays unpublished (`approval-rejected`) until its text changes.
- **Unpublishing is never held.** Taking a live page down is not a publish, for a person or an agent.
- Changing an address (`papyrus stories update`) republishes the article, with the signed-in session's approval.

The operator reads and sets the setting. Writing needs an admin or operator credential, and a dry run writes nothing:

```bash
papyrus system config show [--json]
papyrus system config set-publish-approval --approval required --dry-run
papyrus system config set-publish-approval --approval required        # or not_required
```

It is stored on the `EditorialCheckSettings` row with the id `publish-gate` (editors can read it, only admins write it), so changing it needs no deploy. Review requests are described in [review-requests.md](review-requests.md#the-publish-gate).

### Every published version says whether someone approved it

Under either value of the setting, each publish stores an approval record in two parts.

- **What anyone may read**, on the published version's metadata under `publishApproval`: the site's rule at that moment (`siteRule`), whether a person, an agent or nobody approved (`approval` is `person`, `agent` or `nobody_asked`), and when (`at`). It never carries a name, an email address, an account id or a review request's id.
- **What signed-in editors read**, on the Story's own row under `publishRecordForEditors`, which is never copied to the published version: who published (`publishedBy`, the label as recorded), who approved (`approvedBy`), the review request that let the publish through when there was one (`reviewRequestId`), and who stated what kind of change it was.

The published version's `versionPublishedBy` follows the same label rule as `reviewedBy` (published_reviewer.py): it carries a person's name, and nothing when the recorded label is not one. The Story's own version row keeps the label as recorded.

When the rule is `not_required` and no editor's session published, the record says so in plain words: `approval` is `nobody_asked`. Nothing is left blank to be guessed later, so a reader of the record can tell an approved version from one that went live on an agent's own action.

## A site can require a note on every change to a live Story

Beside publish approval, each site has a **live change note** setting, stored in the same record. It has two values:

- `optional` (the default, and what a site has when nothing is stored): a new version of a live Story publishes with or without a note.
- `required`: a new version of a live Story publishes only when the publish says what kind of change it is. Either `--public-correction "..."`, which publishes a dated correction readers can see (it needs story history, see [story-spimes.md](story-spimes.md)), or `--no-factual-change`, the declaration that no fact changed (wording, layout, a typo). A publish with neither is refused with the code `live-change-note-required` and nothing public changes.

The rule is the same for a person and for an agent. The published version keeps the kind of the statement in its metadata under `liveChange` (`public_correction` or `no_factual_change`); who made it is kept with the editors' record of the publish, never in public. A first publish needs no note, and neither does publishing the same version again. A translation follows its original, and a wiki page or a newsletter issue's landing page is not an editor's Story, so none of the three is asked.

Set it with `papyrus system config set-publish-approval --live-change-note required|optional`, which leaves publish approval as it was; `--approval` may be given in the same call. An agent may turn the requirement on when it quotes a person's instruction, and only a person turns it off.

## Images

Add an image by uploading it in the newsroom. The system prepares the smaller sizes and modern formats it needs in the first seconds after the upload. You can save an article that uses the image straight away; if the sizes are not ready yet, that first save takes a little longer but still works.

Image files are cached by browsers for a long time. If you replace a picture, upload it under a new file name. Re-uploading under the same name can keep showing the old picture to people who saw it before.

### Dark-mode pictures

To give a picture a dark version, upload it as a second image whose name is the light picture's name with `.dark` before the extension: `figure.png` and `figure.dark.png`. Insert the light image first; uploading a `.dark` file does not add anything to the story, it just sits next to the light file. The page then shows the dark picture to readers in dark mode, following the site's own light/dark switch and, if the reader has not chosen, their device setting. The two files must have the same proportions, or the page build stops with an error naming the image. For a dark file with any other name, write `srcDark="…"` on the image line. From the command line, `papyrus stories save-revision --images <folder>` uploads the light and dark files and sets `srcDark` for you; see [story-reporting.md](story-reporting.md#saving-a-draft-with-its-pictures). See [markus-content-markup.md](markus-content-markup.md#light-and-dark-pictures).

## Some sites work differently

A Pretext site (a newspaper-style site rendered on request, such as p.apyr.us) also updates when you publish, but a page can take up to about two minutes to change for visitors.

## If something looks stale

Try these, in order:

1. Reload the page with a hard refresh (Shift and the reload button; on a phone, open it in a private tab). Your own browser is the most common cause.
2. Open the article in the newsroom and check its state: is it still a draft, or was it unpublished? Save did not run if the page showed an error.
3. Wait two minutes and look again.
4. Save the article again. This is safe: saving the same content again redoes the update.
5. Still wrong? Ask the site's operator (the person who runs the site's AWS account and deployment; for Anth.us sites, Ryan). Tell them the page address, the time you saved, and what you saw. They have two repair commands: one fixes a single missed page, and one re-checks the whole site against the newsroom and repairs anything that is out of date. Neither one changes your content.

If Save says the update did not go live, your change is still saved. The system retries by itself once, and the operator's repair command catches anything it misses.
