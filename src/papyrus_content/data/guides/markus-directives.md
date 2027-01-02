# Markus directives

Every block you can write in a Story body or a page, with the attributes that are allowed. Read this before you use a directive you have not used before; a directive or attribute that is not listed here is refused when you save.

A container wraps Markdown: `:::name{attribute="value"}` then the text, then `:::`. A container inside a container needs a longer fence on the outside (`::::` around `:::`). A leaf stands on a line of its own: `::name{attribute="value"}`. A number or true/false may be written bare (`columns=3`). There is no colour, size or class attribute: Markus describes meaning, not looks, and raw HTML is never accepted. Every Markus block also takes an optional `id` (an anchor).

## What a Story body can hold

Markus blocks (the save checks attributes, parents and children, and names the line):

- Notes: `:::callout{kind title}` with `kind` one of note, warning, tip, caution; the short forms `:::note`, `:::warning`, `:::tip`, `:::caution` take `title`.
- `:::pull-quote{attribution source tone align}`: `tone` default, primary or quiet; `align` inline, left or right.
- `:::card-grid{label columns}` holds one or more `:::card{icon title span}` (`:::feature-grid` and `:::feature-card` are the same blocks). `span` is 1 to 6 or full; `columns` is 1 to 6.
- `:::two-up{ratio align}` holds exactly two `:::column` blocks. `ratio` is 1:1, 2:1 or 1:2; `align` is start, center, end or stretch.
- `:::figure{src alt caption credit}`: a plain picture. For a Story use `::image`, which sizes it for the page.
- `:::details{summary open}`, `:::aside{title}`.
- `::metric{value unit label delta}` (a leaf; `value` is required).
- `:::bar-chart{title max unit caption}` whose body starts with a table of two or three columns (label, value, optional note); each value is a number from 0 to `max`.
- `:::conversation{title kind}` holds `:::message{role}` blocks, or `:::message-group{label}` blocks that hold messages, never both.
- `:::diagram{title}` holds `:::node{title tone}` blocks, `:::row` blocks of nodes, and `::link{label back}` leaves between two nodes; prose goes only after the last node, as the caption. `tone` is neutral, human, agent, risk or ok.
- `:::tabs{label}` holds `:::tab{label}`; `:::step-list` holds `:::step`; `:::timeline{label}` holds `:::timeline-event{date time title icon}`. Each needs at least one child.
- `:::editorial-finding{id kind rationale decision group}`: written by the editorial agents; the `id` must be `finding-` and 16 hexadecimal characters.

Papyrus content markup:

- `::image{src alt layout caption credit sizes loading srcDark}`: `src` is required and relative (no `..`, no leading `/`) or http(s). `layout` is inline (default), full, wide, centered, center-small-image, center-full-image, left, right or right-aligned. Give `alt` text. Leave `credit` off a picture that was only generated, and never name who approved a picture in a credit (code `image-credit-approver`).
- `::video{src title credit caption start layout}`: YouTube, Vimeo or Instagram. `title` and `credit` are required; `start` is whole seconds; `layout` is inline or full. The player shows only on a site whose embeds list the provider.
- `[@key]` marks a citation; declare each key in the front matter `citations:` block. `::citations{format}` places the bibliography (`format` is `apa`, the only one); without it the bibliography goes at the end.
- Equations are a ```math fence or a code span with a dollar sign on each side; TeX that cannot be converted shows as source and saves with an `equation-tex` warning.

Wiki and include directives (a save accepts them; the page build checks the attributes):

- `::recent-concepts{limit kind}`, `::concept-list{kind limit}`, `::concept-count{kind}`: live lists of Concepts.
- `::include{kind ...}` with `kind` listing, showcase, form, block, references, threads, spime or story-updated. On an item page only the `knowledge-` blocks, the spime kinds and, on a wiki page, `listing` and `knowledge-concept-index` work; anything else fails the page build.

## What only a site's page files can hold

Page blocks `::band{id tone size eyebrow columns}`, `::column{panel}` (not the Markus `:::column`), `::button{href label size variant}`, `::island{name height summary}` and `::raw` with `::endraw` belong to authored pages in a site's static directory. A Story save refuses them as an unknown directive. A `::button` `href` must be http(s), mailto, site-absolute or a `#fragment`.

## When a save refuses a body

The save names a code and, for Markus, the line. `markus-syntax` is a malformed block; `markus-validation` is an unknown directive, an unknown or missing attribute, a wrong parent or child, or a value outside its list; `image-attrs`, `image-src` and `image-credit-approver` come from `::image` and credits; `video-attrs` from `::video` on a site with embeds on; `citation-key` from a `[@key]` with no entry or an unknown bibliography format; `images-unavailable` when the site has no media store; `too-large` when the body is over the size limit (split the article). Fix the line it names and save again; do not rewrite a directive into something else to get past a check.

The Papyrus repository's docs/markus-content-markup.md (the Directive reference) has an example for each directive.
