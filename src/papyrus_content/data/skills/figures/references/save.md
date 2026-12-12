# Saving a figure into a Story

Part of the figures skill (`papyrus skills show figures`). Read it once the figure has passed its checks and you have looked at both pictures.

## No approval step, no credit

Our own figures need no person's approval and carry no credit. Looking at both pictures (step 5 of the skill) is your check; then save. When a person does approve a cover, record it as metadata only (the Story's front matter `coverImage` record: `approvedBy`, `approvedAt`; the figure's `approved_by`), never in `credit` or a caption: the approver's name is never shown to a reader. Do not add an approval step, or ask for one, that the person did not ask for. Third-party images are different: they are always credited. This skill never touches them.

## Save it into the Story

Quote the receipt of your figure check or render with `--guidance` when you save a figure the hosted way (`papyrus figures check` returns it); a render's `SLUG.figure.json` already carries it. A save with neither warns `guidance-not-read`, and a site that sets `requireGuidanceReceipt` refuses it.

```sh
papyrus figures directive show ./figures/SLUG  # (command line only)
```

Put the printed `::image{}` line where the figure belongs in the draft. Put `SLUG.png`, `SLUG.dark.png` and `SLUG.figure.json` in the pictures folder and save with `papyrus stories save-revision-from-files LINEAGE --version-id <version-id> --body-file draft.md --images ./pictures --reason "..."` (command line only). Your sign-in is enough: each picture goes to the site through an upload slot and the site stores the pictures and saves the version in one step, all of them or none. The hosted tools do not offer this command, because it reads a folder; there, bring the pictures in with `images candidates create` and put the figure on the Story with `images apply`. The save pairs the dark file automatically, and prints a `figure-light-only` warning if you forgot it (a site can set `requireDarkFigures` so that the save is refused instead): fix that rather than ignoring it. Show the editor the console link of the saved version, as the other steps do. A figure used as the cover (front matter `image`) closes the checklist's `illustration` step once it is a stored asset (no approval needed by default; a site that opted in also needs `coverImage: {srcPath: assets/SLUG.png, approvedBy: NAME, approvedAt: DATE}` and an `Approved by NAME` image line, as above) and, where the site requires dark figures, its dark picture is saved too; you cannot mark that step done by hand, and only a person can record an exception with a reason.
