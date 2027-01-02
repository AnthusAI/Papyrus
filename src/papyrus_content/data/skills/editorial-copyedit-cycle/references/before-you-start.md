# Before you start

Part of the editorial-copyedit-cycle skill (`papyrus skills show editorial-copyedit-cycle`).

- **Connect to the site.** Use the publication's configured editorial session
  (`papyrus login <site>`). The explicit IAM operator lane is
  `PAPYRUS_GRAPHQL_AUTH=iam` with `AWS_PROFILE=papyrus-production`, plus
  `PAPYRUS_SITE_ROOT` pointing at a folder holding the deployed backend's
  `amplify_outputs.json`. `scripts/connect.sh <workdir> <amplify-app-id>` builds
  that file from the main-branch backend stack and prints the exports. Choose IAM
  deliberately; never fall back to it after a failed user session. IAM signing
  needs `boto3`, and saving versions needs the `papyrus-newsroom[markus]` extra.
- **Load context and policies** before editing:

  ```bash
  papyrus guidelines context show --backend cloud --section SECTION_ID --format json
  papyrus guidelines show-policy-pack --section SECTION_ID
  papyrus guidelines list-policies
  ```

  Omit `--section` for publication-wide work, or use the context command's
  `--story`/`--assignment` selector to resolve the section. Doctrine and Humanus
  rule controls complement each other; load both. Keep the context hash and
  source revisions privately. Missing, denied, conflicting or ambiguous required
  context stops the pass; do not substitute seed YAML.
- Keep doctrine, policy examples, model prompts and editorial reasons private.
  Do not copy them into public source, fixtures, issues, logs, feeds or reader
  content. Synthetic test guidance is fine in public tests.
- **Keys**: `TYPESAFE_API_KEY` for judgment policies and `OPENAI_API_KEY` for
  rewrite options. Load them into the command's environment only; never print
  them. A 401 `token_invalidated` means the key was revoked. Say so, and tell the
  person which `.env` needs a new key. Test both before the pass, not forty
  minutes in: run one `check` and one `suggest` on a short draft first.
- **The dek and the blurb differ on purpose.** The blurb is a short summary for
  index pages and cards and must stand alone; the dek (subtitle) is read on the
  article page with the headline and the opening paragraph, so it must read
  smoothly with them. Do not report a difference in wording, length or content
  between the dek and the blurb as an inconsistency, a possible error or a
  mismatch, and do not "harmonise" one to match the other. Report them only when
  they are identical copies (that is a defect), or when the blurb cannot stand
  alone or the dek does not read with the headline.
- Know the article's section: section policies replace publication controls with
  the same key.
