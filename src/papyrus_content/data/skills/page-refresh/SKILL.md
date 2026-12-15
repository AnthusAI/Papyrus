---
name: page-refresh
description: >-
  Use when an edit must be visible on a Papyrus site now instead of after the cache lifetime: refresh a page, a Story's pages, or the index pages, or re-render pages from the deployed hooks.
metadata:
  audience: editor
---

# Page refresh

> **CLI syntax:** the exact `papyrus` commands, with the flags each takes, are in `papyrus guide publish`. Do not guess a flag.

Papyrus sites keep a page at the edge for the cache lifetime (an hour by default). That stays. This skill is for the moments an edit has to be seen now.

Start with `papyrus stories page refresh LINEAGE`: it re-renders the Story's page and the index pages that list it, then purges them, on the papyrus tools and on the command line. More than five paths are a dry run that lists them; read the list, then repeat the command with `--confirm`. The command only starts the re-render and answers at once with a job key and a `check` command; it never waits (the connector's function is stopped after 25 seconds, and an "Internal error" there meant the wait ran out). Say how it ended with `papyrus stories page status LINEAGE`: `state` is `done`, `failed` (with `reason`), `running` or `unknown`; the last two are not failures, so ask again later instead of starting another. After tagging or linking a Story, read the `rerender` block of the answer: it lists each re-render's job key and says plainly that it is not confirmed yet or could not be started; ask with `papyrus stories page status LINEAGE --job-key KEY`, and run `stories page refresh LINEAGE` if it failed.

On the command line, with AWS credentials, the operator commands reach further:

| Need | Command |
| --- | --- |
| Re-project one Story, purge exactly its pages and the index pages that list it (both URL forms), and check the live page shows the new version | `papyrus system pages update-live --story LINEAGE` (command line only); the first call is a dry run that lists the paths, then repeat with `--run` |
| A template or hook change is deployed but existing pages still have the old markup | `papyrus system pages rerender --story LINEAGE` (command line only), `--indexes` (optionally `--under /PREFIX/`, repeatable, to rebuild only the index pages under that URL path) or `--all` |

Pick the smallest command that covers the edit, and look before you purge.

Rules:

- NEVER run `aws cloudfront create-invalidation` yourself, in any form. It bypasses the cap and the dry-run rule, and once purged 625 paths (about 3 USD) for one stale article. All invalidation goes through these commands.
- The cap is 25 paths per call. A refusal names `--force-paths N`; that flag is for a person who has read the list, never something to add on your own because a call was refused. `--indexes`, `--all` and a re-render never imply it.
- Run with `--dry-run` first when you are unsure: it prints the exact paths and the most they can cost, and changes nothing.
- A page is purged under every URL form it is cached under (`/dir/`, `/dir/index.html`) and as its Markdown twin. Do not purge one form by hand and call it done.
- `rerender` runs as a job the command follows: exit 0 done, 1 failed, 5 `STILL RUNNING, not failed` or `OUTCOME NOT KNOWN, not failed`. Exit 5 is not a failure and a second re-render is not needed: run the `--status` command it prints (`rerender --story LINEAGE --status`).
- Never ask for a wildcard or the whole site. A path with `*` is refused. `rerender --all` rewrites every page and purges them all by name: dry-run it and say how many paths it is before running it.
- A publish already purges the pages it rewrote on a site that invalidates on Save. Use a refresh for what a publish did not reach: index pages that were not rewritten, a story edited some other way, a site that does not invalidate on Save.
- Read the answer: `rendered.ok` (re-render only) and `invalidation.ok` are separate. `invalidation.status` is `invalidated` with the CloudFront invalidation `id` and `status` (`InProgress` completes in seconds to a minute), or `failed` with the reason. The first 1,000 paths a month are free, then 0.005 USD each.
- From the signed-in lane a re-render of the index pages or the whole site is scheduled, not finished, when the answer says `scheduled`.
- A publish reports its own stages (`saved`, `projected`, `invalidated`, `verified`) with an exit code per failed stage: `papyrus stories publish --id ID --json`, and `--verify` to wait for the public page. Check the exit code (3 checklist open, 4 page not built, 5 still building, 6 cache not purged, 7 public page stale), never a text marker. A purge failure (6) is not a write failure: the page is written; use a refresh. See `docs/site-hosting.md`, "What `content publish` reports".
