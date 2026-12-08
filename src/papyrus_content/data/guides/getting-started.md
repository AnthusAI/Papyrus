# Getting started with papyrus

Papyrus is one command grammar, `<group> [<sub-noun>] <verb> [<id>] [--flag value]`, served by two tools: `papyrus` runs the commands that read, `papyrus_write` runs the commands that change something. Both take the same words, so a command is written once and sent to the tool its help names.

Discover commands in three steps. Each prints only what this site offers.

```
papyrus help
papyrus stories --help
papyrus stories show --help
```

Pass the line as `command`, or the words as `argv`. Markdown for a Story goes in `body`, never in the command line. `--site` is optional on a server that serves one site and is refused when it names another.

Read before you write. `show` prints the `--version-id` and `--revision` of a record, and a write must quote them. If the record changed in between, the write is refused as a stale revision; run `show` again and retry with the new values.

Every failure returns `{ok: false, error: {code, message, usage}}`, and `usage` is the exact line to correct. `papyrus guide --list` lists the workflow recipes.
