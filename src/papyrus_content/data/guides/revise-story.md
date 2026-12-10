# Revise a Story and send it for approval

Read the Story, save a new version of its text, check what remains in its procedure, then ask a person to approve publishing.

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

When the steps are done, request approval. Nothing is published until a person approves:

```
papyrus stories request-publish story-1 --version-id v-4
```
