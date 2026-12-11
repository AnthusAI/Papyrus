---
name: figures
description: Draw a diagram, chart or editorial illustration for a Papyrus Story in the site's own design system, as one SVG source rendered to a light and a dark picture, checked by `papyrus figures render` (command line only) and saved into the Story, with no credit and no approval step by default. Use when a Story would be clearer with a picture that explains something, when an editor asks for a diagram, chart or illustration, or when a copywriting or illustration step calls for a figure.
metadata:
  audience: editor
  summary: When a figure helps, how to choose its form, and drawing it once for the light and the dark theme.
  when:
    - step: illustration
    - group: figures
    - after: figures check
      unless: figure_has_criteria
    - after: figures directive show
      file: references/save.md
---

# Figures

> **CLI syntax:** the exact `papyrus` commands, with the flags each takes, are in `papyrus guide check-a-figure`. `papyrus figures <command> --help` prints a command's real usage. Do not guess a flag.

This skill is the same for every Papyrus site and names no brand. Everything that belongs to one site (its colors, fonts, canvas sizes, role mapping and worked examples) is that site's **design system**, which you read before you draw. The general rules are `papyrus figures rules show`; the shape library is `papyrus figures primitives show`. Read the rules first, every time: they are short, and they are the acceptance test.

## Two things that never bend

