# Revise a Story and publish it

Read the Story, save a new version of its text, check what remains in its procedure, then publish it.

```
papyrus stories show story-1
```

`show` prints the current `--version-id`. Save the revision with papyrus_write, giving the full Markdown in `body`:

```
papyrus stories save-revision story-1 --version-id v-3 --reason "Tighten the opening"
```

Each save creates a new version, so read the new version-id from the result or from `show` before the next write. Check where the Story stands:

```
papyrus stories procedure show story-1 --verbose
```

When the steps are done, publish the version. An agent signed in as an editor publishes as the editor does; the site's approval setting decides whether it is live at once:

```
papyrus stories publish story-1 --version-id v-4
```

`stories request-publish story-1 --version-id v-4` does the same in one call over the hosted tools: where the site needs no approval it publishes, and where it requires approval it files the request (or, once a signed-in session approved it, publishes).
