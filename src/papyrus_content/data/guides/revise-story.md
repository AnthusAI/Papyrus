# Revise a Story and publish it

Read the Story, save a new version of its text, check what remains in its procedure, then publish it.

```
papyrus stories show story-1
```

`show` prints the current `--version-id`. Save the revision with papyrus_write, giving the full Markdown in `body`:

```
papyrus stories save-revision story-1 --version-id v-3 --reason "Tighten the opening"
```

Each save creates a new version, so read the new version-id from the result or from `show` before the next write. Saving a version that edits the text (the title, dek, blurb or any body word; not a picture, an alt text or a credit, and not a metadata change) reopens the steps that reviewed the old text: the copy edit, the four review lenses, and any skip of them, including a skip with no recorded version. Each reopened step carries a note saying which version reopened it, and publishing refuses it like any open step until it is recorded again for the new text. A version that changes only pictures or metadata keeps them closed. Check where the Story stands:

```
papyrus stories procedure show story-1 --verbose
```

A revision keeps its associations part of the work: if the text changed what the Story is about, read the `related_content` hint (the Stories and References that fit, with the exact commands), work any new Story link into the copy as an inline hyperlink, and store the relation; the step is measured from the links and cannot be marked done by hand.

When the steps are done, publish the version. An agent signed in as an editor publishes as the editor does; the site's approval setting decides whether it is live at once:

```
papyrus stories publish story-1 --version-id v-4
```

`stories request-publish story-1 --version-id v-4` does the same in one call over the hosted tools: where the site needs no approval it publishes, and where it requires approval it files the request (or, once a signed-in session approved it, publishes).
