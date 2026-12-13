# Story quality suggestions (PPY-d1e586)

Different publications have different ideas of what a good Story is, and one publication has very different kinds of Story (an article, a post, a release note), each good in its own
way. The rating agent's star suggestion (three, four, or a five-star candidate for a person) is therefore not one prompt for the whole site: it is a learned decision for each site
**and** each Story type, that starts from what the site's people wrote down and grows from how they rate.

This page is the design in full once the decision itself lands (PPY-bac07f); this slice (PPY-fd280d) is the rubric.

Code: `src/papyrus_content/guidelines/quality_rubric.py` (the rubric document), `src/papyrus_content/staff_guidelines.py` (`quality_rubric_show`, `quality_rubric_set`),
`src/papyrus_content/command_registry.py`, `src/papyrus_content/grammar/stories_extra.py`.
Specs: `features_backend/stories/quality-rubric.feature`.

## The quality rubric: what a person writes

A site's quality rubric is the text that says what a good Story is on this site: one text for each Story type, and one site-wide text for every type that has none of its own. It is
versioned editorial guidance in the database, a publication-only guideline kind called `quality-rubric` (document: `rubric` for the site-wide text, `types` for an object of Story type to
text), saved and read like the other site rules, so it has a version history, a stale-version guard and a record of who changed it.

```
papyrus stories quality show                       # the site-wide rubric and every type's, and the version-id to quote
papyrus stories quality show --type release        # the rubric that governs a type: its own, else the site-wide one (scope type or site)
papyrus stories quality set-rubric --type release --text "A release note names what changed and what it breaks." --reason "First rubric" --version-id none
papyrus stories quality set-rubric --text "A Story reports something a reader can check." --reason "Site-wide" --version-id <version-id>
papyrus stories quality set-rubric --type release --clear --reason "Use the site-wide one" --version-id <version-id>
```

The same two commands are on the hosted tools (`papyrus` for the read, `papyrus_write` for the write), because the command line and the tools share one command registry. Only an admin
saves, or an agent acting for one in the admin's signed-in session. `--type` must be a Story type name (the site's own list is checked where its `projection.json` can be read); the engine
has no list of types, and a site's types are whatever Story types it has.

`papyrus guidelines save-revision --kind quality-rubric` writes the same document directly. The admin text box beside the mission and policy is a layout change that needs a local preview
before release; it is filed as a follow-up story (PPY-0d690a) and is not part of this work.

## Where it goes: in front of the learned rubric, never rewritten

The text goes into the decision through the mechanism every database editorial guidance already uses (`editorial_model_context.py`: `effective_rubric` and `ContextualDecisionModel`). On every
decision request the rubric's current text is read again and put ahead of the Cyclotron's learned rubric:

> Current database editorial guidance governs this classifier. Surface conflicts with supplementary learned criteria. ... Supplementary learned criteria: ...

so an edit takes effect on the next decision, its hash is part of the decided item's identity, and the optimizer, which rewrites only the learned rubric, can never change what a person wrote.

