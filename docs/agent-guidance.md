# Agent guidance

How Papyrus tells an agent what to do. The first reader is an agent connected only over MCP, with no files and no shell; the second is an agent with a checkout and the command line. Both read the same four things, each with one job:

| Touchpoint | Its job | Where it lives |
| --- | --- | --- |
| Help (`help`, `<group> --help`, `<group> <verb> --help`) | What a command is: syntax, flags, lane, read or write | the command registry (`src/papyrus_content/command_registry.py`, `grammar/`) |
| Guides (`guide --list`, `guide NAME`) | The commands for one job, in order | `src/papyrus_content/data/guides/` |
| Skills (`skills list`, `skills show NAME`) | Judgement: when to do a thing and what good looks like | `src/papyrus_content/data/skills/` |
| Hints in an answer | What to do after this answer | `src/papyrus_content/data/hints/` |

Each fact has one home; the others point to it by name and never restate it. The design, with the evidence for each choice, is epic PPY-439a1a on the board. Specifications: [the guidance chapter](../features_backend/guidance/README.md).

## The Markus directive guide

`papyrus guide markus-directives` (`src/papyrus_content/data/guides/markus-directives.md`) lists every directive a body or page may hold and the save codes that refuse a mistake; the full reference is the [Directive reference](markus-content-markup.md#directive-reference). `src/papyrus_content/markus_directive_reference.py` reads the directives from the code (Markus's registry as `papyrus_registry()` registers it, the Papyrus content markup, the page blocks) and `src/papyrus_content/markus_directive_reference_test.py` fails when the reference or the guide leaves one out, so a new directive ships with its section. It has no hint of its own: a refused save already names the code and the line.

## Skills and guides are checked like code

`src/papyrus_content/guidance_checks.py` reads every packaged skill, every guide and every Story procedure step note (`skill_problems`, `text_problems`, `note_problems`; the guidance features run them). An agent connected only over MCP reads the same text, so for an `editor` skill, a guide or a step note:

- every `papyrus ...` line in a fenced block parses, flags and all (optional parts written `[--flag VALUE]` are usage notation);
- every inline `` `papyrus ...` `` names a command, a group, `help` or a packaged guide; a bare span that reads like a command (`show-design-system`, `pull DIR`) and is no word of the grammar fails;
- a command the hosted tools never run is followed by the words **(command line only)**: after the inline span, as a `# (command line only)` comment on a fenced line, or once in the heading of a section that runs wholly on the command line;
- no link to a file an MCP agent cannot open (`../`, `agent-cli-guide.md`), no tool name other than `papyrus` and `papyrus_write`;
- a step note names no file path and no guide that is not served;
- an editor skill's `SKILL.md` is a spine of at most 150 lines: longer parts live in `references/*.md`, read with `papyrus skills show NAME --file references/PART.md`, and a skill hint can point at one part.

`agent` skills, which only procedure agents load, are checked for commands that do not exist.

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

`src/papyrus_content/hints/checks.py` runs with the unit tests and the guidance features. For every entry: `after` is a command; `when` is a condition; the command, filled with sample values and with a value for each flag in `needs`, parses in the grammar (so an unknown command, an unknown flag or a required flag that is neither given nor listed fails); `learn` is a packaged guide or a skill served to editors; `why` and `elsewhere` are at most 140 characters and say none of "consider", "you may want", "simply", "feel free" or "desk"; and an example row in `features_backend/guidance/` names the entry's id. A new template field needs a sample value in `SAMPLE_FIELDS`. Each entry is also built on both surfaces: it fails when the hint would name a command that surface's help does not list, or names a command the hosted tools do not run and has no `elsewhere` words for a person. An answer never carries its own "next" text naming commands; what to do next is a hint, so it follows the caller's surface.

## Picture guidance hints

`data/hints/pictures.yaml` lists what guidance exists for each kind of picture and the command that reads it, and holds the hints that lead an agent there before it draws: `figures rules show` and `figures check` name `--with-design-system` when the site stores a design system the call did not ask for, and say plainly when the site stores none (never invent a brand; use `--neutral-default`); `guidelines context show --story` names the visual style for the Story and the figure rules; `images uploads create` for a picture that is not an SVG, and `images candidates create` with an image type, name `images style resolve` for that Story, use and type; on a site that stores no image guidelines, `images candidates create` says so instead (no command), from `imageStyleVersion`, one indexed read of the image guidelines' lineage. The commands' answers carry the fact (`designSystemVersion`, null when the site stores none); the words are the hints'.

## Hints on the automation ladder and on a refused Story write

`data/hints/procedures.yaml`: after `procedures adopt` a `required` hint names `procedures set-rung` with the agent's id, because adopting sets no rung and nothing starts while it is off (with no registered definition it names `procedures runbook show`, which lists the agents). After a dry run of `set-rung` the hint is the same line with `--apply`; with a `--scope` there is none, because the line would lose the scope. After an applied change it names the agent's runbook.

Two refusals carry a `required` hint for the command to run first: `stale_revision` on a Story write names `stories show`, and a publish held by an open step names `stories procedure show`. The refusal keeps its code, message and usage. The hosted function and the command line build them the same way (`hints.for_refusal`).

## Why a command is not offered

Over MCP, `papyrus <group> <command> --help` for a command this connection does not run gives the command's reference, the same words as on the command line, then a block "On this connection" with the reason and, where there is one, the nearest command that runs here. In the answer the same facts are `context`: `[{"code", "text", "instead"}]`. The codes are a closed list: `admin_only`, `command_line_only`, `needs_local_machine`, `feature_off`, `tenant_backend`. A group's help ends with a count of what it leaves out, and `papyrus <group> --help --elsewhere` lists those commands with the reason for each. Running one is still refused as `unavailable`.

The code is `src/papyrus_content/help_context.py`. It uses only what the request already holds (the command, what the server offers, the caller's role, the kind of backend) and reads nothing from the site. A new withheld command needs an entry there only when it has an alternative (`INSTEAD`) or calls a model. The command line's help has no such block.

## Skill hints

A skill names the moments it covers in its own front matter, so no command has a skill written into it:

```yaml
metadata:
  audience: editor
  summary: When a figure helps, how to choose its form, and drawing it once for the light and the dark theme.
  when:
    - step: illustration            # the Story procedure step that has become next
    - group: figures                # the group's help ends with "Skill: papyrus skills show figures"
    - after: figures check          # after this command succeeds ...
      unless: figure_has_criteria   # ... unless the call shows the skill is in use
    - after: figures directive show
      file: references/save.md      # one part of the skill: papyrus skills show figures --file references/save.md
```

An answer then carries a hint of kind `skill` with `skill`, `command` (the one command that loads it), `file` when it points at one part, and `why`, which is the skill's `summary` (at most 140 characters). The server cannot know a skill was read, so a skill hint fires only where a job starts and counts toward the three. Over MCP only skills whose audience is `editor` are named. Help ends a group's page, and the page of a command a skill names in `after`, with `Skill: papyrus skills show NAME`.

The skill checks fail on an entry that names no step, group, command, condition or file in the skill's folder, and on a summary that is missing, too long or padded. The code is `src/papyrus_content/hints/skill_hints.py`.

## Guidance receipts

The hosted server keeps no session, so it cannot know what an agent read. A guidance read returns `receipt` in its result, naming what was read and at which version, and a write that puts a picture on a Story can quote it with `--guidance RECEIPT` (repeatable), the way a write quotes the `--version-id` it read. A receipt is plain text, not a secret and not signed: it stops a forgetful agent, not a dishonest one.

| Read | Receipt |
| --- | --- |
| `figures rules show` | `figure-rules@4` (`figure-rules@packaged` when the site saved none); with `--with-design-system`, `+design@3` |
| `figures check` | `figure-rules@4+design@3`, or `+design@neutral` with `--neutral-default` |
| `figures render` | the same, written into each `SLUG.figure.json` under `guidance` |
| `figures design show` | `design@3`, or `design@none` |
| `guidelines show` and `guidelines resolve` with `--kind image` | `image@7:news` (the section after the colon) |
| `images style resolve` | `style@7:news:cover-photo` (section, then image type) |
| `guidelines context show` | the design system and visual style the pack held: `design@3+image@7:news` |

The writes that take `--guidance` are `images candidates create`, `images apply`, `stories save-revision`, `stories save-revision-from-files` and `figures variants save-revision`. A malformed receipt is refused with `invalid_argument` and the write's usage line; a well-formed one changes nothing about the write. The code is `src/papyrus_content/hints/receipts.py`; `command_runner.run_command` adds the receipt to a read and takes `--guidance` off a write before its handler runs.

## The tripwire

When an agent's write puts a picture on a Story (`images candidates create`, `images apply`, `stories save-revision` and `stories save-revision-from-files` when the body gains a picture or the front matter a cover, `figures variants save-revision`) and nothing in the call shows the guidance for it was read, the write still succeeds, `warnings` gains `guidance-not-read`, and one `required` hint names the command (`tripwire.figure`, `tripwire.design-changed`, `tripwire.image` in `data/hints/pictures.yaml`).

The write is quiet when any one holds:

- a quoted receipt names the site's current figure rules and design system;
- a quoted receipt names the current image guidelines or visual style, for the Story's section when it names one (a context pack's receipt counts);
- the pictures folder of `stories save-revision-from-files` holds a figure record (`SLUG.figure.json`) whose `guidance` is current: `figures render` wrote it;
- the site stores no figure rules of its own, no design system and no image guidelines;
- the write adds no picture (a text-only save, a re-save whose pictures did not change);
- the caller is a person.

The site facts (each guidance's current version, one index query each) are read only for an agent's write that adds a picture. Writes inside a procedure run go through the procedure's own tools, not this grammar.

**Refusing instead.** The design-system setting `requireGuidanceReceipt` (beside `requireDarkFigures`, in the design system's `settings.json`) turns the warning into a refusal before anything is written: code `guidance_required`, the write's usage line, and the same hint. Off by default; a person is never refused. The code is `src/papyrus_content/hints/tripwire.py`.

A YAML note for the hint table: write the `on` field as `"on"`, because YAML reads a bare `on` as true.

## A Story's next step

`stories procedure show` and the writes that change a Story's text or stage (`stories save-revision`, `save-revision-from-files`, `set-stage`, `steps complete`, `create`, `update`) answer with the next step and the facts for it (`lineageId`, `versionId`, `revision`, `nextStage`, and each open step with whether it is done by hand or is a person's review). The commands that do the open steps are hints from `data/hints/stories.yaml`: save the draft, rate, close a checklist step with a note, close a person's review on their instruction, ask for a publish, move to the next stage. There is no `suggest` list any more (decision 3: a clean break); text mode prints `hint` lines in place of the old `suggest` lines.
