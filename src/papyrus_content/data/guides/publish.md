# Publish and make it visible

Publish a Story, schedule it, take it down, and make an edit visible on the live site.

### Preview first, then schedule the publish
**Lane:** both. Read only.

Publishing is not how to look at a Story. To show a person a draft in the site's real layout, give them its preview link with `papyrus stories preview link LINEAGE` (see Write and move a Story, "Show a person the draft on the site before it is published"), let them read it, then choose the time with `papyrus stories schedule` below (or publish when the site's rules say so). The preview is never indexed, listed or announced, and a first-draft preview becomes the live page when the Story publishes. For a pending change to a live Story, use `papyrus stories preview link LINEAGE --version 3`; the link remains separate from the live page and requires a signed-in editor.

### Publish a version
**Lane:** both. **Writes:** yes; `--dry-run` previews.

```sh
papyrus stories publish LINEAGE --version-id LINEAGE-v3
```

`--version-id` is the **current version** id (`LINEAGE-vN`, the one `stories show` prints); a stale one is refused. Stops with `[placeholder-slug]` for a placeholder address, `checklist-open` while procedure steps are open, and refuses an untyped Story. Close the checklist honestly first (see Checks). Related content is part of that: a Story publishes with at least one linked Story and one linked Reference (the step `related_content` is measured from the stored links, a kind with no suggested candidate is met by itself, and a skip needs a reason that the publish answer shows). A **tweak** of a Story that is public now (every save is a tweak unless it was saved with `--rewrite`) is judged only on what it changed: its cover when a picture changed (the illustration step), and the citation check for a sentence that carries a citation, or a citation, that it changed or added (`papyrus stories citations worklist` marks the passages whose earlier answers still hold as `carried`, so you answer only the new ones). No other step blocks it, not even one that was never done or that the template gained later. A first publication, a rewrite (or any chain of saves since the live version that includes one) and a Story that is not public (unpublished or retired) meet the whole checklist. Link before you publish: `papyrus stories links suggest LINEAGE`, then each link as an inline hyperlink in the copy plus `papyrus stories related link` or `papyrus stories references link`. A version saved as a rewrite reopens the copy edit, the review lenses and any skip of them when it is saved, so a review done for an earlier text never lets the rewritten text publish: record each again for this version (an agent in a signed-in session can record a review itself). A tweak keeps them. Say `--rewrite` when you save a version whose claims, argument or structure changed.

### When the site needs approval

