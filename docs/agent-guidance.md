# Agent guidance

How Papyrus tells an agent what to do. The first reader is an agent connected only over MCP, with no files and no shell; the second is an agent with a checkout and the command line. Both read the same four things, each with one job:

| Touchpoint | Its job | Where it lives |
| --- | --- | --- |
| Help (`help`, `<group> --help`, `<group> <verb> --help`) | What a command is: syntax, flags, lane, read or write | the command registry (`src/papyrus_content/command_registry.py`, `grammar/`) |
| Guides (`guide --list`, `guide NAME`) | The commands for one job, in order | `src/papyrus_content/data/guides/` |
| Skills (`skills list`, `skills show NAME`) | Judgement: when to do a thing and what good looks like | `src/papyrus_content/data/skills/` |
| Hints in an answer | What to do after this answer | `src/papyrus_content/data/hints/` |

Each fact has one home; the others point to it by name and never restate it. The design, with the evidence for each choice, is epic PPY-439a1a on the board. Specifications: [the guidance chapter](../features_backend/guidance/README.md).

## Hints

An answer may carry `hints`, a list beside `result` (on a success) or `error` (on a refusal). The key is absent when there is nothing to say, and no command's own result changes shape.

```json
{
  "ok": true,
  "result": {"ok": true, "problems": [], "warnings": [], "designSystem": "Neutral", "rules": {"source": "packaged", "version": null}},
  "hints": [
    {"id": "figures.check.render", "kind": "recommended", "command": "papyrus figures render ./flow", "needs": {}, "body": false,
     "why": "The check reads only the text; rendering draws the light and dark pictures and measures them.", "learn": "papyrus guide check-a-figure"}
  ]
}
```

| Field | Meaning |
| --- | --- |
| `id` | Stable name, `<group>.<verb>.<what>`. |
| `kind` | `required`: the work is wrong or blocked without it. `recommended`: the usual next step. `related`: possible, often useful. `skill`: a packaged skill covers this moment. |
| `command` | A full `papyrus ...` line with this answer's values filled in. Absent when the step is a person's or needs another surface. |
| `tool` | Over MCP only: `papyrus` or `papyrus_write`, from the command's access. |
| `needs` | Flags the caller must add, each with plain words. A value only the caller knows is never guessed. |
| `body` | True when Markdown goes in the body. |
| `why` | One sentence: the fact that selected the hint. At most 140 characters. |
| `learn` | At most one guide or skill to read. Defaults to the guide that teaches the command. |
| `for` | Present only when the step is not the caller's: `person`, `admin` or `command-line`. Then there is no `command`. |

Rules: at most three hints an answer, `required` first, one per `id`. A hint never runs anything, and computing one never changes the answer: an entry whose condition fails is left out.

**Over MCP**, a hint names only a command this server runs for this caller. When the next step needs the command line or a person, the hint says so in words, with `for` set and no command.

**In text mode** (the command line without `--json`), each hint is one tab-separated line after the result:

```
hint	recommended	papyrus figures render ./flow	The check reads only the text; rendering draws the light and dark pictures and measures them.
hint	required	(a person)	This site stores no design system. Tell the person, then use --neutral-default or ask for one.
```

A pipe that reads text can drop the lines that start with `hint`.

### Where hints come from

- `src/papyrus_content/data/hints/<group>.yaml`: one entry a hint, with `id`, `after` (the command words), `on` (`success` or `refusal`, with `error` for a refusal code), `when` (a condition), `kind`, `command` (a template whose `{name}` fields the condition fills), `needs`, `body`, `why`, `elsewhere` (the words shown where the caller cannot run `command`), `learn` and `for`.
- `src/papyrus_content/hints/conditions.py`: the named conditions. Each is a small pure function of the command, its arguments, its result or refusal, and the caller. A condition makes no backend read, never guesses at the task, and never remembers a caller: the hosted server is stateless.
- `src/papyrus_content/hints/select.py`: loads the table, runs the conditions, fills the commands, applies the surface filter and the limits.

No hint text is written in a command's handler.

### The checks on the table

`src/papyrus_content/hints/checks.py` runs with the unit tests and the guidance features. For every entry: `after` is a command; `when` is a condition; the command, filled with sample values and with a value for each flag in `needs`, parses in the grammar (so an unknown command, an unknown flag or a required flag that is neither given nor listed fails); `learn` is a packaged guide or a skill served to editors; `why` and `elsewhere` are at most 140 characters and say none of "consider", "you may want", "simply", "feel free" or "desk"; and an example row in `features_backend/guidance/` names the entry's id. A new template field needs a sample value in `SAMPLE_FIELDS`.
