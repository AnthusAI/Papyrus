# Check a figure

Check a chart or diagram against the site's design system and figure rules, then draw its light and dark pictures. A figure is a folder with `figure.svg` and `figure.json`; both pictures are always made.

Read the rules and the shape library first:

```
papyrus figures show-rules
papyrus figures show-primitives
```

Check the source without drawing it. Give the SVG as the body and the JSON as `--metadata`. The answer lists problems, warnings, the `::image` line for the Story and which rules applied; it works on the hosted tools too. With no stored design system it stops: add `--neutral-default` only for the unbranded default and say so in your note.

```
papyrus figures check --metadata '{"slug":"flow","kind":"diagram","alt":"A flow","caption":"The flow","layout":"wide"}'
```

Draw the pictures on a machine with Chromium or Chrome, and print the line to paste into the Story:

```
papyrus figures render ./flow
papyrus figures show-directive ./flow
```