An agent signed in as an editor publishes as that editor does: on a site that requires approval, `stories publish` from a signed-in session (the command line after signing in (command line only), or the hosted tools) is the approval and goes ahead, as an editor pressing Publish in the console does, and `stories request-publish` is the one-call alternative that publishes at once where the site asks for none. A run with no sign-in (an unattended run under the site's agent policy) never approves: its publish raises one review request. An agent in a signed-in session may also answer that request (`papyrus reviews answer REQUEST --decision approve`), and the next publish goes through. The rest of this section is for a call with no session. An agent's publish, correction, unpublish, retire or schedule follows the site's own setting (`papyrus system config show`, `publishApproval`), exactly as a person's does. Where the site does not require approval, it goes ahead. Where it requires approval, the answer is `approval-required`: nothing public changed, and one review request waits in the Notification Center. Do not publish again and do not work around it; tell the person who asked you which request is waiting. `approval-rejected` means a person refused that version: change the text to ask again. `papyrus reviews show <request>` reads the request. A translation follows its original and needs no request.

### Retire a Story
**Lane:** both. **Writes:** yes, immediately; `--dry-run` lists what would change.

Use it to take a published Story down for good. Papyrus keeps no redirects, so the Story's address answers not found; readers are not sent to another Story.

```sh
papyrus stories retire LINEAGE --version-id <version-id> --revision <revision> [--reason TEXT] [--dry-run]
```

It removes any schedule the Story has first (a scheduled publish would bring it back), unpublishes the Story and moves it to the `retired` stage (every version stays). The Story leaves listings, the sitemap, feeds, public data and the cross-story boilerplate check. The command prints the pages written and the exact paths purged; it never purges more than the site's cap. It refuses a Story that was never published (spike it instead). The page work runs as a background job the command follows (the same job status as a publish), so it ends with the pages written, or with `still-running` and the command to check again, never with a timeout for work that went on; it reports a failure only when the job fails. Against a backend that predates it, it fails at once and says to deploy one that includes PPY-f171b4. The command line has no way to bring a retired Story back: `retire` takes only `--version-id`, `--revision`, `--reason` and `--dry-run`.

Retiring also takes back what was announced about the Story (`withdrew` lines): every Announcement that is now only about retired Stories is withdrawn, Delivery by Delivery, as `papyrus announcements withdraw` does. A Delivery that has not gone is stopped. A post that already went on X is deleted by the site's own X channel, which this command line does not hold, so its line says `NOT withdrawn` and names the Delivery; it stays sent until the site's own stack withdraws it.

### Schedule a Story to publish later
**Lane:** editor. **Writes:** yes, immediately (no `--dry-run`). Needs the site's `publication.timeZone` (a site without it answers `scheduling-off`).

Set the time the Story publishes. At that time the site publishes the Story's newest saved version, once, by the normal publish path; the Story keeps its first publication date and the version records "scheduled by" you.

```sh
papyrus stories schedule LINEAGE --version-id <version-id> --at '2026-11-13 09:00'
papyrus stories clear-schedule LINEAGE
papyrus stories scheduled list --from '2026-11-09 00:00' --to '2026-11-15 23:59'
papyrus stories scheduled list --story LINEAGE --states overdue
papyrus stories times suggest --story LINEAGE
```

A time without an offset is read in the publication's time zone and stored as a UTC instant; `2026-11-13T14:00:00Z` or `2026-11-13T09:00:00-05:00` is exact. A wall-clock time that does not exist there (the spring-forward gap) is refused (`nonexistent-time`); one that happens twice (fall back) is refused with both choices (`ambiguous-time`): type it again with the offset. A time that has passed is refused. A Story has one schedule; scheduling again moves it, and `papyrus stories clear-schedule LINEAGE` removes it. The schedule belongs to the Story and publishes its newest saved version at the time: a tweak saved after scheduling is what goes live, and saving never needs the schedule made again. `--version-id` is only a check that you read the newest version (it is refused if you did not) and pins nothing. The normal publish checks still decide at that time: if the newest version cannot publish (a rewrite left review steps open), the schedule becomes `blocked`, the site's editors get a flag in the Notification Center that names the open steps, and a save through the agent save or the console says so in its answer (`scheduleNote`) so you can close the steps before the time. Publishing the Story now, taking it down or retiring it removes its schedule. `scheduled list` shows each schedule's state: `scheduled`, `publishing`, `blocked`, or `overdue` (the time passed and it has not published: publish it now or schedule it again). `stories show` adds a `schedule` line (UTC time). The hosted tools take the same words (`stories schedule`, `stories clear-schedule`, `stories scheduled list`). Design and states: `docs/scheduled-publishing.md`.

### Make the new page visible
**Lane:** `system pages ...` is operator only (`papyrus --auth iam`; a signed-in editor session is refused); `stories page refresh` runs on either.

**Nothing purges the CDN when you publish.** The edge keeps a page for about five minutes (`s-maxage`), and batch pages refresh on their own. Purge only the one page being discussed with the editor, never batches, and never more than needed (a call over 25 paths is refused without `--force-paths N`; over 5 paths is a dry run until `--run`).

```sh
papyrus system pages update-live --story LINEAGE --dry-run  # (command line only)
papyrus system pages update-live --story LINEAGE --run  # (command line only)
papyrus system pages rerender --story LINEAGE --no-invalidate  # (command line only)
papyrus stories page refresh LINEAGE
papyrus stories page status LINEAGE
papyrus system pages inspect --story LINEAGE  # (command line only)
```

- `update-live` on a Story that was never published stops with `site_update_live: refused [not_found]: No published Story with lineage id ...`; publish first.
- `update-live` re-projects one Story, purges exactly its pages and the index pages that list it (12 exact paths for a typical article) and checks the live page shows the new version. The dry run prints `site_update_live: ok (dry run: nothing written or invalidated)`, the pages and `invalidation: ok (dry-run), 12 paths`.
- `rerender` is a job the CLI follows to the end: exit 0 done, 1 failed, 5 `STILL RUNNING, not failed` (the wait, `PAPYRUS_PROJECTION_TIMEOUT_SECONDS`, ran out) or `OUTCOME NOT KNOWN, not failed` (the start request got no answer). Never read exit 5 as failure and never start a second one: run the `rerender ... --status` command the output prints, which asks once where the job stands. It needs a backend with the async re-render handling (PPY-4611d5).
- `rerender --no-invalidate` rebuilds the pages from the deployed hooks and **does not purge**; use it after link writes when the edge may wait five minutes. The link commands (`stories related link`, `stories concepts link`, `stories references link`) re-render the published Stories whose page changed by themselves (never purging, a failure is only a warning, at most 20 per command); there is no `--no-rerender` on them.
- `stories page refresh LINEAGE` is the editor's way: it re-renders the Story's page and the index pages that list it and purges them; more than five paths are a dry run until you repeat it with `--confirm`. It starts the re-render and answers at once with a job key (the connector's function is stopped after 25 seconds, so nothing waits). Say how it ended with `stories page status LINEAGE` (state `done`, `failed` with the `reason`, `running` or `unknown`; `running` and `unknown` are not failures, ask again later). A re-render that saving, tagging or linking started names its job key in its answer's `rerender` block (`jobs`, `warning`): ask with `stories page status LINEAGE --job-key KEY`, and repeat `stories page refresh LINEAGE` if it failed.
- `system pages inspect (--story LINEAGE | --path PATH)` is read only unless `--fix`: the record, the stored page and what the edge serves, with one verdict.
- Purge only exact pages (both URL forms and the Markdown twin), never `/*`.

The link commands (`stories related link`, `stories references link`, `stories concepts link` and their `unlink`) re-render the affected published pages with no purge, so the change shows within about five minutes:

```sh
papyrus stories related link LINEAGE --to OTHER_LINEAGE --note "Earlier coverage"
```

Linking one Story to another is both: the stored relation above and a natural inline hyperlink in the body copy, built from the other Story's public address (never a slug) and saved as a new draft version.

A write that links nothing new re-renders nothing, so `rerender` by hand is only for a page that still looks stale.
