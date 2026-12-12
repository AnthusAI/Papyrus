---
name: papyrus
description: Use when working in a Papyrus newsroom through the papyrus / papyrus_write MCP tools or the papyrus CLI.
metadata:
  audience: editor
---

# Working in a Papyrus newsroom

Papyrus has one command grammar: `<group> [<sub-noun>] <verb> [<id>] [--flag value]`. Two MCP tools serve it. `papyrus` runs commands that read; `papyrus_write` runs commands that change something, with the same words. A command sent to the wrong tool is refused with the name of the right one. These two are the only tools; there are no per-command tools.

## Find the command

Start with `help`, then `<group> --help`, then `<group> <verb> --help` for the flags and examples. `guide --list` lists workflow recipes, and `guide <topic>` prints one. `skills list` lists the skills you can load, and `skills show <name>` prints one. Help lists only what this site offers.

```
papyrus help
papyrus references --help
papyrus references approve --help
papyrus guide --list
```

## Calling the tools

- Pass one line as `command`, or the words as `argv`; never both. Quoting follows shell rules but no shell runs.
- Put Story Markdown in `body`, never in the command line.
- `site` or `--site` is optional on a server that serves one site and is refused if it names another.

## Which site, and what needs a person

```
papyrus sites list
papyrus today
```

`sites list` shows each site you can work on with your role. On the command line, with more than one signed-in site, name the site on every command with `--site <id or domain>`; a command that names none is refused with the list.

## Read before you write

`show` prints a record's `--version-id` and `--revision`. A write quotes them. If the record changed since, the write fails with `stale_revision`; run `show` again and retry with the new values.

## Show the draft

- When a person is reviewing a draft, run `papyrus stories preview show <id>` so they see it in the site's own layout beside the chat.
- After you save a revision, run it again so the panel shows the new version.

## Errors

A failure returns `{ok: false, error: {code, message, usage}}`. `usage` is the exact line to fix the call. Codes: `invalid_command`, `unknown_command`, `unknown_flag`, `missing_argument`, `invalid_argument`, `unknown_topic`, `unavailable`, `wrong_tool`, `unknown_site`, `invalid_request`, `forbidden`, plus the site's `not_found` and `stale_revision`.
