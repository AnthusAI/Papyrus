# Figure rules

These rules say how a Papyrus publication draws diagrams, charts and editorial illustrations. They name **roles**, never colors or fonts. Every Papyrus site supplies the values in its own *design system* (the roles mapped to the site's color and type tokens, its font files, its worked examples and, in the native layout, a guide: the brand book and component guidelines); these rules are the same for all of them and name no brand. Sizes are for a 680px canvas unless the design system says otherwise.

The reader is an educated person with no background in the subject, possibly in their 80s, on a phone, in light or dark mode, and possibly colorblind.

## 0. Light and dark are both mandatory

**Every figure ships in a light picture and a dark picture, always.** A figure with only a light picture is unfinished: a reader in dark mode gets a bright slab or nothing. There is no light-only figure and no "dark later".

- Draw once. The source uses color **roles**, never colors, so one `figure.svg` resolves to both themes and the two pictures always share one geometry and one aspect ratio.
- `papyrus figures render` always writes both files, `<slug>.png` (light) and `<slug>.dark.png` (dark), and measures contrast, fit and legibility in each theme. A problem in either theme fails the figure.
- Look at both pictures before you save, not only the light one. A mark that reads in light can vanish in dark.
- Save both into the Story. `stories save-revision` warns when a figure is saved with only a light picture, and a site can refuse it.
- A design system that gives a color token no dark value cannot be used to draw: fix the design system, don't draw light-only.

## Which design system

Draw only with the design system of the site you are working on. Read its roles, canvas sizes, fonts and worked examples before you draw, and its guide when it has one (`papyrus figures design show --guide`): the guide says what each of the site's colors means and how its figures are composed. Where the guide and these rules differ, these rules win. If the site has no design system, say so: either use the neutral unbranded default, naming it as such in your note to the person (`--neutral-default`), or ask. **Never invent a brand**: no made-up colors, fonts or logos for a site that has not given you any.

## 1. Decide whether to draw

Draw only when a figure helps. Write the acceptance criteria first, in `figure.json`:

- `audience`: who it is for.
- `shows`: what it shows and leaves out.
- `complements`: what it adds to the text beside it.
- `surrounding_text`: the text in the article that conveys the same information.

Do not draw if a sentence or a small table would do, or if the text around it can't carry the same information on its own. A figure never fixes confusing text. Rewrite the text first. If you cannot fill in the four fields above, do not draw.

Each figure answers one question. A person confirms each figure before it is published.

Not every Story or Reference needs a diagram. Consider a relevant, rights-cleared photograph, a source image, an editorial illustration or the site's placeholder as well. A photograph used for context must not imply that it depicts a person, place or event it does not show. Record its creator, source and licence.

## 2. Choose a form

| To show | Use | Layout |
| --- | --- | --- |
| Steps in order | Numbered steps | Top to bottom, a numeral beside each step |
| What happened when | Timeline | Top to bottom, one equal row per time unit, empty units left in |
| What stands between things | Layers | Top to bottom, walls as bars across the canvas |
| A change in amount | Line or bar chart | Direct labels, up to three series |
| A place or a moment | Illustration | Flat side view, 16:9 |

Choose a form for the relationship being explained, not the closest available template. For example, compare alternatives side by side or in aligned rows; show parts within a larger whole using nested fills; show overlap, distribution or relative amounts with a suitable chart; or arrange a labeled view around a single subject. Use numbered steps and arrows only when the order or direction matters. Vary forms across neighboring Stories rather than repeating the same sequence layout.

Phones are portrait, so run time and flow **top to bottom**, with labels to the right of the shape they name. Left-to-right chains don't fit labels at this size. Comparisons and other nonsequential forms need not imply a direction or use arrows.

## 3. The shape vocabulary

Shapes and lines have fixed meanings. Don't use them for anything else, and don't add one without changing this table.

| Shape | Means | Primitive |
| --- | --- | --- |
| Rounded tile | A thing, place, step or event | `<rect rx="12">`, `rx="16"` when it holds other tiles |
| Round head on shoulders | A person | `<use href="#person">` |
| Square head on shoulders | A machine or AI agent | `<use href="#machine">` |
| Page with a cut corner | Files or private data | `<use href="#file">` |
| Disc | The outside world, the internet | `<use href="#globe">` |
| Row of identical tiles | Many alike | Repeat the tile |
| Highlighted tile | The one thing to look at | See section 5 |
| Bar with a break | A wall and its gap | `<rect height="16">` either side of a break of at least 64px |
| Ring | Look closely here | `<circle fill="none" stroke-width="6">`; it never crosses a letter |
| Numeral | Order of steps | `t-numeral` |
| Stamp | Not a record of fact | Tile in `{hatch}` with `t-stamp` text; in an illustration, `{inset}` |

| Line | Means |
| --- | --- |
| Solid with arrowhead | This leads to that |
| Solid without arrowhead | These are connected; or a time rail or axis |
| Dashed with arrowhead | Unseen, or not yet real. Always say which in a label or the caption |
| Thick solid, no arrowhead | Fixed: a chart series that does not change |

Connectors are straight and run horizontally or vertically. Only chart series may curve or slant. Draw connectors before the shapes they join, and keep labels off them.

## 4. Lines and containers

- **A figure stands out from the page.** Its outermost fill, `{ground}`, is a frame that differs from the site's page colour (`{page}`): darker by day, lighter by night. The tool refuses a design system whose ground is too close to its page. `{inset}`, the panel inside the frame, may match the page. Never draw a figure straight onto the page colour.
- **Containers separate by fill.** Never outline a tile (the focal mark's `{focal-mark}` outline is the one exception), draw a divider, or use a gridline. Layer `{ground}`, then `{inset}`, then tiles.
- **Contrast is a budget.** Most of a figure sits at middling contrast; only the one thing the reader must take away gets the strongest. No role is pure white or pure black (the tool refuses one), and text is never louder than it needs to be to pass the contrast check.
- **Lines exist only where they carry meaning**: a flow, a time rail, an axis, a wall, a data series, a ring.
- **Minimum weight is 4px** (2px on a phone). Connectors and rails are 6px, chart series 8px, fixed-value series 12px, walls 16px.
- Lines use `{ink}` or `{ink-muted}` at full strength. There's no opacity anywhere.
- Dashes are `stroke-dasharray="22 14"`. A third chart series uses `"1 18"` with `stroke-linecap="round"`.

## 5. The focal mark

The focal mark is a **highlighted tile**: `{focal}` fill (a tint, like a highlighter) with `{on-focal}` for every word on it, plus `data-focal="true"`. It may carry a `{focal-mark}` outline at the connector weight. The path that leads to it may be drawn in `{focal-mark}` at the connector weight. Each figure has **at most one**. If two things seem focal, the figure has no point yet, or it's two figures.

**Never invert a region.** By day every word is darker than the fill under it, by night lighter: no dark tile with light text in a light picture, no light tile with dark text in a dark one. The tool refuses a design system whose `{on-focal}`, `{on-machine}`, `{on-human}` or `{ink}` would invert its fill. A highlight is told apart by its tint and its `{focal-mark}` outline together, so it survives colorblindness; never by hue alone.

In a chart, the focal mark is the label tile of the series the figure is about, and that series is drawn in `{focal-mark}`. In an illustration, it is the single subject in `{focal}`, with `data-focal="true"` on its group.

No other hue is ever added beyond the site's roles. `{brand}` belongs to the publication's own furniture, so it never appears in a diagram or chart.

## 6. Who made what

| Fill | Mark and text | Use when |
| --- | --- | --- |
| `{machine-fill}` | `{machine-mark}`, `{on-machine}` | The thing was made, found or done by a machine: an agent, a model, an automated post |
| `{human-fill}` | `{human-mark}`, `{on-human}` | The thing was chosen or done by people: a person, a decision, an approval |
| `{inset}` or `{ground}` | `{ink}`, `{ink-muted}` | Neither: places, data, the internet, ideas, walls, axes, dates |

- Neutral is the default. Use a tint only when who acted is part of the point.
- Machine and human tints are nearly the same lightness, so **the tint alone says nothing**. Each tinted tile also carries the `#machine` or `#person` glyph, or a word that says who.
- If people and machines share a figure and the labels don't make clear who acted, add a key.
- Illustrations are exempt: their tints are paint, not provenance (section 11).
- A site's design system may define further category roles in the same pattern (a fill, an `on-` text role and a `-mark` role), for example for learned models or for sensitive data. Its guide says what each means. Use one only when its meaning is part of the point, at most two category tints in one figure, and never as the only cue.

## 7. Telling series apart

Never use color to tell things apart. Use these, in this order:

1. **Direct labels** on a tile beside the series. No legend if labels fit.
2. **Line style**: thick solid, then dashed, then dotted.
3. **Pattern** on bars and areas: solid `{ink-muted}`, `url(#hatch-pattern)`, `url(#dots-pattern)`.
4. **Shape** at the end of a line: arrowhead, or a 24px circle or square.

At most three series. A key is a row at the bottom of the canvas with no border; it explains shapes and never adds new information.

## 8. Words and type

Set type only with these classes. Each is a role in the mapping. Sizes scale with canvas width.

| Class | Use | Size | Phone size |
| --- | --- | --- | --- |
| `t-numeral` | Step numbers | 56 | 28 |
| `t-head` | Dates, column heads | 36, uppercase | 18 |
| `t-statement` | Names, one-line steps | 30, heavy | 15 |
| `t-label` | Everything else; the smallest type | 26 | 13 |
| `t-stamp` | Stamps | 26, uppercase, tracked | 13 |

- **Nothing is smaller than 13px on a 343px phone.** There's no exception for ticks, sources or keys. A label that won't fit gets cut or moved, never shrunk.
- A label is about 25 characters, 30 at most. Split longer text over two `<text>` lines, 32px apart.
- Write sentence case, in plain words a lay reader knows. Spell out abbreviations.
- Text sits on one solid fill. Don't let text cross an edge, a line or a pattern.
- A figure carries no title, caption or credit inside it. These go in the `::image{}` line. The exception is a stamp.
- No italics, no serif, no monospace, no vertical text.

### Pictures that need no translation

A Story may be translated into other languages. The translation's alt text and caption are translated; the picture is not unless someone makes a variant of it, so a reader of the Spanish page sees the picture's own words in English. That is acceptable, and often right, but a picture that reads the same in every language is better. Draw for that first:

- **Prefer marks to words**: numbers, symbols, the shape library's glyphs and universal icons, position, size and order. Numerals and units are the same everywhere; a figure that is mostly marks needs no translation.
- **Move the words out of the picture**: put what a label would say in the caption or the body (the caption can name the marks: "The hazard on the left; each safeguard is a numbered wall"). The caption and the alt text are translated with the Story.
- **A text-free composition** (an illustration, a pattern, a shape arrangement) needs nothing from anyone.
- **When words are unavoidable, keep them few and separable**: a word or two per label (the 25-character limit is a ceiling, not a target), one `<text>` per label, never a sentence, never text baked into a raster layer or drawn as paths. Leave room: the same label is often 30 to 40 percent longer in another language, so a shape that holds a label should have spare width, and a label that would need two lines in a longer language should have the room for them.
- `papyrus figures render` says `embedded text` in a note when a figure holds words. The note is advice, not a problem; it never fails the figure.
- **Localizing is optional**: a translation with no variant shows the original, complete with translated alt text and caption. Make a variant (`papyrus figures variants create`) only when the words matter to the reader and the picture is worth the extra check; never hold a translation or a publish for it.

## 9. Density

| Limit | Value |
| --- | --- |
| Questions answered | 1 |
| Named things (repeated tiles count once) | 9 |
| Labels | 14 |
| Connectors | 6 |
| Focal marks | 1 |
| Chart series | 3 |
| Bars | 6 |
| Steps | 4 |
| Height of a 680px figure | 1100px, one phone screen |

**Split into two figures** when any limit is passed, when a reader must scroll to see all of it, or when the caption needs "and" to say what it shows. Splitting beats shrinking. Before finishing, try removing each shape, line and label. If the figure still works, leave it out.

## 10. Forecasts and invented scenarios

A forecast or invented scenario must never look like data.

- Set `labelled_as` to one of:
  - `forecast`: carries the stamp `FORECAST, NOT DATA`.
  - `invented`: an invented example that could be mistaken for data (numbers, a map, a chart). Carries the stamp `INVENTED EXAMPLE`.
  - `invented-scene`: carries the stamp `INVENTED SCENE`.
  - `framed`: an invented step-by-step or illustration that sits inside a story already marked as imagined, with no numbers and nothing that reads as a measurement. It carries no stamp. The story's own note title (for example "an imagined scenario") and its plain caption say so. A figure that shows data is never `framed`.
  - `none`: the figure is real or general and is not invented.

  A stamp is put first, at the top-left.
- A forecast chart sits on `url(#hatch-pattern)` and has **no numbers, tick marks, gridlines, units or data points**. Its axes are words, such as "Today" and "Five years out". Whatever is projected is dashed.
- The caption and alt text say the same thing in words.
- Only real measurements get numbers, and they name a source in the credit.

## 11. Illustrations

An illustration is for a place or a moment, not an explanation. It shares its language with the site's placeholder art when it has any: flat shapes, large discs, generous corners.

- **Canvas**: 960×540 (16:9), full bleed, no rounded ground.
- **View**: flat side elevation. No perspective, no ground shadow, no gradient, no texture, no outlines.
- **Shapes**: rectangles with corners of at least 12px, discs and simple curves. People are silhouettes with no faces; use the person glyph's proportions.
- **One large disc** cropped by the canvas edge, when the composition has room for one.
- **Palette**: `{ground}`, `{inset}`, `{machine-fill}`, `{human-fill}`, `{brand}`, and `{focal}` with `{on-focal}` and `{focal-mark}` on the subject only. No more than six. Here the fills are paint and say nothing about provenance. Don't put machine or human glyphs in an illustration.
- **Subject**: exactly one in `{focal}`, in the lower third.
- **Words**: only what a real sign would say, in `t-head`, plus the stamp if invented.
- It never depicts a real person, a real place or a real brand. No generated imagery unless an editor asks for it.

## 12. Alt text, credit and caption

- `alt`: what it shows, then why it's there. Say what the reader would get from looking, including which element is focal and any stamp. Don't narrate geometry.
- `caption`: one sentence.
- `credit`: none. A figure we drew carries no credit, and nothing in it says a machine drew it or a person approved it. Name a real source only for facts the figure shows (`Source: <name>.`) or `Illustrative; no data.` for a forecast. Third-party pictures are credited elsewhere, always.
- `approved_by`: optional metadata, only for a site that records approvals. Never part of the picture or its credit line.
- `<title>` and `<desc>` in the SVG source hold the short name and one sentence.

## 13. Output

- **Format**: PNG at twice the canvas size, exported from Chromium with the fonts embedded in the page. Text is pixels, so nothing depends on a web font at display time.
- **Two files, both mandatory (section 0)**: `<slug>.png` (light) and `<slug>.dark.png` (dark), from one source, so the shapes and ratio always match.
- Figures are static.
- Outside a figure's rounded ground, corners are transparent.
- Don't use GIF or SVG. An `<img>` SVG can't reach a web font, and mail and feed readers often refuse SVG.

## 14. Before you hand it over

1. The acceptance criteria were written first and the figure meets them.
2. `surrounding_text` holds the same information as the picture.
3. The tool reports `ok` with no problems, in light and in dark. Read its notes.
4. View both pictures, light and dark, at 343px wide. Can you read every word in each? Do they make sense with color removed?
5. One focal mark or none, highlighted and never inverted. Does the frame stand out from the page in both pictures? Could the words be marks, or move into the caption? If words stay, are they few, short and separate `<text>` lines (a variant for another language is then one command)?
6. Forecast, or invented and could pass for data? Stamped. Invented but framed by the story, with no data on it? Labelled `framed`, and the story's note and caption say so.
7. Save it. No person's approval is needed unless the site opted in to recording one.
