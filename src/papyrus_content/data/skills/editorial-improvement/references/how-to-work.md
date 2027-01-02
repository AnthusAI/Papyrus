# How to work

Part of the editorial-improvement skill (`papyrus skills show editorial-improvement`).

### 1. Read before you touch anything

- **The live page.** Fetch it, and look at it the way its reader will.
- **The current stored version.** Run `stories show LINEAGE` for its
  state, then pull the current version's stored body and front matter with
  `stories export-files --story LINEAGE --body-file body.md --front-matter-file front.yaml`
  (read only; `--version N` pulls an older one). Edit from that stored text. Never
  rebuild it from the live page or its Markdown twin: those have rewritten
  picture paths and no citation data. If the CLI version the site needs is
  older than `stories export-files`, stop and ask whoever assigned the work how to
  read the stored version; the brief should say.
- **The site's mission, policies and audience.** Run
  `papyrus guidelines show-policy-pack --section SECTION --output pack.json` (command line only). The audience in the
  pack is who you write for. Many sites' readers are not technical: if a
  reader in their eighties could not follow a paragraph, rewrite it.
- **The site repository's AGENTS.md, from `origin/develop`.** It says which
  CLI version to use against that site's backend, how figures are rendered
  and what is live. A CLI newer than the site's backend can fail on reads,
  so use the version it names.
- **Related Stories on the site.** Link to them, and never duplicate them.

### 2. Diagnose, then choose a thesis

Most weak articles are a list of sourced examples that never add up to
anything. Ask what the examples have in common that no single one shows.
Before rewriting, write down two or three candidate theses with a line of
evidence for each. Choose the one every example supports. If the evidence
only supports one, choose that.