1. **Light and dark are both mandatory.** Every figure ships in a light picture and a dark picture. You draw once, with color *roles* (`fill="{inset}"`, never a hex value), and `papyrus figures render` (command line only) resolves the one source into both and writes `SLUG.png` and `SLUG.dark.png`. There is no light-only figure. Look at both pictures yourself, and save both into the Story.
2. **Never invent a brand.** Draw only in the design system of the site you are working on. If the site has none, say so in your note to the person, then either use the stated default (`--neutral-default`: unbranded grays and the machine's own sans-serif, nothing else) or ask them for the design system. Do not make up colors, fonts, logos or a "house style".

## 1. Find the site's design system

**The fastest way, and the only one an agent connected over MCP needs:** ask for the design system with your figure guidance. Add `--with-design-system` to the command you read guidance with (on the command line or in the command you send the hosted `papyrus` tool):

```sh
papyrus skills show figures --with-design-system
papyrus figures rules show --with-design-system
papyrus guidelines context show --story LINEAGE --with-design-system
```

The answer then carries the site's design system: its version, every figure role's colour in light and in dark, the type roles (`t-<role>` classes with family, size and weight), the canvas, the fonts by name, the brand book and component guidelines in full, and each worked example's `figure.json`. Font files, previews and example SVGs are named, not inlined. If the site stores none, the answer says so with the neutral-default rule below. Without the option, `figures rules show` and `figures check` end with a hint that says whether the site has a design system. `figures primitives show` and `figures check` take the same option.

Sign in to the site (`papyrus login SITE_HOST`) and run `papyrus figures design show`. A site's design system is backend data, kept beside its mission and policy: a folder's worth of files (`mapping.json`, the tokens and fonts it names, and worked examples under `examples/NAME/`, each a `figure.svg` and `figure.json`; or the native layout a Claude design system is kept in, where `figures.json` maps the roles, `tokens.json` holds the tokens, and `README.md` and `components/NAME/README.md` are its guide). `design show` prints its version (it also runs on the hosted `papyrus` tool), the figure roles, the fonts, the worked examples and the files of its guide. **When it lists a guide, read it before you draw** with `papyrus figures design show --guide`: it says what each of the site's colors means and how its figures are composed. The rules still win where the two differ. Download it to a folder with `papyrus figures download-design-system ./design-system` (command line only), read its `mapping.json` (canvas sizes, role names), and open the example closest to what you will draw: copy its structure, not its content. `papyrus figures render` (command line only) uses the signed-in site's design system when you give it no `--design-system`; a folder you pass with `--design-system DIR` overrides it.

If the design system answer says the site has none (or you cannot sign in), stop and say: "This site has no design system I can read. I can draw with the neutral unbranded default, or you can point me to one." Then do what the person answers. Record which one you used in the Story's agent note. A site's repository publishes its design system with `papyrus figures publish-design-system` (command line only) at deploy; you do not publish one yourself unless a person asks you to.

## 2. Decide whether to draw

Rules section 1 is the test. Draw only when a figure helps the reader understand something that a sentence or a small table would not. A figure never fixes confusing text: rewrite the text first. Consider a rights-cleared photograph, the site's placeholder image or no picture at all. A reader who skips the figure must lose nothing the text does not already say.

Write the acceptance criteria **before** drawing, in `figure.json`: `audience`, `shows` (what it shows and leaves out), `complements` (what it adds to the text beside it) and `surrounding_text` (the sentences in the Story that carry the same information). If you cannot fill all four, do not draw. Each figure answers one question.

## 3. Choose a form

Choose the form for the relationship being explained, not the nearest template (rules section 2): steps in order, a timeline, layers and walls, a change in amount, a place or moment. Compare alternatives side by side, show parts inside a whole with nested fills, and use arrows only when order or direction matters. Vary forms across neighbouring Stories. Phones are portrait: run flow and time top to bottom.

## 3b. Prefer a figure that needs no translation

A Story can be translated, and a translation shows the original's picture unless someone makes a variant of it (its alt text and caption are translated). So draw, first, a figure that reads the same in every language: numbers, symbols and the shape library's universal glyphs; words moved into the caption or the body; a text-free composition. When words are unavoidable, keep each label to a word or two as its own `<text>` line, with spare room in its shape (another language often needs 30 to 40 percent more). `render` notes `embedded text` when a figure holds words: that is advice, not a problem. Localizing a figure for a language is optional, one command (`papyrus figures variants create FOLDER --story STORY --language LANGUAGE --save --reason "..."` (command line only), or `papyrus figures variants save-revision` (command line only) to attach any picture you made), and never blocks a translation or a publish; the original with a translated alt text and caption is complete.

## 4. Draw

Make a folder, for example `./figures/SLUG/`, with:

- `figure.json`: the criteria above plus `slug`, `kind` (`diagram`, `chart` or `illustration`), `alt`, `caption` (one sentence), `labelled_as` (`none`, `framed`, `forecast`, `invented` or `invented-scene`) and `layout`. Our own figures carry **no credit**: leave `credit` out. Add `credit` only to name a real source for facts the figure shows (`Source: <name>.`); a credit that only says a machine drew it, or that says `Approved by`, is wrong (the checker rejects the second and the renderer drops the first). `approved_by` is optional metadata and never part of the picture or its credit line.
- `figure.svg`: `<title>`, `<desc>`, then the line `<!--primitives-->`; colors only as `{role}` names from the design system's `figure_roles`; type only as `t-<role>` classes; shapes and lines with the meanings in rules sections 3 and 4; one focal mark at most; geometry on a 4px grid; one `<text>` per line, placed by hand.

Stay within the density limits (rules section 9). Try removing each shape, line and label; leave out what the figure survives without. A forecast or an invented example that could pass for data carries its stamp (rules section 10).

## 5. Check and look

On the papyrus tools, `papyrus figures check` checks the text: `figure.svg` in the body and `figure.json` in `--metadata`. Drawing the two pictures needs a browser on a person's machine, so over the tools say so plainly: the person runs the render below and saves the pictures. On the command line:

```sh
papyrus figures render ./figures/SLUG --check-only  # (command line only)
```

Fix every `PROBLEM` and read every `note`. A problem in either theme fails the figure, so a mark that reads in light and vanishes in dark is caught. When it says `ok`, render for real:

```sh
papyrus figures render ./figures/SLUG --out ./pictures  # (command line only)
```

The checker cannot tell whether a figure makes sense. Open **both** pictures and look at them at phone width (343px): can you read every word in each, does it still make sense with the color removed, do the rings and marks avoid the letters, is the point obvious in a few seconds? If not, redraw. Do not publish a figure you have not looked at in both themes.

## 6. Save it into the Story

Before you save, read `papyrus skills show figures --file references/save.md`: our own figures need no approval and carry no credit, and it says how the pictures, the `::image{}` line and the dark file go into the Story.

## What you must not do

- Do not draw a light-only figure, or ship a figure whose dark picture you did not look at.
- Do not use a raw color, a font attribute, a gradient, opacity, an outline or a shape for something its meaning does not cover.
- Do not draw in a design system you made up, or pass another site's design system for this one.
- Do not put a figure in a Story without alt text and a caption. Do not give our own figure a credit, and do not ask for an approval the site did not require.
- Do not claim a figure is checked until `papyrus figures render` (command line only) printed `ok` for the exact source you are saving.
