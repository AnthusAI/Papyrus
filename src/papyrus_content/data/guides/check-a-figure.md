# Check a figure

Check a chart or diagram against the site's design system and figure rules, then draw its light and dark pictures. A figure is a folder with `figure.svg` and `figure.json`; both pictures are always made.

Read the rules, the shape library and the site's design system first (its version, roles, fonts and worked examples; it also says when the site stores none):

```
papyrus figures rules show
papyrus figures primitives show
papyrus figures design show
```

Or get the design system with the guidance in one answer: add `--with-design-system` to `figures rules show`, `figures primitives show`, `figures check`, `guidelines context show` or `skills show figures`. The answer carries the version, every role's colour in light and dark, the type roles, canvas and fonts (by name), the brand book and component guidelines in full and each worked example's `figure.json`, or says the site stores none (then never invent a brand). This is all an agent connected over MCP needs to draw in the house style:

```
papyrus figures rules show --with-design-system
papyrus skills show figures --with-design-system
```

Check the source without drawing it. Give the SVG as the body and the JSON as `--metadata`. The answer lists problems, warnings, the `::image` line for the Story and which rules applied; it works on the hosted tools too. With no stored design system it stops: add `--neutral-default` only for the unbranded default and say so in your note.

```
papyrus figures check --metadata '{"slug":"flow","kind":"diagram","alt":"A flow","caption":"The flow","layout":"wide"}'
```

Draw the pictures on a machine with Chromium or Chrome, and print the line to paste into the Story:

```
papyrus figures render ./flow  # (command line only)
papyrus figures directive show ./flow  # (command line only)
```

## Render a figure in light and dark
**Lane:** both (it reads the signed-in site's design system and writes only local picture files).

A figure is a folder with `figure.svg` (colors as `{role}` names, type as `t-<role>` classes) and `figure.json` (the acceptance criteria, alt text and caption; no credit, since our own figures carry none). The skill `src/papyrus_content/data/skills/figures` says when to draw and how to choose a form; no person's approval is needed unless the site opted in (`illustrationRequireApprovalCredit`); the rules are `papyrus figures rules show` (the signed-in site's own text when it saved figure rules, otherwise the general rules; it says which on stderr; `--packaged` prints the general ones) and the shape library `papyrus figures primitives show`. Both light and dark are mandatory: `render` always writes both from the one source.

```sh
papyrus figures rules show
papyrus figures primitives show
papyrus figures render ./search-nobody-sees --check-only  # (command line only)
papyrus figures render ./search-nobody-sees --out ./pictures  # (command line only)
papyrus figures render ./search-nobody-sees --design-system ./design-system --out ./pictures  # (command line only)
papyrus figures render ./search-nobody-sees --neutral-default --json  # (command line only)
papyrus figures directive show ./search-nobody-sees  # (command line only)
```

