# Markus content markup: responsive images and inline citations

Two capabilities that the Markus renderer (`src/papyrus_content/markus_renderer/`)
gained so a real blog can be published through it: **build-time responsive
images** and **inline citations with an end-of-article bibliography**.

This document is the **authoring contract**. Reader-site build scripts and
content codemods are written against the syntax specified here; if the syntax
changes, this file changes first.

- Module: `src/papyrus_content/markus_renderer/{images,citations,content_markup}.py`
- Tests: `procedures/newsroom/tests/test_markus_content_markup.py`
- First client: the Anth.us port (`publications/anth_us/`), ported from
  `BlogImage` (234 uses), `Citation` (201 uses) and `CitationsList` (25 uses)
  in `AnthusAI/anthus-site-content`.

The complete list of directives is the [Directive reference](#directive-reference) below.

## TL;DR for a codemod

| Gatsby MDX | Papyrus Markdown |
| --- | --- |
| `<BlogImage images={…} name="chart.png" className="full" alt="A chart" />` | `::image{src="images/chart.png" layout="full" alt="A chart"}` |
| `<Citation data={{type: "webpage", title: "…", URL: "…"}} />` | front-matter `citations:` entry + `[@key]` at the point of use |

`<Citation>` and `<CitationsList>` are **not** a Papyrus body syntax, on any site, Anth.us included: a Story saved or published with one is refused (each one is named, with the line it is on), and a static build stops on one. `papyrus stories citations convert STORY` does the hoist for a saved Story (dry run by default, `--apply` saves the next version); its rules are under "Converting a `<Citation>` component" below.
| `<CitationsList citationFormat="apa" />` | `::citations{format="apa"}` |

## Directive reference

Every directive Papyrus accepts, one `###` heading each, in four groups. `papyrus guide markus-directives` is the short version an agent reads; this is the full contract.
`features_backend/site/markus-directive-reference.feature` and `src/papyrus_content/markus_directive_reference_test.py` fail when the renderer accepts a directive this section does not describe, or when a section leaves out one of its attributes.

**Syntax.** A container wraps Markdown and is written `:::name{attributes}` ... `:::`. A container inside a container uses a longer fence on the outside (`::::` around `:::`). A leaf stands on a line of its own: `::name{attributes}`.
Attribute values are `key="value"`; a number or `true`/`false` may be bare (`columns=3`). An unknown directive or attribute is refused when the Story is saved (error code `markus-validation`), and the message names it and lists the ones that exist.
Markus encodes meaning, not looks: there is no attribute for a colour, a pixel or a class. Raw HTML is never allowed.

**Where each group works.**

| Group | Where it works | When it is checked |
| --- | --- | --- |
| Markus blocks (`callout` to `editorial-finding`) | Story bodies and authored pages | Save (`stories save-revision`, `save-revision-from-files`): `markus-validation` with the line number |
| Papyrus content markup (`image`, `video`, `citations`, `[@key]`) | Story bodies and authored pages | Save: `image-attrs`, `image-src`, `video-attrs`, `citation-key`, and the site's settings |
| Wiki and include directives (`recent-concepts`, `concept-list`, `concept-count`, `include`) | Wiki pages, authored pages and, for the knowledge blocks and spime includes, any item page | Save accepts the line; the include's own attributes are checked when the page is projected or the publish check runs |
| Page blocks (`band`, `column` page form, `button`, `island`, `raw` and `endraw`) | Authored pages in a site's static directory only | Projection. A Story save refuses them: Markus does not know them |

### Markus blocks

These come from Markus (`markusmd`, the registry in `papyrus_registry()`). Each is checked for its attributes, its parents and its children.

### `:::callout`

A boxed note. The short forms `:::note`, `:::warning`, `:::tip` and `:::caution` are the same block with `kind` fixed, and they are listed here as their own headings below.

```markdown
:::callout{kind="warning" title="Check the date"}
The filing was amended on 4 March.
:::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `kind` | no | `note` (default), `warning`, `tip` or `caution`. |
| `title` | no | The heading of the box. Defaults to the kind's name, capitalised. |
| `id` | no | An anchor for linking to the block. Every Markus block takes `id`. |

Readers see an `<aside class="markus-callout markus-callout--KIND" role="note">` with the title and the body. Checker: a `kind` outside the four is `markus-validation`.

### `:::note`

`:::callout` with `kind="note"`. Takes `title` and `id`.

```markdown
:::note{title="Aside"}
A plain note.
:::
```

### `:::warning`

`:::callout` with `kind="warning"`. Takes `title` and `id`.

```markdown
:::warning{title="Before you publish"}
Check the figures against the filing.
:::
```

### `:::tip`

`:::callout` with `kind="tip"`. Takes `title` and `id`.

```markdown
:::tip{title="Shortcut"}
Save first, then preview.
:::
```

### `:::caution`

`:::callout` with `kind="caution"`. Takes `title` and `id`.

```markdown
:::caution{title="Irreversible"}
A deleted Story cannot be brought back.
:::
```

### `:::pull-quote`

A quotation set apart from the text. The body is the quotation.

```markdown
:::pull-quote{attribution="Ada Example" source="Interview" tone="primary" align="right"}
The model was wrong, and said so.
:::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `attribution` | no | Who said it. |
| `source` | no | Where it was said; shown as a citation after the attribution. |
| `tone` | no | `default`, `primary` or `quiet`. |
| `align` | no | `inline` (default), `left` or `right`: whether it floats beside the text. |
| `id` | no | Anchor. |

Readers see a `<figure class="markus-pull-quote">` with a `<blockquote>` and a caption line. A `tone` or `align` outside the list is refused.

### `:::card`

One card of a card grid (the alias `:::feature-card` is the same block). It may also stand alone.

```markdown
:::card{icon="bolt" title="Fast" span=2}
Results in seconds.
:::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `title` | no | The card's heading. |
| `icon` | no | A short word from the built-in marks (`bolt`, `lock`, `gauge`, `eye`, `brain`, `quote`, `grid`, `scale`, `book`); any other text is shown as it is. |
| `span` | no | How many columns the card takes in its grid: a whole number from 1 to 6, or `full`. Any other value is refused. |
| `id` | no | Anchor. |

### `:::feature-card`

The same block as `:::card`, with the same attributes.

```markdown
:::feature-card{title="Cheap"}
Pennies a run.
:::
```

### `:::card-grid`

A responsive grid of cards (the alias `:::feature-grid` is the same block). Its only children are cards, and it needs at least one.

```markdown
::::card-grid{label="Three findings" columns=3}
:::card{title="Fast"}
Results in seconds.
:::
:::card{title="Cheap"}
Pennies a run.
:::
::::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `label` | no | The grid's accessible name; defaults to "Related items". |
| `columns` | no | A whole number from 1 to 6. |
| `id` | no | Anchor. |

Checker: free Markdown or any block other than `card` inside it is refused ("may only contain card blocks"); an empty grid is refused ("requires at least one card child").

### `:::feature-grid`

The same block as `:::card-grid`, with the same attributes and rules.

```markdown
::::feature-grid{columns=2}
:::feature-card{title="One"}
First.
:::
::::
```

### `:::two-up`

Two columns side by side; they stack on a narrow screen. It holds exactly two `:::column` blocks.

```markdown
::::two-up{ratio="2:1" align="center"}
:::column
Left text.
:::
:::column
Right text.
:::
::::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `ratio` | no | `1:1` (default), `2:1` or `1:2`. |
| `align` | no | `start` (default), `center`, `end` or `stretch`: vertical alignment of the columns. |
| `id` | no | Anchor. |

Checker: "requires exactly two column children, found N".

### `:::column`

One column of a `:::two-up`. Takes only `id`. Do not confuse it with the page block `::column` (a leaf line inside a `::band`, described below): three colons wrap Markdown, two colons start a page-block column.

```markdown
::::two-up
:::column
Text in the first column.
:::
:::column
Text in the second.
:::
::::
```

### `:::figure`

A picture with a caption, written as a container. It is the Markus form: it has no `layout`, no dark picture and no responsive sizes. For those use `::image` (below), which is what a Story should use.

```markdown
:::figure{src="images/chart.png" alt="Bar chart of costs" credit="Example Lab" caption="Costs fell."}
:::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `src` | no | The picture's path or address. A site with images on gives it responsive sources. |
| `alt` | no | Alternative text; empty by default, so give one. |
| `caption` | no | The caption. |
| `credit` | no | Who made it, shown after the caption. |
| `id` | no | Anchor. |

Text inside the block is placed after the picture.

### `:::details`

A section the reader opens. The body is the hidden content.

```markdown
:::details{summary="Method" open=true}
How we counted.
:::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `summary` | no | The visible label; "Details" by default. |
| `open` | no | `true` shows it open to begin with; `false` is the default. |
| `id` | no | Anchor. |

### `:::aside`

A sidebar: related background that is not part of the main argument.

```markdown
:::aside{title="Background"}
Context for the curious.
:::
```

Takes `title` (a heading, optional) and `id`.

### `::metric`

A single number with a label. A leaf: nothing goes inside it.

```markdown
::metric{value="42" unit="%" label="Share of runs" delta="+3"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `value` | yes | The figure, as text. |
| `unit` | no | Shown beside the value. |
| `label` | no | What it measures; defaults to "Metric". |
| `delta` | no | A change. A leading `+` shows it as up, a leading `-` as down, anything else as flat. |
| `id` | no | Anchor. |

Checker: a missing `value` is refused; the block cannot wrap content ("is a leaf").

### `:::bar-chart`

Horizontal bars drawn from a table. The body must start with a Markdown table of two or three columns (label, value, optional note); text after the table is the caption.

```markdown
:::bar-chart{title="Pass rate" unit="%" max=100 caption="Higher is better."}
| Model | Score | Note |
| --- | --- | --- |
| A | 71% | baseline |
| B | 88% | new |
:::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `title` | no | The table's caption. |
| `max` | no | The value that fills a full bar; a number above 0, default 100. |
| `unit` | no | A suffix stripped from each value before it is read; `%` by default. |
| `caption` | no | A caption, used when there is no text after the table. |
| `id` | no | Anchor. |

Checker, in plain words: the block must start with its table; the table needs 2 or 3 columns and at least one data row; each value must be a number between 0 and `max` once the unit is removed. The error names the row.

### `:::conversation`

A chat transcript. The body is `:::message` blocks, or `:::message-group` blocks that hold messages; never both.

```markdown
::::conversation{title="A short exchange" kind="request"}
:::message{role="User"}
What changed?
:::
:::message{role="Assistant"}
The price.
:::
::::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `title` | no | A heading for the transcript. |
| `kind` | no | `request` or `response`, for a transcript that shows one side of an exchange. |
| `id` | no | Anchor. |

Checker: it needs at least one message, and a conversation that mixes bare messages with groups is refused.

### `:::message-group`

A labelled run of messages inside a conversation (a round, a turn). It must sit inside a `:::conversation` and hold at least one message.

```markdown
::::conversation
:::::message-group{label="Round 1"}
::::message{role="User"}
Hello.
::::
:::::
::::
```

Takes `label` (required) and `id`.

### `:::message`

One message. It must sit inside a `:::conversation` or a `:::message-group`. `role` (required) is the speaker's name and also becomes a class (`User`, `Assistant`, `System` or any word). The body is the text. Takes `id`.

```markdown
::::conversation
:::message{role="Assistant"}
Done.
:::
::::
```

### `:::diagram`

A top-to-bottom flow of nodes joined by arrows. Children are `:::node`, `:::row` and the leaf `::link`; it needs at least one node or row.

```markdown
::::diagram{title="Review flow"}
:::node{title="Draft" tone="agent"}
An agent writes.
:::
::link{label="submit"}
:::node{title="Review" tone="human"}
A person reads.
:::
Caption goes after the last node.
::::
```

Takes `title` and `id`. Checker: prose is allowed only after the last node or row, as the caption; a link must sit between two nodes (or rows), never first, last or beside another link.

### `:::row`

Nodes side by side inside a diagram. It must sit inside a `:::diagram` and hold at least one `:::node`. Takes `id`.

```markdown
:::::diagram
::::row
:::node{title="A"}
:::
:::node{title="B"}
:::
::::
:::::
```

### `:::node`

One box of a diagram; the body is its text. It sits inside a `:::diagram` or a `:::row`.

| Attribute | Required | Meaning |
| --- | --- | --- |
| `title` | yes | The box's heading. |
| `tone` | no | `neutral` (default), `human`, `agent`, `risk` or `ok`: who acts, or how it stands. |
| `id` | no | Anchor. |

```markdown
::::diagram
:::node{title="Check" tone="ok"}
Passed.
:::
::::
```

### `::link`

The arrow between two nodes of a diagram. A leaf, only inside a `:::diagram`.

```markdown
::::diagram
:::node{title="One"}
:::
::link{label="then" back="retry on failure"}
:::node{title="Two"}
:::
::::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `label` | no | Text on the forward arrow. |
| `back` | no | Text of an arrow that feeds back up (a loop). |
| `id` | no | Anchor. |

### `:::tabs`

Switchable panels. Its children are `:::tab` blocks, at least one; the first is shown at the start.

```markdown
::::tabs{label="Install"}
:::tab{label="pip"}
`pip install x`
:::
:::tab{label="npm"}
`npm i x`
:::
::::
```

Takes `label` (the tab strip's accessible name) and `id`. Checker: free Markdown or another block directly inside `:::tabs` is refused.

### `:::tab`

One panel of `:::tabs`. `label` (required) is the button's text. Takes `id`.

```markdown
::::tabs
:::tab{label="First"}
Body.
:::
::::
```

### `:::step-list`

A numbered procedure. Its children are `:::step` blocks, at least one.

```markdown
::::step-list
:::step
Open the console.
:::
:::step
Press save.
:::
::::
```

Takes `id`.

### `:::step`

One step; the body is its text. Takes `id`.

```markdown
::::step-list
:::step
Do the thing.
:::
::::
```

### `:::timeline`

Events in order. Its children are `:::timeline-event` blocks, at least one.

```markdown
::::timeline{label="2026"}
:::timeline-event{date="2026-03-04" time="09:00" title="Filing amended" icon="book"}
The amendment landed.
:::
::::
```

Takes `label` and `id`.

### `:::timeline-event`

One event of a timeline; the body is its text.

| Attribute | Required | Meaning |
| --- | --- | --- |
| `date` | no | Shown as text and kept as `data-date`. Use `2026-03-04`. |
| `time` | no | Shown after the date. |
| `title` | no | The event's heading. |
| `icon` | no | A built-in mark (as for `card`) or any short text. |
| `id` | no | Anchor. |

```markdown
::::timeline
:::timeline-event{date="2026-03-04" title="Filed"}
Text.
:::
::::
```

### `:::editorial-finding`

A note the editorial agents leave in a draft: one finding with its kind, reason and decision. It is machine-written review markup; a person writing a Story does not use it.

```markdown
:::editorial-finding{id="finding-0123456789abcdef" kind="unsupported-claim" rationale="No source" decision="rewrite" group="claims"}
The sentence under review.
:::
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `id` | yes | `finding-` followed by 16 lowercase hexadecimal characters. It is the block's anchor. |
| `kind` | yes | A non-empty word naming the problem. |
| `rationale` | no | Why it was raised. |
| `decision` | no | `skip`, `rewrite`, `delete`, `keep` or `add`. |
| `group` | no | A label that groups findings. |

Checker: an `id` not shaped `finding-` plus 16 hex digits is refused.

### Papyrus content markup

These are lowered by Papyrus before Markus runs, so Markus never sees them (`markus_renderer/content_markup.py`). The full contracts are in the sections below; this is what to know to write them.

### `::image`

A responsive picture on a line of its own. Full contract, layouts and the dark-mode pair: [Images](#images).

```markdown
::image{src="images/price-of-fixed-capability.png" layout="full" alt="Log-scale chart of the cost to reach a fixed benchmark score." caption="Cost fell a hundredfold." credit="Example Lab"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `src` | yes | A path relative to the site's content (never absolute, never containing `..`), or an `http(s)` address. |
| `alt` | no | Alternative text; use `alt=""` for decoration. |
| `layout` | no | `inline` (default), `full`, `wide`, `centered`, `center-small-image`, `center-full-image`, `left`, `right` or `right-aligned`. |
| `caption` | no | Becomes the figure's caption. |
| `credit` | no | Appended to the caption. A credit that only says a machine made the picture is dropped; one that names who approved the picture is refused. |
| `sizes` | no | Replaces the layout's `sizes` for this picture. |
| `loading` | no | `lazy` (default) or `eager`. |
| `srcDark` | no | The dark-mode picture; `none` turns off pairing by name. |

Readers see a `<figure>` with a `<picture>` of AVIF/WebP/original sources at several widths, the intrinsic size, and the caption. Checker: an attribute outside the list is `image-attrs`; a missing `src` is `image-attrs`; a `src` that is absolute, has a scheme other than `http(s)`, or climbs out with `..` is `image-src`; an `Approved by NAME` credit is `image-credit-approver`; a site that turned images off (`projection.json` `"images": false`) refuses it, as does a site with no media store (`images-unavailable`). An unknown `layout` or a missing picture file is found when the page is projected, not at save.

### `::video`

A playable video from a registered provider, on a line of its own. Full contract: [Videos](#videos).

```markdown
::video{src="https://youtu.be/UytYrhYLOKI" title="Aircraft sound localisation demonstration" credit="Example Channel" caption="Two microphones, one jet." start="90"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `src` | yes | A YouTube, Vimeo or Instagram address. |
| `title` | yes | The player's accessible name. |
| `credit` | yes | Who made the video; linked to the video. |
| `caption` | no | Text above the credit line. |
| `start` | no | Whole seconds to start from; refused for Instagram. |
| `layout` | no | `inline` (default) or `full`. |
| `poster` | no | Accepted and ignored. |

Readers see the provider's own player when the site lists the provider in `embeds.providers`; with the provider unlisted the line is a plain linked credit; with no providers listed Papyrus leaves the line alone. Checker: on a site whose embeds are on, a missing `title` or `credit`, an unsupported address, a bad `start` or an unknown attribute is `video-attrs`. On a site with embeds off, only the line's attributes `src`, `title`, `poster`, `credit`, `caption` and `start` are accepted, and `layout` is refused as `markus-validation` ("Unknown attribute 'layout'"); `title` and `credit` are then not required.

### `::citations`

The bibliography of the sources cited with `[@key]`. Full contract: [Citations](#citations).

```markdown
::citations{format="apa"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `format` | no | The bibliography style; `apa` is the only one built in and the default. |

Write `[@key]` (or `[@one; @two]`) in a sentence and declare each key in the front matter `citations:` block as CSL-JSON. Without a `::citations` line a bibliography is added at the end of the article. Checker: an attribute other than `format` is `image-attrs`; an unknown format or a `[@key]` with no entry in `citations:` is `citation-key`; a site with citations off refuses both. `[@key]` is not a directive and has no heading of its own: it is the marker this block lists.

### Wiki and include directives

### `::recent-concepts`

A list of the Concepts most recently linked to the site's stories. A leaf.

```markdown
::recent-concepts{limit=5 kind="company"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `limit` | no | A whole number; 10 by default. |
| `kind` | no | Only Concepts of this kind. |
| `id` | no | Anchor. |

Readers see a list of Concept chips with their story counts. The CMS wiki view fills it live; a static build fills it from the knowledge snapshot (`index.json`) and, when the snapshot is absent, leaves an empty placeholder.

### `::concept-list`

The Concepts by name. A leaf. Takes `kind` (only that kind), `limit` (a whole number, no limit by default) and `id`.

```markdown
::concept-list{kind="company" limit=20}
```

### `::concept-count`

The number of accepted Concepts, as a number inside a sentence-sized `<span>`. A leaf. Takes `kind` (count only that kind) and `id`.

```markdown
::concept-count{kind="company"}
```

Write it on a line of its own; a leaf cannot sit inside a sentence.

### `::include`

Generated markup placed in a page: a listing of Stories, the logo wall, a form, a block of the site's own, a list of References or conversations, the knowledge blocks, or the update history of a Story. A leaf; `kind` chooses what it is. Save accepts any `::include`; the attributes are checked when the page is projected or the publish check runs, and a refusal names the page and the attribute.

```markdown
::include{kind="listing" sections="articles" types="article" count="6" card="article"}
```

Where each kind works: every kind on an authored page; on an item page, the `knowledge-*` blocks and the spime kinds (`spime`, `story-updated`) anywhere, and on a wiki page also `listing` and `knowledge-concept-index` (wiki pages only). Anywhere else the build fails with "::include is not available here". The Markdown copy of a page drops an include except `references`, `threads` and the `knowledge-` blocks, which stay as written.

| `kind` | What readers see | Attributes |
| --- | --- | --- |
| `listing` | The Stories a selection picks, as cards in a grid (or a bare list, or your own wrapper tag) | see below |
| `top` | The head of an index page: the best Story as a large lead, a side column of the site's own blocks and a panel of the latest posts ([the front layout](standard-site.md#the-front-layout-ryan-2026-12-21)) | `type` (required), `section`, `by`, `tags`, `notTags`, `fallback`, `bucket`, `heading`, `more`, `moreLabel`, `side`, `depends`, `posts`, `postsCount`, `postsHeading`, `postsMore`, `postsMoreLabel` |
| `showcase` | The logo wall of the `showcase` settings | none |
| `form` | A form from `projection.json` `forms` | `id` (required, a defined form) |
| `block` | The markup the site's `block` hook returns for `name`; `knowledge-*` names are drawn by Papyrus | `name` (required), `depends`, and whatever the block takes |
| `references` | A grid of Reference cards from the home-page snapshot | `select` (required: `recent`, `confident` or `recommended`), `count`, `section`, `notSection`, `card` (`tile` or `row`), `heading`, `more`, `empty`, `bucket` (`day` or `week`), `medium` (`video`), `notMedium`, `minStars` (`2` to `5`), `paged`, `id`, `image` (`none` or `any`), `counts`, `explainer`, `explainerKicker`, `explainerBody`, `prominence`, `lead`, `feature` |
| `threads` | The most recently active conversations | `select` (required: `recent`), `count`, `layout` (`list` or `grid`), `heading`, `empty`, `section` |
| `spime` | A Story's public version history | `mode` (`summary` or `detailed`), `expanded` (`true` or `false`) |
| `story-updated` | The "Updated" line of a Story | none |

`references` and `threads` need `homePage` in `projection.json`; `paged="true"` needs `homePage.references.paging`.

The `listing` attributes: `collection` (borrows a configured collection's selection and sort), `sections`, `tags`, `allTags`, `notTags`, `types`, `notTypes`, `type` and `section` (short forms of `types` and `sections`), `sort` (`date`, `order` or `title`), `ties` (`slug-desc` or `slug-asc`), `bucket` (`day`, `week` or none), `count`, `skip`, `card`, `layout` (`grid`, `bare`, or `front` for [the front layout](standard-site.md#the-front-layout-ryan-2026-12-21), which needs `prominence`), `by` (`field:<name>`: read a Story's section from that front matter field), `tag` (`ul`, `ol`, `div` or `section`, only with `layout="bare"`), `class` (needs `tag`), `per`, `fallback`, `unique`, `counts`, `heading`, `more`, `prominence` (`home`, `group`, `sectionFront`, `listing` or `none`), `lead`, `feature`, `streamRows` and `briefs`. `sections="3" per="2"` (a number) makes one group per section and then takes `per`, not `count` or `skip`.

The knowledge blocks (`kind="block"`, `name` starts `knowledge-`) and their attributes: `knowledge-trending-strip` (`limit`, `definition`, `empty`), `knowledge-trending-list` (`limit`, `entityKind`, `filter`, `definition`, `empty`), `knowledge-clusters` (`limit`, `terms`, `empty`), `knowledge-concept-of-the-week` (`empty`), `knowledge-topic-count` (`count` is `beats` or `entities`, `href`, `label`), `knowledge-beat` (`key` and `part` are required, `part` is `trend`, `entities` or `clusters`; `limit`, `empty`), `knowledge-entity` (`key` and `part` are required, `part` is `trend`, `neighbourhood`, `related` or `provenance`; `annotate`, `annotateLabel`), `knowledge-concept-index` (`key`, wiki pages only) and `knowledge-score` (`value` required; `n`, `threshold`, `label`).

Checker, by what a refusal says: `kind` must be one of `listing`, `top`, `showcase`, `form`, `block`, `references`, `threads`; an unknown attribute for the kind; `count`, `skip` and the other counts must be whole numbers; `collection` and `form` must name something `projection.json` defines; a `listing` takes `type` or `types`, not both, and `section` or `sections`, not both; prominence options need `prominence`, and prominence draws its own rows so it takes the default grid. More: [standard site](standard-site.md), [home page groups](home-page-groups.md), [knowledge components](knowledge-components.md).

### Page blocks

Line-level directives for authored pages (`projection/standard/blocks.py`), handled before Markus runs. Each sits alone on its line. A Story save refuses them (`markus-validation`, "Unknown directive"), so they belong in the page files of a site's static directory, and in generated pages. A page that uses `::band` must start with one (a wiki page is the exception).

### `::band`

Starts a full-width section. Everything after it, up to the next `::band`, is its content.

```markdown
::band{id="intro" tone="muted" size="hero" eyebrow="New" columns="2"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `id` | no | An anchor on the section. |
| `tone` | no | `background` (default), `card` or `muted`. |
| `size` | no | `standard` (default), `hero` or `bare` (no wrapper at all). |
| `eyebrow` | no | A small line above the content. |
| `columns` | no | A layout hint kept as `data-layout`. |

Checker: an unknown attribute, or a `tone` or `size` outside the list, fails the projection and names the page. Content before the first `::band` fails ("content before the first ::band").

### `::column`

Starts the next column of the current band. A line on its own; inside a `:::` container the same word is plain text. Do not confuse it with the Markus container `:::column`, which belongs to `:::two-up`.

```markdown
::column{panel="card"}
```

Takes `panel` (`card` draws the column as a card). Needs a `::band` before it; any other attribute fails the projection.

### `::button`

A call-to-action link. Consecutive `::button` lines share one row.

```markdown
::button{href="/subscribe" label="Subscribe" size="lg" variant="secondary"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `href` | yes | An `http(s)`, `mailto:`, site-absolute (`/path`) or `#fragment` address. Nothing else (no `javascript:`). |
| `label` | yes | The button's text. |
| `size` | no | `default` or `lg`. |
| `variant` | no | `default` or `secondary`. |

Checker: a missing `label`, or an `href` outside those shapes, fails the projection. It also works inside a Markus container (a card, a column).

### `::island`

A mount point for the site's own script, with optional server-rendered content. Inside a container it works too.

```markdown
::island{name="Chart" height="24rem" summary="A chart of monthly signups." series="signups"}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `name` | yes | The component's name: letters, digits, `.`, `_` and `-`, starting with a letter. |
| `height` | no | A number with `px`, `rem`, `em`, `vh` or `%`; reserves space so the page does not jump. |
| `summary` | no | Plain text shown until the script mounts, and in the Markdown copy, for readers without JavaScript and for agents. |
| anything else | no | Passed to the component as JSON props. |

Checker: a `name` that is empty or has other characters, or a `height` in another form, fails the projection. Give every island a `summary`.

### `::raw` and `::endraw`

`::raw` opens a region that runs to `::endraw`; the lines between are placed exactly as written, with no Markdown and no directives. Trusted authored pages in the site's static directory only. Takes no attributes.

```markdown
::raw
<div class="x">Hand-written markup</div>
::endraw
```

Checker: in an item written in the CMS it fails ("only allowed in a page file of the site's static directory"); an unclosed `::raw` fails ("without a closing ::endraw"). The Markdown copy leaves the region out.

## File names and URL slugs

Any `*.md` in `articles/` (or another section directory) is a page. Its URL
slug is derived from the file name by `markus_renderer.build.slugify`:
ASCII-fold, lowercase, every run of non-alphanumerics (spaces, underscores,
punctuation) becomes a single hyphen, leading/trailing hyphens stripped. So
`Paytronix.md` is served at `articles/paytronix.html` and `Call Criteria.md`
at `articles/call-criteria.html`; an already-lowercase name is unchanged.
Names starting with `_` or `.` are not pages. The build fails if two files
derive the same slug (both are named) or a name leaves no slug at all.

## On by default for a site, opt-in for the library

A Papyrus **site** (a `projection.json`, or none) has both capabilities without declaring them. Set `"images": false` or
`"citations": false` to turn one off; declare `"images"` as an object (`widths`, `formats`, `layouts`, ...) to configure the
pipeline. Without a declaration the pipeline's own defaults apply, `::image` is rendered from the renditions made when the
picture is uploaded, and plain Markdown images are left as written (declaring `images` as an object also upgrades them). A
site with no media bucket cannot show a picture: `::image` is refused at save, with that reason.

Save and publish read the same site settings: a body the page cannot be made from (`::image` on a site that turned images off,
a citation key that does not exist, a picture whose renditions were never made) is refused when it is saved or published,
before any published data is written. See `docs/standard-site.md`, "Images and citations".

The rest of this section is the library call, `build_markus_site`, where both are opt-in.

```python
from papyrus_content.markus_renderer import (
    CitationRendering, ImagePipeline, build_markus_site,
)

build_markus_site(
    content_dir=pod / "content",
    out_dir=pod / "dist",
    images=ImagePipeline(),          # responsive images + ::image{}
    citations=CitationRendering(),   # [@key] + ::citations{}
)
```

With `images=None` and `citations=None` — the defaults — `build_markus_site`
does not inspect or rewrite a single fragment. That is a hard requirement, not
a nicety: Pilobol.us builds against this module in production and must keep
getting byte-identical output. `BuildIntegrationTests.test_default_build_is_untouched_by_the_new_capabilities`
pins it.

Consequence worth knowing: `::image{}` is **Papyrus** markup, not Markus
markup. If content uses it and the build script forgot `images=…`, Markus sees
an unregistered directive and fails with
`Unknown directive 'image'`. That is deliberate — a loud failure beats
silently dropping every image.

## Why this syntax

The honest constraint. Markus owns the Markdown vocabulary and validates it
strictly:

- directive attribute schemas are pydantic models with `extra="forbid"`, so
  `:::figure{…}` physically cannot carry a `layout` or a `sizes` hint;
- an unregistered directive name is a hard validation error;
- `convert_fragment` shells out to the **pinned `markus` CLI** (0.7.0), which
  is also the security boundary — the build never passes `--allow-html`, so
  authors can never introduce raw HTML. Registering a directive in-process
  would mean giving that up.

Three options were on the table.

1. **Attribute suffixes** (`![alt](src){.full}`, Pandoc / `markdown-it-attrs`
   style). Rejected after testing it: Markus emits the braces as literal text
   (`<p><img …/>{.full}</p>`). Not supported, and faking it would mean
   string-surgery on rendered HTML to find and remove author-visible debris.
2. **Patch Markus to register new directives.** Rejected for this work: it
   moves the change into a different repo and out of the pinned-CLI security
   model, and it blocks the port on a Markus release.
3. **A thin Papyrus layer, resolved before Markus runs.** Chosen. Papyrus
   lowers its own constructs to opaque alphanumeric sentinels, lets Markus
   convert the Markdown it does own, then substitutes real HTML into the
   fragment. Markus never sees Papyrus markup; Papyrus never has to parse
   Markdown.

Spelling follows Markus's own grammar on purpose (`::name{…}` for a
leaf/block-level construct) so authors keep one mental model, and `[@key]` is
Pandoc's long-established citation spelling. Neither is a Markus directive.

Security is unchanged by the layer: a sentinel carries no content, every
attribute is HTML-escaped at substitution time, and image `src` values are
validated (`javascript:`, `data:`, absolute paths and `..` traversal are all
rejected).

Papyrus markup inside a fenced block or an inline code span is **not**
lowered, so a document can document the syntax — including this one.

## Images

### `::image{…}`

On a line of its own:

```markdown
::image{src="images/price-of-fixed-capability.png" layout="full" alt="Log-scale chart of the cost to reach a fixed benchmark score."}
```

| Attribute | Required | Meaning |
| --- | --- | --- |
| `src` | yes | Path relative to the pipeline's `source_dir` (defaults to the build's `content_dir`). An `http(s)://` URL is emitted untouched. |
| `alt` | — | Alt text. Use `alt=""` for decoration. |
| `layout` | — | Named layout; drives the CSS class and the `sizes` attribute. Defaults to `inline`. |
| `caption` | — | Renders a `<figcaption>`. |
| `credit` | — | Appended to the caption in `<span class="papyrus-image-credit">`. A generated image has no credit line at all; leave credit off. A credit that only says a machine made the picture ("Illustration generated with AI", "Drafted by AI.", "Generated") is dropped: the page shows the caption alone and the Markdown copy has no `credit` attribute on that `::image`. |
| `sizes` | — | Override the layout's `sizes` for this one image. |
| `loading` | — | `lazy` (default) or `eager`. `eager` also sets `fetchpriority="high"`. |
| `srcDark` | — | The dark-mode picture of `src`. See [Light and dark pictures](#light-and-dark-pictures). `srcDark="none"` turns off name pairing for this one image. |

Any other attribute is a build error that names the offender.

Quoting: `key="value"`, `key='value'` and bare `key=value` all parse. Use
quotes for anything containing a space.

The attribute block may wrap across lines, which is what a codemod lifting a
multi-line JSX element produces anyway, and is more readable for a long `alt`:

```markdown
::image{
  src="images/price-of-fixed-capability.png"
  layout="full"
  alt="Log-scale chart of the cost to reach a fixed benchmark score from 2023
  to 2026, falling roughly five to ten times per year."
}
```

The closing `}` must end its own line. An attribute value containing a literal
`}` is not supported. Whitespace in `alt`, `caption` and `credit` is collapsed
to single spaces, so wrapping does not leak newlines into the HTML attribute.

### Light and dark pictures

A figure can carry a second picture for dark mode:

```markdown
::image{src="images/botspy-1.png" srcDark="images/botspy-1.dark.png" alt="…"}
```

You can leave `srcDark` out. When `images/botspy-1.dark.png` exists next to
`images/botspy-1.png` (the name with `.dark` before the extension; any image
extension), an `::image{}` pairs them automatically. `srcDark` is the explicit
override for any other file name.

- **Same pipeline.** The dark file gets its own widths, WebP/AVIF renditions and
  intrinsic size, exactly like the light one. An `.svg` or `.gif` dark file is
  passed through, like any `.svg` or `.gif` (vector and animated files are never
  re-encoded).
- **Same proportions.** The light file's `width` and `height` size the figure.
  The dark file must have the same aspect ratio (within 0.5%, which absorbs a
  one-pixel rounding difference), or the build fails and names the image, so a
  theme switch never moves the page. A missing dark file, or a `srcDark` that is
  a URL, is a build error too.
- **Markup.** Both pictures are in the page, each in its own wrapper:
  `<div class="papyrus-image-light">` and `<div class="papyrus-image-dark">`
  (`<span>` for an inline image). The dark one is always `loading="lazy"` and
  hidden with `display:none`, so a browser does not download the picture that is
  not showing. A `<source media="(prefers-color-scheme: dark)">` cannot see a
  site's theme toggle, which is why the swap is done with CSS on the wrappers.
- **The theme hook.** The first figure on a page emits a small `<style>` block
  (`DARK_VARIANT_CSS`). It follows the **site's theme setting** first:
  `data-theme="dark"` or `data-theme="light"` on the root element (`<html>`)
  decides, whatever the operating system prefers. A site whose toggle sets a
  `dark` class on the root (and no `data-theme`) works too. With neither set,
  the reader's `prefers-color-scheme` decides. **A site's toggle only has to set
  `data-theme` on `<html>`.** There is no per-site code or configuration. Set it
  as early as possible (a script in `<head>`) so the hidden picture is never
  fetched.
- **Plain Markdown cannot express a pair**, so `![alt](…)` and `:::figure{src=…}`
  never get a dark picture, even when a `.dark` file exists. Use `::image{}`.
- **Feeds and other readers** that ignore CSS show both pictures.

### Plain Markdown images are upgraded too

`![alt](images/chart.png)` and `:::figure{src="images/chart.png"}` get the
same renditions, `srcset`, `sizes` and intrinsic dimensions, so authors do not
*have* to reach for `::image{}` — they reach for it when they want a layout, a
caption or a credit. Positioning is respected:

| Source | Output |
| --- | --- |
| Markdown image alone in its paragraph | wrapped in `<figure class="papyrus-image …">` |
| Markdown image inside a sentence | replaced in place, no `<figure>` |
| `:::figure{src=…}` | Markus's own `<figure class="markus-figure">` is preserved; only the `<img>` is upgraded |

Turn this off with `ImagePipeline(upgrade_plain_images=False)` if a
publication wants `::image{}` to be the only responsive path.

### What gets emitted

```html
<figure class="papyrus-image papyrus-image--full">
  <picture>
    <source type="image/webp"
            srcset="../assets/responsive/images/chart-480.webp 480w, … 1920w"
            sizes="(max-width: 48rem) 100vw, 48rem">
    <img src="../assets/responsive/images/chart-1024.png"
         srcset="../assets/responsive/images/chart-480.png 480w, … 1920w"
         sizes="(max-width: 48rem) 100vw, 48rem"
         alt="…" width="2400" height="1350" loading="lazy" decoding="async">
  </picture>
  <figcaption>Falling cost · <span class="papyrus-image-credit">Anthus</span></figcaption>
</figure>
```

- `width`/`height` are the **source's intrinsic** pixel dimensions, which is
  what lets the browser reserve the right aspect box and avoid layout shift.
- Asset URLs are prefixed for page depth (`../`) the same way
  `shell.render_page` prefixes stylesheets and nav links.
- The original format is always among the renditions so the `<img>` fallback
  works without `<picture>` support.
- `.svg` and `.gif` are **never** re-encoded or resized: they are copied
  verbatim and emitted as a single `<img>`, with intrinsic dimensions when
  they can be read (SVG `width`/`height` or `viewBox`). This matches the
  `publicURL` fallback `BlogImage` used for those types.
- Renditions are never upscaled past the source width.

### Pipeline configuration

`ImagePipeline` (frozen dataclass) — the publication-level knobs:

| Field | Default | Notes |
| --- | --- | --- |
| `source_dir` | the build's `content_dir` | Where `src` resolves from. |
| `cache_dir` | `<content_dir>/.papyrus-image-cache` | See below. |
| `out_subdir` | `assets/responsive` | Where derivatives land in the built site. |
| `widths` | `(480, 768, 1024, 1366, 1920)` | Plus the source's own width. |
| `max_width` | `None` | Ceiling on the widest rendition. |
| `formats` | `("webp",)`; `("avif", "webp")` with `gatsby_parity` | Offered via `<source>`; the source format is always emitted as the fallback (JPEG/PNG under `gatsby_parity`). A listed format the installed Pillow cannot encode is a **build error**, not a silent drop. |
| `quality` | `82`; `70` with `gatsby_parity` | |
| `gatsby_parity` | `False` | Clone gatsby-plugin-image; see below. |
| `placeholder` | `"blurred"` | `gatsby_parity` only: `"blurred"` or `None`. |
| `eager_first` | `2` | `gatsby_parity` only: images per page that load eagerly. |
| `fallback_width` | `1024` | Which rendition the `<img src>` points at. |
| `layout_sizes` | `DEFAULT_LAYOUT_SIZES` | Layout name → `sizes`. An unknown layout is a build error listing the known ones. |
| `default_layout` | `inline` | |
| `figure_class` / `layout_class_template` | `papyrus-image` / `papyrus-image--{layout}` | |
| `emit_layout_class_verbatim` | `False` | Also emit the bare layout word as a class. A porting affordance — see below. |
| `default_loading` | `lazy` | |
| `upgrade_plain_images` | `True` | |
| `strict` | `True` | A missing file fails the build. `False` leaves the original `<img>` alone. |

Add or override layouts without retyping the table:

```python
from papyrus_content.markus_renderer import ImagePipeline, with_layouts

pipeline = with_layouts(
    ImagePipeline(emit_layout_class_verbatim=True),
    {"hero": "100vw"},
)
```

**`emit_layout_class_verbatim`.** A site being ported already has CSS keyed on
its own class names (`.gatsby-image-wrapper.full`, `.centered`, `.right`).
Turning this on emits `class="papyrus-image papyrus-image--full full"` so that
stylesheet keeps working during the port. It is off by default because
framework output should not depend on a publication's vocabulary.

**`cache_dir` matters.** `build_markus_site` wipes its output directory on
every run, so derivatives are generated into a cache *outside* that tree and
copied in. Without it, every build would re-encode every rendition of every
image — for a 234-image corpus at five widths and two formats that is
thousands of encodes per deploy. Put `cache_dir` on the CI cache path (or
commit it) to make rebuilds cheap.

**Known limitation.** Derivative filenames are `<stem>-<width>.<ext>`, not
content-hashed. Replacing an image file with different bytes at the same path
and the same dimensions keeps the same URL, so a CDN or browser can serve the
old bytes. Rename the file to bust it. (Regeneration itself is correct —
derivatives are rebuilt whenever the source is newer.)

### `gatsby_parity=True`: gatsby-plugin-image behaviour

One switch for publications ported from Gatsby. Off (the default) nothing
above changes. On, as gatsby-plugin-image's `constrained` layout does it:

- **Breakpoints.** The display width is the source's width (capped by
  `max_width`); renditions are 0.25x, 0.5x, 1x and 2x of it, dropping any wider
  than the source (`gatsby_widths`). A 2048px source gets 512/1024/2048 with
  `sizes="(min-width: 2048px) 2048px, 100vw"`. `widths`, `fallback_width` and
  `layout_sizes` are not used; a per-image `sizes` still wins.
- **Formats.** AVIF, WebP, then the fallback `<img>`. The fallback is JPEG for
  an opaque image and PNG only when a pixel is really transparent. (Gatsby's
  `"auto"` keeps the source format, so it ships photographic PNGs as PNG; that
  fallback is only fetched by browsers with neither AVIF nor WebP.)
  Quality 70, progressive JPEG.
- **Placeholder.** A 20px-wide inline `data:` image (gatsby's `blurred`),
  faded out when the real image has decoded. `placeholder=None` reserves the
  box and shows nothing, which is what anth.us's article images do.
- **Aspect-ratio box.** The default `<figure>` wraps the `<picture>` in
  `<div class="papyrus-image-frame" style="max-width:Wpx;aspect-ratio:W / H">`.
  The first image on a page also emits the frame CSS, a `<noscript>` override
  and `FADE_IN_SCRIPT` (gatsby's fade-in, ported). No JavaScript: images show.
- **Eager loading.** The first `eager_first` images on each page are
  `loading="eager" fetchpriority="high"`; the rest use `default_loading`.

With a `wrap` hook, Papyrus emits none of the frame or support block: the hook
owns the DOM. `ImageWrap.placeholder` carries the data URI, the main `<img>`
has `data-main-image=""`, and the publication includes `FADE_IN_SCRIPT` once
per page (it understands `data-gatsby-image-wrapper` too).

`ImageBuilder.start_page()` resets the per-page eager count and support block;
`render_fragment` calls it before each page.

### Requirements

Pillow. It is imported lazily, only when a pipeline is configured, so
publications that have not opted in do not need it. WebP works on Pillow 10.3;
**AVIF needs Pillow >= 11.3**, whose wheels bundle libavif on macOS and Linux
(`pip install "Pillow>=11.3,<12"`). Configuring `avif` on an older Pillow
raises `ImagePipelineError`.

## Videos

### `::video{…}`

A video is written like an image, on a line of its own:

```
::video{src="https://youtu.be/UytYrhYLOKI" title="Aircraft sound localisation demonstration" caption="Two microphones, one jet." credit="Example Channel" start="90"}
```

| Attribute | Required | Meaning |
|-----------|----------|---------|
| `src` | yes | The address of the video. YouTube (`watch?v=`, `youtu.be`, `shorts`, `live`, `embed`), Vimeo (`vimeo.com/ID`, `player.vimeo.com/video/ID`) and Instagram (`/p/`, `/reel/`, `/tv/`) are known. |
| `title` | yes | The frame's accessible name (the iframe `title`). |
| `credit` | yes | Who made the video. Third-party media is always credited; the credit links to the video. |
| `caption` | no | What the reader will see before pressing play. |
| `start` | no | Whole seconds to start from. Refused for a provider that cannot start part way (Instagram). |
| `layout` | no | `inline` (default) or `full`, the same classes as `::image`. |
| `poster` | no | Accepted and ignored. The provider draws its own thumbnail, so older lines that carry it keep working. |

**The provider's own embed.** A video is the provider's standard `<iframe>` (YouTube through `youtube-nocookie.com`, Vimeo with `dnt=1`, Instagram's own embed address), lazy-loaded,
in a responsive 16:9 wrapper (Instagram is portrait with a minimum height). The provider draws its own thumbnail and play button; there is no poster, no placeholder and no script of ours,
and no poster-capture step. **Privacy:** the provider loads with the page, so it may set its own cookies or measure the visit as soon as the page opens. A site that does not want that
leaves `embeds.providers` empty. The credit line under the frame links to the video on the provider.

**The provider registry is data** (`markus_renderer/video.py`, `REGISTRY`): for each provider, its hosts and address shapes, the plain address, the iframe
address, and the origins the Content-Security-Policy must allow. Adding a provider is adding a row.

**Which providers play** is a setting of the site, `embeds.providers` in `projection.json` (see [the standard front end](standard-site.md#video-embeds-embeds)):

* No `embeds`, or an empty `providers` list (the default): the feature is **absent**. Core does not read `::video` at all, so a site's own hooks see the line exactly as before,
  the site publishes exactly the files it did, and a Story saves with no list of videos.
* A provider listed: its `::video` is the provider's embed, as above.
* Another registered provider that the site does not list, while some provider is listed: a plain linked credit line, `Video: <title linked to the video>. <caption>. Credit: <credit>.`,
  with no frame and no picture.
* An address of a host that is not in the registry is never core's: the line is left for the site's hooks.

The Markdown copy of the Story keeps the directive exactly as written.

**Checks.** The four-lens review has P16 (title and credit, a problem that blocks), P17 (caption), P18 (the site lists the video's provider) and A15 (a credited video is among the Story's citations).

### `::tweet{…}`

An X post is written on a line of its own:

```
::tweet{url="https://x.com/NASA/status/1445078208190291973"}
```

| Attribute | Required | Meaning |
|-----------|----------|---------|
| `url` | yes | The address of the post, on `x.com` or `twitter.com`. Query parameters and anything after the post id are dropped. Any other attribute, or an address that is not an X post, is refused with `tweet-attrs`. |

Saving the Story fetches the post once and stores a snapshot in the version's front matter under `tweets:` (keyed by post id), with the avatar and pictures rehosted into the site's own media. The page shows a static card (a `<blockquote>` styled by the site's theme) and makes no request to X except the reader's own click on "View on X". A post that cannot be fetched shows a plain blockquote with its address and the warning `tweet-unavailable`. A post longer than 280 characters is saved with only its start, all that X's public service gives, and the save warns `tweet-cut-short`, unless the site has a connected X account to read the whole post through ([embedded posts](embedded-posts.md#through-the-sites-own-x-account-optional)). `[@tweet-<id>]` cites the post for the fact check, and `papyrus stories tweets refresh` fetches it again. All of it is in [embedded posts](embedded-posts.md).

## Citations

### Data lives in front matter

```yaml
---
title: The cost of a fixed capability keeps collapsing
citations:
  gundlach-2025-price-of-progress:
    type: article-journal
    title: "The Price of Progress: Price Performance and the Future of AI"
    author: ["Hans Gundlach", "Jayson Lynch", "Matthias Mertens", "Neil Thompson"]
    container-title: arXiv
    DOI: 10.48550/arXiv.2511.23455
    URL: https://arxiv.org/abs/2511.23455
    issued: {date-parts: [[2025, 11]]}
    accessed: {date-parts: [[2026, 8, 16]]}
  openai-codex-long-horizon:
    type: webpage
    title: Run long horizon tasks with Codex
    container-title: OpenAI Developers
    URL: https://developers.openai.com/blog/run-long-horizon-tasks-with-codex
    accessed: {date-parts: [[2026, 8, 16]]}
---
```

`citations:` is a mapping of **key → CSL-JSON object**. CSL-JSON is the same
shape `<Citation data={…}>` already carried, so a codemod is a hoist plus a
key, not a schema translation. It is also the interchange format Papyrus's
newsroom reference machinery already speaks.

Keys are author-chosen and must be unique within the page. `author` and
`editor` say the kind of each name by its shape:

- `{family: Ptacek, given: "Thomas H."}` is a **person**, formatted as an APA name (`Ptacek, T. H.`);
- `{literal: "UK Parliament"}` is a name printed **whole**, for an organization (`UK Parliament`), whatever commas, "of the" or initials it holds;
- a **string** has no kind, so it is never taken apart. In a list each string is one name printed as written (`"Mario Zechner"` prints `Mario Zechner`, not
  `Zechner, M.`, and `"UK Parliament"` is never turned into `Parliament, U.`). As the whole value it is split into names on ` and `, ` & ` and `;` (never on commas, so
  `Smith, J.` is one name) and each is printed as written. A save that cites a source with a string name in a list warns (`citation-name-kind`) so the author can
  write the person or the organization in its own shape.

The live site's citation-js guessed "Given Family" from the words of a string, which printed organizations as people (PPY-ad04ee); Papyrus does not guess.

### Reference a citation in prose

```markdown
Cost per unit of capability keeps falling [@gundlach-2025-price-of-progress],
and agents now run for hours at a stretch [@openai-codex-long-horizon].
```

Several in one bracket, semicolon-separated:

```markdown
Both lines of work agree [@gundlach-2025-price-of-progress; @openai-codex-long-horizon].
```

Renders, per reference:

```html
<span class="citation"><a href="#citation-1">1</a></span>
```

An unknown key fails the build and lists the page's known keys
(`CitationRendering(strict=False)` leaves the raw `[@key]` text in place
instead).

### The bibliography

```markdown
::citations{format="apa"}
```

`format` is optional and defaults to `CitationRendering.default_format`
(`apa`). The source's URL is appended as its own link, after a space. When the source has a DOI, APA prints the DOI as its link and the URL follows it. A source with no URL ends with the formatted text. Renders:

```html
<ol class="citationslist">
  <li id="citation-1">Gundlach, H., Lynch, J., Mertens, M., &amp; Thompson, N. (2025). The Price of Progress… arXiv. https://doi.org/10.48550/arXiv.2511.23455 <a href="https://arxiv.org/abs/2511.23455" target="_blank" rel="noopener noreferrer">https://arxiv.org/abs/2511.23455</a></li>
</ol>
```

Omit `::citations{}` and Papyrus **appends the bibliography at the end of the
article** (inside the `<article>`, formatted as `::citations` would be), so a
marker never links to an anchor that is not on the page (PPY-21bb36). The Gatsby
site left such markers pointing nowhere; that parity is deliberately dropped. A
body with no `[@key]` marker gets no list. The Story checklist's citation check
(A5 in [four-lens-review.md](four-lens-review.md)) tells the editor before
publishing, in plain words, which markers have no `::citations{}` line and which
keys are not among the Story's entries.

### How the bibliography links a source

A publication chooses in `web/projection.json`:

```json
{ "citations": { "links": "internal" } }
```

`citations` is `true` / `false` (as before: `false` turns citations off) or an
object with the one key `links`. Nothing else is chosen per site: the
superscript number, the References heading and the external-link icon are the
standard front end's (see "How a marker reads in the text" and "CSS contract").
The settings `citations.inline` (author-date markers) and `citations.externalIcon`
were removed in 2026-12; a `projection.json` that still sets either is refused
with a message that says it was removed and why, and there is no alias.

| `links` | Bibliography entry |
| --- | --- |
| `external` (default; also what `true` or no setting gives) | The formatted entry plus the source's own URL as a link, exactly as above. The link opens in a new tab (`target="_blank" rel="noopener noreferrer"`), has the class `citation-external` and ends with the shared external-link icon (below) and, for screen readers, a visually hidden "(opens in a new tab)". An entry whose CSL-JSON carries `internalUrl` links to that page of this site instead: the formatted entry is the link text, with no icon and no new tab. |
| `internal` | No outside address, linked or printed. An entry is linked only to the site's own page for it when its CSL-JSON carries `internalUrl` (a path starting with `/` on this site), otherwise it is plain text. |
| `none` | Plain text: title, publisher and date. No link of any kind in the list. |

`URL` and `DOI` are left out of the entry text for `internal` and `none`. An
`internalUrl` that is an address (`https://...`, `//...`, `javascript:`) is never
linked. The inline markers link to `#citation-N` on the same page in every mode,
which is not an outbound link.

#### Where `internalUrl` comes from

A page's own front matter may name it. The standard front end also fills it
when a published Story is `based_on` the accepted Reference whose `sourceUri`
is the entry's `URL` (matched with `story_from_reference.url_key`, which
ignores tracking parameters, the fragment, `www.` and a trailing slash). The
link goes to the newest published Story based on that Reference, never to the
page being rendered; a withdrawn or unpublished Story does not count. The order
for an entry is: our Story, then (not built yet, PPY-13fb8aa8) our page for the
Reference, then the outside address. The data and its cost are described in
[surfable site](surfable-site.md). Machines on Machines used `internal` while no
page existed to link to; with the lookup it can use `external`.

### Formatting

Entries are formatted by [citeproc-py](https://pypi.org/project/citeproc-py/)
(a runtime dependency; imported only when a bibliography is rendered) driven by
the **same APA 7 CSL file** the live site's `citation-js` bundles, copied into
`markus_renderer/csl/apa.csl` with its CC BY-SA 3.0 notice (see
`csl/README.md`). The output is plain text, as live: citation-js read the
entry's `textContent`, which dropped the italics. Each entry is formatted on
its own, as live did, so there is no cross-entry sorting or year suffixing.

Three behaviours of the live pipeline are reproduced on top of citeproc-py
because it does not do them itself (all in `citations.py`, each with a test):

- **Title case.** citeproc-js splits at `. , - / : ( )` and capitalises each
  piece, so `Data.gov` renders `Data.Gov` and `X (formerly Twitter)` renders
  `X (Formerly Twitter)`. citeproc-py leaves both alone.
- **Substituted macros.** With no author, APA puts the title first;
  citeproc-py then prints it a second time. A small patch suppresses variables
  rendered inside `<substitute>`, as the CSL spec says.
- **Typography.** Straight `'` and `"` become `’` and `“ ”`, a `.`/`,` after a
  closing quote moves inside it, and no `.` follows `?` or `!`. This covers the
  quote handling the corpus exercises, not every citeproc-js case.

The list item is `formatted text` with the first occurrence of `URL` cut out,
followed immediately by `<a href=URL …>URL</a>`. When the text contains a DOI
URL that differs from `URL`, nothing is cut and the link touches the DOI, as
live. Verified: all 197 entries across the 25 Anth.us bibliographies are
identical to the live site's hydrated DOM except one whose source
`container-title` has a leading space (live keeps a double space that HTML
collapses; citeproc-py trims it).

### Converting a `<Citation>` component

`papyrus stories citations convert STORY [--apply]` (editorial lane, on the command line and over the hosted tools) reads the Story's current version and does the codemod above:

- Each `<Citation data={{...}} />` is read with a JSX tag scanner and a JavaScript object-literal parser, never evaluated: keys unquoted or in single or double quotes, comments, nested `date-parts` arrays, `author` as a string or a list of names. Its data becomes a front matter `citations:` entry; the component becomes `[@key]`.
- The key is the first author's family name and the year of `issued` (`zechner2025`; `nd` with no year), lower case and ASCII. A different work with the same name and year takes `b`, `c`, and so on, in reading order. The same URL or DOI cited twice is one key, and a source the front matter already holds under that address keeps the key it has. Converting a second time changes nothing.
- Citations with nothing between them become one marker, `[@a; @b]`.
- `<CitationsList citationFormat="apa" />` becomes `::citations{format="apa"}` on its own lines. A format the renderer does not know refuses the conversion.
- Nothing is converted while any component cannot be read; the message names each one and what failed.
- Other front matter lines are left as written; only the `citations:` block is rewritten.

The dry run prints a body diff and a front matter diff. `--apply` quotes the version it just read, so a Story that changed meanwhile is refused as stale.

### How a marker reads in the text

A `[@key]` marker is always a superscript number linked to its entry in the References list (`<span class="citation"><a href="#citation-1">1</a></span>`). Adjacent markers (`[@a][@b]`, or `[@a; @b]`) sit beside each other with a small gap. The list is introduced by a `References` heading (`<h2 id="references">`) that the renderer writes with the list, in the page's language (interface string `citations.references`; English, Spanish and Chinese are built in), unless the body already has its own heading called References, Sources, Bibliography or Works cited just above the `::citations` line, in which case the heading is not doubled. The entry is formatted in APA (a source with no author is credited to its `container-title` or `title`; one with no year reads "n.d."; give authors as a list of names for a family-name credit) and ends with the source's address as the link to the outside page. A source cited again keeps its first number; a source with no address is plain text.

### The external-link icon

Every link that leaves the site ends with the same Lucide `external-link` icon, drawn once by `papyrus_content.markus_renderer.external_links` (`external_link_icon()`, `mark_outside_links()`, `leaves_site()`, `new_tab_note()`); a site does not choose it and does not copy it:

- the source link of a bibliography entry (above);
- ordinary outside links in an article's text (a link with an absolute address on another host; the link keeps its own target, so one that opens in the same tab still does and then has no spoken note);
- the headline of a Reference card on a Findings page, in Related findings, in See also and on a Concept page, and the card's "Read the original" link (the headline of a card that opens the site's own page has no icon);
- the headline link of a home page story card whose address leaves the site.

The icon never wraps onto a line of its own: `attach(text_html, ending)` puts the last character of the link's text and the icon in one unbreakable `span.papyrus-external-tail` (`white-space: nowrap` in `css/papyrus-links.css`), so a long address still breaks anywhere before its last character (text that ends in a tag gets a word joiner before the icon instead). A site that draws its own card or row around an outside link ends it with `attach(text, ending(...))`, not by appending the icon.

The rules are the same everywhere: only an absolute `http(s)` address on a host that is not the site's own (its production address, its origin and the `www.` twin) gets the icon; the icon is decoration (`aria-hidden="true"`, `focusable="false"`); where the link really opens a new tab a visually hidden "(opens in a new tab)" in the page's language (interface string `links.newTab`) says so. Nothing is added to a link that holds only a picture, video, iframe or SVG, to an empty link, to a link that already has the icon, or to a link carrying the attribute `data-external-icon` (any value) (a site's own navigation, ads, share buttons and page actions are left alone; a site's own hook that draws an outside link outside the article text calls `external_link_icon()` itself). A site that rewrites links after Papyrus has rendered the article (for example a URL map that turns a path into a sister site's address) calls `mark_outside_links(fragment, own_hosts(origin))` on the article fragment afterwards.

### Numbering rules

- Numbers follow **order of first appearance** in the rendered page.
- Repeating a key reuses its number.
- The list contains exactly one entry per **cited** key, in the same order.
  Declared-but-uncited entries are omitted.

This last point is a deliberate **divergence** from
`gatsby-citation-manager`, which numbered by first matching `title` but
appended every `<Citation>` to the list. Two entries sharing a title (which
happens in the Anthus corpus — same paper, two URLs) therefore produced a list
item nothing linked to and an inline marker pointing at the other one. Keying
on an explicit key removes the failure mode. Three Anth.us pages differ from
live in marker numbers for exactly this reason, and four have fewer list items
than live (duplicated uses of one source).

A second deliberate divergence: the static HTML live serves (what a crawler or
a no-JavaScript reader gets) has **every marker numbered `0` and an empty
`<ol class="citationslist"></ol>`**, because the list is filled by React after
hydration. Markus renders the final numbered markers and the full list at build
time. "Matching live" means matching the DOM a browser shows after hydration.

### CSS contract

The renderer emits structure; the standard front end styles it. Every page of a
standard-front-end site links `css/papyrus-links.css` before the site's own
stylesheets. It draws the superscript number (`.citation`, a small raised link
without brackets), the gap between adjacent markers, the icon
(`.papyrus-external-icon`, a little under the text height, in the link's colour),
the visually hidden note (`.papyrus-external-note`) and long addresses that wrap
(`.citationslist`). A site restyles them only by overriding these classes in its
own stylesheet (a colour, the list's font size); it does not repeat the
superscript rule or the icon. The older brackets-in-CSS look (`.citation::before
{ content: "[" }`) was Anth.us's and is gone.

### Formatting

`format_apa` is a dependency-free APA-7-shaped formatter covering the ten CSL
`type` values and seventeen fields that actually occur in the corpus being
ported. Output is **plain text**, because the component it replaces also
produced plain text: it read `.csl-entry` `textContent`, discarding citeproc's
italics.

It is an approximation, not a CSL processor. It was run across all 201 CSL
objects extracted from the live Anthus corpus (201/201 formatted without
error), but it will not be byte-identical to `citation-js` output in every
case. If exact citeproc fidelity is ever required, inject a real processor:

```python
CitationRendering(formatters={"apa": my_citeproc_formatter})
```

Unknown format names are a build error that lists the known ones.

### Configuration

| Field | Default |
| --- | --- |
| `default_format` | `apa` |
| `marker_class` | `citation` |
| `list_class` | `citationslist` |
| `anchor_prefix` | `citation-` |
| `formatters` | `{}` (merged over the built-ins) |
| `strict` | `True` |

## Equations

Equations are written as TeX, inside Markdown that Markus already understands, and drawn as MathML when the page is built.
Nothing runs in the reader's browser: no script, no web font, no KaTeX or MathJax. Implementation:
`src/papyrus_content/markus_renderer/equations.py` (converter: [`latex2mathml`](https://pypi.org/project/latex2mathml/), MIT, pure Python).
Tests: `procedures/newsroom/tests/test_markus_equations.py`, `features_backend/site/story-math.feature`.

| Form | Write | Becomes |
| --- | --- | --- |
| Display | a fenced block whose info string is `math` | `<div class="papyrus-math"><math display="block">`... |
| Inline | a code span with a dollar sign on each side: ``$`m / 2^k`$`` | `<math display="inline">` inside the sentence |

````markdown
The attacker's chance of guessing a $`k`$-bit key in one try is at most $`m / 2^k`$.

```math
H_\infty(X) = -\log_2 \max_x \Pr[X = x]
```
````

Why this spelling:

- **A bare `$` is never math.** Stored articles contain prices ("$5 or $6"), so the dollar sign alone cannot open an equation.
  Only a code span with a `$` directly on each side counts, and `` `$HOME` `` or `` $5 `flat` $6 `` are left alone.
- **The code span protects the TeX.** Markdown reads `_`, `*`, `\` and `{}` in running text, so `a_i * b_j` outside a code span
  loses characters to emphasis and escaping. Inside a code span nothing needs escaping except a literal backtick.
- **It is already portable.** `` ```math `` and ``$`...`$`` are the spellings GitHub and GitLab render, so the Markdown twin, `llms.txt`
  readers and a repository view all show the same equation.
- **Markus is unchanged.** It sees an ordinary fenced block and an ordinary code span (the stored `bodyIr` keeps them, with
  `lang: "math"` on the block). Papyrus swaps them for MathML after Markus has converted the page, the way Mermaid fences are handled.

What is supported is what `latex2mathml` supports: fractions, roots, sub- and superscripts, sums and limits, Greek letters,
`\text{...}`, `\left`/`\right`, matrices, `cases`, and `align`/`aligned` (`aligned` is mapped to the unnumbered `align*`). Known gaps: a
`\mathrm{d}` is a plain letter (the browser may set it in italic), and a `<` or `&` inside `\text{...}` is not supported: that
equation falls back to its source (put the symbol outside `\text`).

### When the TeX is wrong

A page never breaks and never loses text. An equation that cannot be converted keeps the author's source, shown as code
(`<pre><code class="language-math">` or `$<code>...</code>$`). Saving the Story still succeeds, but `derive_body` returns a
non-blocking **warning** with code `equation-tex`, the line number and the reason; `papyrus system content derive-markus` prints it under
`warnings`, and the publish path logs it.

### Safety

`latex2mathml` does not escape what an author types: `\text{</mtext><script>...}` would become a real `<script>` element and
`\href{javascript:...}` or `\style{...}` would become attributes. Its output is therefore never trusted. It is parsed, every
element and attribute is checked against a MathML whitelist (no `href`, `style`, `on*`, no `mathcolor`), and the markup is written out
again with every text and value escaped. An equation that fails is shown as source, as above. The renderer also rejects unknown
commands (`\notacommand`) instead of printing the backslash.

### Output contract

- `<math xmlns=... display="block|inline" alttext="TeX source">`. `alttext` is the accessible fallback for assistive technology
  that does not read MathML.
- Display equations sit in `<div class="papyrus-math">` (scrolls sideways instead of overflowing a narrow screen).
- Colour is inherited (`currentColor`), so light and dark themes both work; there are no rules or borders. The CSS lives in
  `markus-components.css`.
- **Math font.** `math { font-family: "STIX Two Math", "Cambria Math", "Latin Modern Math", "Libertinus Math", "Noto Sans Math", "Asana Math", math }`.
  No font is shipped. The generic `math` family alone can resolve to a text font with no OpenType MATH table (seen in Chromium on macOS):
  the display sum sign then stays text-sized with its limits touching it, and `\mid` shrinks. With a real math font the same page
  gets a 24 px sum sign and 5 px / 4 px gaps to its limits. A reader whose system has none of the listed fonts falls back to `math`
  and sees the tighter layout; the equation is still correct and readable.
- **Named operators.** `Pr`, `max`, `lim` (an `<mo>` in the converter's output) get `lspace="0em" rspace="0.1667em"`, and
  `log`/`sin` (an `<mi>`) get a thin `<mspace>` after them, so `\Pr[X]` and `\log_2 \max_x` read as words, not as infix signs.

### Other places an equation appears

| Place | Shows |
| --- | --- |
| Markdown twin (`index.md`), `llms-full.txt` | the TeX source, verbatim (they are built from the source, not the HTML) |
| Newsletter email | the TeX source in code styling (`render_fragment_text(..., equations="source")`); Gmail ignores MathML |
| Editor preview (`components/markus-ir-preview.tsx`) | a block labelled "Equation (TeX source; drawn on the published page)"; inline equations show as `$` + code + `$`. The preview does not draw MathML because that would need a JavaScript TeX converter. |

## Why not build on Papyrus's existing reference machinery

`reference_citation_resolution.py`, `reference_discovery.py` and
`references_commands.py` are the newsroom **knowledge-base** side: they take
curated `Reference` records out of GraphQL, query Crossref and OpenAlex to
attach a DOI/arXiv identifier, and write a `citationResolution` block back onto
the record. Nothing there produces HTML, formats a bibliography entry, or has
any notion of a position in a sentence. It operates on records whose
`externalItemId` starts with `citation:` — a KB identity, not a footnote
marker. See `docs/reference-processing-terminology.md`.

A reader needs the other half, and needs it to work from repo-committed
Markdown inside a static build with no GraphQL round trip. So this is built
alongside that machinery, not on top of it. The deliberate bridge is the data
format: entries here are CSL-JSON, which is what the KB code already resolves
identifiers against, so a later change can populate a page's `citations:`
block from curated references without touching the renderer.

## Full example

````markdown
---
title: Same coding capability, falling price
citations:
  gundlach-2025-price-of-progress:
    type: article-journal
    title: "The Price of Progress: Price Performance and the Future of AI"
    author: ["Hans Gundlach", "Jayson Lynch", "Matthias Mertens", "Neil Thompson"]
    container-title: arXiv
    URL: https://arxiv.org/abs/2511.23455
    issued: {date-parts: [[2025, 11]]}
---

# Same coding capability, falling price

The price of a fixed benchmark score has fallen five to ten times a year
[@gundlach-2025-price-of-progress].

::image{src="images/price-of-fixed-capability.png" layout="full" alt="Log-scale chart of the cost to reach a fixed benchmark score from 2023 to 2026."}

A plain Markdown image gets the same treatment, minus the layout and caption:

![An agent at a control panel](images/ai-agent-at-control-panel.png)

Markup inside code is left alone, so this renders literally:
`::image{src="x.png"}`, `[@gundlach-2025-price-of-progress]`.

## Citations

::citations{format="apa"}
````
