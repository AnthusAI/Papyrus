# Revise a Story and publish it

Read the Story, save a new version of its text, check what remains in its procedure, then publish it.

```
papyrus stories show story-1
```

`show` prints the current `--version-id`. Save the revision with papyrus_write, giving the full Markdown in `body`:

```
papyrus stories save-revision story-1 --version-id v-3 --reason "Tighten the opening"
```

Each save creates a new version, so read the new version-id from the result or from `show` before the next write. **Say whether a save is a tweak or a rewrite.** A **tweak** (the default: a fixed typo, a clearer sentence, an updated figure, a changed cover, a corrected link) keeps the copy edit, the review lenses and any skip as they were, and a Story that is public now publishes it judged only on what it changed. A **rewrite** (its claims, its argument or its structure change) is saved with `--rewrite`, and it reopens them. There is no word-count threshold: you decide, and when in doubt about the claims, say rewrite. Only a rewrite that edits the text (the title, dek, blurb or any body word) reopens the steps that reviewed the old text: the copy edit, the four review lenses, and any skip of them, including a skip with no recorded version. Each reopened step carries a note saying which version reopened it, and publishing refuses it like any open step until it is recorded again for the new text. A rewrite anywhere in the chain of versions since the live one makes the publish a rewrite, even when the last save was a tweak. `stories save-revision` and `stories save-revision-from-files` take `--rewrite` (over the hosted tools, `rewrite: true`); leave it out for a tweak. The web console saves tweaks. Check where the Story stands:

```
papyrus stories procedure show story-1 --verbose
```

A revision keeps its associations part of the work: if the text changed what the Story is about, read the `related_content` hint (the Stories and References that fit, with the exact commands), work any new Story link into the copy as an inline hyperlink, and store the relation; the step is measured from the links and cannot be marked done by hand.

When the steps are done, publish the version. An agent signed in as an editor publishes as the editor does; the site's approval setting decides whether it is live at once:

```
papyrus stories publish story-1 --version-id v-4
```

`stories request-publish story-1 --version-id v-4` does the same in one call over the hosted tools: where the site needs no approval it publishes, and where it requires approval it files the request (or, once a signed-in session approved it, publishes).