- With no `--design-system` and no `--neutral-default`, `render` draws with the design system the **signed-in site stores** (see "Read and publish the site's design system" below) and prints a `figures: using the site's stored design system` line on stderr. `--design-system DIR` overrides it with a folder: `mapping.json` (roles, canvas, fonts, tokens inline or `tokens_file`), the font files it names, and optional `examples/NAME/figure.svg` + `figure.json`. **A site with no design system:** pass `--neutral-default` (unbranded grays, this machine's own sans-serif, no logos) and tell the person you did. Never invent a brand. If the site stores none or cannot be read, the command refuses and says why; it does not fall back.
- It prints `SLUG: PROBLEM: ...` and `SLUG: note: ...` lines and `SLUG: ok` or `SLUG: FAILED`, and exits 1 when any figure fails. A problem in either theme fails the figure. `--json` prints the same as data. `--check-only` writes nothing.
- On success it writes `SLUG.png` (light), `SLUG.dark.png` (dark) and `SLUG.figure.json` (marks the pictures as a figure) next to the source, or into `--out` (one figure only). The pictures are twice the canvas size with the fonts in the pixels.
- It needs `pip install playwright` and either `playwright install chromium` or Google Chrome. Without them the command says so and stops; nothing else in the CLI needs it.
- `directive` prints the `::image{}` line for the Story from `figure.json`; put it in the body and save with `stories save-revision-from-files LINEAGE --version-id <version-id> --body-file draft.md --images ./pictures` (command line only; your sign-in is enough; see "Save a version"). The checker cannot judge whether the figure makes sense: look at both pictures yourself. It prints no credit unless `figure.json` names a real `Source:`; `approved_by` is optional metadata.

## Localize a figure for a translation (optional)
**Lane:** both. Reads the Story and its translation; writes only the translation (`STORY--LANGUAGE`), and only with `--save` or `figures variant`.

A translation shows the original's picture with its alt text and caption translated, and that is complete. Prefer figures that need no translation (figure rules, section 8). When a figure holds words and a language variant is worth it:

```sh
papyrus figures variants create ./figures/hazard --story STORY --language es-419 --out ./figures  # (command line only)
papyrus figures variants create ./figures/hazard --story STORY --language es-419 --save --reason "Spanish labels"  # (command line only)
papyrus figures variants save-revision --story STORY --language es-419 --original assets/story/hazard.png --light hazard-es.png --dark hazard-es.dark.png --reason "Spanish labels"  # (command line only)
```

- `variants create` translates only the SVG's `<text>` content, the alt text and the caption (the Story's glossary, register notes and Humanus checks; findings are printed as `note:` lines and never block), renders light and dark with the usual figure checks, and prints the `papyrus figures variants save-revision` (command line only) command for the pictures; `--save --reason` stores them as the translation's variant in one go (`--dry-run` previews). A figure with no text says so and does nothing.
- `variants save-revision` is the manual path for any picture, rasters included: the files become the translation's picture in place of `--original` (the `src` on the original Story), with `--alt` and `--caption` when the words changed. Without `--dark`, a figure is refused where the site requires dark figures. The front matter records `imageVariants`, so a re-translation keeps it.
- `papyrus.story.localize` reports `imagesWithText`, the source's figures or cover that hold words and have no variant in that language: advice for an editor, never a hold.

## Read and publish the site's design system
**Lane:** both. `show` and `pull` read (`pull` writes only the local folder); `push` writes a new design system version unless `--dry-run`.

A site's tokens, fonts, role mapping and worked examples are backend data, kept beside its mission and policy. An agent that can sign in to the site reads them; the site's repository publishes them at deploy.

```sh
papyrus figures design show
papyrus figures design show --version 2 --json
papyrus figures download-design-system ./design-system  # (command line only)
papyrus figures download-design-system ./design-system --force  # (command line only)
papyrus figures publish-design-system ./design-system --reason "New display font" --dry-run  # (command line only)
papyrus figures publish-design-system ./design-system --reason "New display font"  # (command line only)
```

- `design show` prints the version, who saved it and why, the figure and type roles, the fonts, the worked examples, the site's figure settings and the files of its guide, or says the site has no design system (then use `--neutral-default` and say so, or ask for one). `--version N` reads an older version; `--json` prints it as data; `--guide` prints the guide (brand book and component guidelines) in full.
- `download-design-system DIR` writes the stored files back exactly as they were published (text verbatim, fonts as files, `settings.json` when set). `DIR` must be new or empty unless `--force`. The folder works as `figures render --design-system DIR`.
- `publish-design-system DIR --reason TEXT` checks the folder first (every role present, a light and a dark value for every color, the fonts it names exist, the ground standing out from the page, no inverted region, no pure white or black) and refuses one that cannot draw. An unchanged folder makes no version. A folder holds `mapping.json`, its tokens file, the fonts, `examples/NAME/figure.svg` + `figure.json`, and an optional `settings.json` such as `{"requireDarkFigures": true}`, or is in the native layout (`design-system.json`, `figures.json`, `tokens.json`, `README.md`, `components/NAME/README.md`, fonts, examples), which is stored with its guide; a folder with no `settings.json` keeps the site's settings. Signed in, the author is the person; on the operator lane `--author-label` is required. `--dry-run` lists what would be stored and writes nothing. This is the command a site repository runs as part of its deploy.
- The site setting `requireDarkFigures` makes `stories save-revision` refuse a figure with no dark picture (see "Save a version"). The editorial context pack points at the design system when the site has one.
