# Getting started with papyrus

Papyrus is one command grammar, `<group> [<sub-noun>] <verb> [<id>] [--flag value]`, served by two tools: `papyrus` runs the commands that read, `papyrus_write` runs the commands that change something. Both take the same words, so a command is written once and sent to the tool its help names.

Discover commands in three steps. Each prints only what this site offers.

```
papyrus help
papyrus stories --help
papyrus stories show --help
```

Pass the line as `command`, or the words as `argv`. Markdown for a Story goes in `body`, never in the command line. `--site` is optional on a server that serves one site and is refused when it names another.

To see which site you are on and what needs a person today, run these. With more than one signed-in site on the command line, name the site on every command with `--site <id or domain>`; nothing remembers a current site.

```
papyrus sites list
papyrus today
```

On the command line a person signs in once with `papyrus login SITE`, which opens a browser. A headless or agent session has no browser: run `papyrus login --remote SITE` (add `--expect-email EMAIL` when you know who will approve). It prints an approval address and a short code, then waits up to 10 minutes while a person opens the address on a phone or another device, signs in with Google, checks the code and approves; nothing secret is printed, and `--expect-email` makes it refuse, and store nothing, if anyone else approved. A site that has not turned on remote sign-in says so and starts nothing. `papyrus login --print-client SITE` only reads which sign-in client the site names and whether remote login is offered.

Read before you write. `show` prints the `--version-id` and `--revision` of a record, and a write must quote them. If the record changed in between, the write is refused as a stale revision; run `show` again and retry with the new values.

Every failure returns `{ok: false, error: {code, message, usage}}`, and `usage` is the exact line to correct. `papyrus guide --list` lists the workflow recipes.
