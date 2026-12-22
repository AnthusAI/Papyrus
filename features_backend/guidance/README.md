# Guidance: what Papyrus tells an agent

An agent learns how to work in a newsroom from four places: the help, the guides, the skills, and the answers to its own commands. This chapter covers the answers: the hints an answer carries about what to do next. A hint names a real command, says why in one sentence, and never runs anything.

Documentation: [Agent guidance](../../docs/agent-guidance.md), [Site MCP service](../../docs/mcp.md)
Guide: `papyrus guide getting-started`

## Hints in an answer

- [An answer can carry hints about what to do next](output-hints.feature)
- [The hint table is checked against the grammar](hint-table-checks.feature)
- [Skills and guides teach only what exists, and say what needs the command line](skill-and-guide-checks.feature)
- [An answer names the skill that covers this moment](skill-hints.feature)
- [Hints lead an agent to the picture guidance before it draws](picture-guidance-hints.feature)
- [Guidance reads give a receipt and picture writes can quote it](guidance-receipts.feature)
- [A picture saved without its guidance is noticed](picture-guidance-tripwire.feature)
- [A Story's next step is a hint with the exact command](story-next-step-hints.feature)
- [A refusal's usage line says how to fix what was refused](refusal-usage-says-how-to-fix.feature)
- [A hint names only what the caller's connection runs](hints-follow-the-surface.feature)
- [An approval-required refusal says who decides and how to see the answer](approval-required-hints.feature)
- [Reading the story leads says what to read next](ideas-lead-hints.feature)
- [Reading a topic says what to do about it](topic-hints.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [The automation ladder and a refused Story write say what to do next](ladder-and-refusal-hints.feature)
- [Help says why a command is not offered here and what to run instead](help-says-why-withheld.feature)
<!-- /generated:chapter-features -->