Analysis is welcome, stated as plain fact and backed by the sources. The
site's voice is not defined here: read it with `papyrus guidelines show --kind
writing` (add `--section SECTION` for the Story's section) before you write,
and follow it. Do not moralize, and do not hedge: a sentence that steps outside
the argument to qualify or disclaim the evidence is a mistake. Rework the claim
it protects until that claim is true as written, then cut the disclaimer.

If the assigner named a specific problem, solve that first and most visibly.
The named problem is what they will check. Direction from the assigner
outranks your own choices and the site's general guidance (a headline they
dictate, say, even if the site prefers statement headlines). Follow it, and
note any conflict in the report. Direction that arrives mid-task replaces
your thesis choice; say in the report what you had chosen.

### 3. Research and fact-check

- Every claim needs a source you actually opened. Read the passage, not the
  search snippet.
- Mark company-supplied numbers as the company's.
- When two sources disagree, say so instead of choosing one silently.
- If a claim cannot be supported, narrow it or cut it. Report what you left
  out.
- File new References from a catalog (`references create-from-catalog`),
  link them with roles, and cite them in front matter. Do this as soon as you
  have the sources, not at the end: filing takes minutes and can time out.
  Re-running the identical command is safe and confirms what was filed.
- When a fetch tool is refused, try another reader (a browser pane, `curl`),
  not a different claim. A Reference whose stored capture is empty has to be
  read at its source.

### 4. Rewrite

Restructure so that:
- the opening sets up the thesis
- each section moves it forward
- the ending pays it off with a conclusion or a test the reader can watch,
  not a summary

Write plainly:

- **Explain jargon.** Give each technical idea an everyday comparison: a MIDI
  file is a player-piano roll, firmware is the program in a microwave.
- **Short paragraphs.** One idea each.
- **No AI-slop phrasing.** Cut lines that state the obvious for effect
  ("nobody could do it for him"), staged reveals ("Here is the catch", "Then
  came…", "They found something else"), punchline couplets, "It is X, and it
  is not Y" contrasts, and a clever closing kicker. Say plainly what
  happened, as the sources support it. Read every sentence you add, and ask
  whether a careful human editor would have written it.
- **No self-reference.** Phrases like "in this story", "our report on…" and
  "the sources used here" trip the policy check, and so do "we believe" and
  "our reading is". The article never talks about itself: write "A is red". Work references to other
  pieces into the prose as links.
- **No speed bragging.**

### 5. Pictures

The headline picture and the diagrams often decide whether anyone reads the
piece, and sites run A/B tests on them. So over-produce:

- Make at least one diagram that carries the thesis. A diagram that explains
  beats a decorative one.
- Make two or more alternative headline pictures.
- Put the best one or two live. Keep the rest as source files in your
  working folder and list them in the report. Do not save candidates as
  unpublished draft versions.

Follow the site's figure rules and the figures skill (`papyrus skills show figures`),
with these always on:
- Light and dark pictures every time.
- Never colour alone: use labels and marks, because some readers are
  colourblind.
- The site's own drawn and generated figures carry no credit line unless
  the site's rules say otherwise. Third-party pictures always carry their
  licence and credit. When you keep one of the site's own pictures that
  carries an old "Approved by NAME" credit, remove the credit. A site's
  figure README may still describe an approval step; the no-approval rule
  wins.
- A picture you keep from the stored version is carried into the new version
  when the body names it by its stored `assets/...` path. If you name it by
  a local file name instead, pass the file with `--images`.
- Use a generated image only where the site has image generation set up and
  you can see the result before applying it.

### 6. Typesetting

Use Markus directives where they help a reader skim and understand. The
names Markus accepts are `callout` (with `note`, `tip`, `warning` and
`caution`), `pull-quote`, `two-up` with `column`, `figure`, `details`,
`tabs`, `card`, `step-list`, `timeline`, `metric` and `bar-chart`. `::image`
and `::video` handle pictures and video (see
[markus-content-markup.md and the
Markus language reference for attributes).
`::tweet{url="https://x.com/USER/status/ID"}` shows an X post as a static card:
the save fetches it once and stores a snapshot, so write only the line (never
the `tweets:` front matter) and cite it as `[@tweet-ID]`. Run
`papyrus guide write-story` for refresh and the fallback.

Good uses:
- A short "the short version" note near the top of a long piece.
- One or two pull quotes: short lines from the article, set away from the
  sentence they repeat.
- A `two-up` to set two attributed statements or a before-and-after side by
  side.
- A `details` block for material most readers can skip.

Each site styles these differently, and a site may not style some of them at
all. After publishing, look at every component on the live page. If one
renders as plain text, that is a site defect. Report it rather than
rewriting the article around it. Use `>` only where the site defines what a
blockquote means; on some sites it draws the large pull-quote panel.

### 7. Check, save, publish, verify

1. Run `editorial check --draft BODY.md` on the draft. Fix real violations.
   Reword false positives when the rewording is no worse, and note them when
   it would be.
2. Save the version with `stories save-revision-from-files L --version-id <version-id> --body-file B
   --front-matter-file F --images DIR --reason R`. Pass `--images` with
   every picture the body names, day and Night versions, whenever the body
   names pictures by local file name.
3. Run the lens checks on the saved version (`stories check-lenses`; the site-level checks read the
   site's web directory from `PAPYRUS_SITE_STATIC_DIR`). If they
   find something to fix, fix it and save again. Expect check, save,
   lens-check, and perhaps one more save.
4. Close the Story's checklist steps honestly. A skip needs a real reason.
   Record the review steps against the version you publish, not an earlier
   one. Don't set a star rating. If a site's rating gate blocks publishing
   an unrated Story, stop and report it.
5. Publish with `ops content publish --id L-vN --json`. Saving alone does
   not publish.
6. Fetch the live page with a cache-busting query. Check the headline, the
   new passages, every picture in both themes and every component. A
   "timed out" publish often still finishes within a minute, so check
   before re-running anything. The same goes for a re-render or link command
   that prints "failed": check the stored page before trying again.

If Papyrus misbehaves (a refused save, a missing carried-forward picture, a
gate that cannot be met honestly), stop that step and report it with the
exact command and output. Do not work around it: no hand-written records,
no hand purges, no direct database or bucket writes.
