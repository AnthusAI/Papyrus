-- papyrus-procedure-kind: story.localize
-- The Story translation procedure (papyrus.story.localize, PPY-843a7c): one run translates one published Story into one language.
--
-- Stages (src/papyrus_content/localize/engine.py): collect, budget, draft (changed blocks only), the first checks (parity, bilingual judge, copy edit), then
-- the translator agent's loop (ReAct): it revises the draft against the checks' findings with the tools check, check_document, revise, dismiss and done,
-- and decides itself when it is done. On done the code checks everything again and gives back any finding that is neither fixed nor dismissed; a link
-- target, an image or figure directive, a protected attribute or the block structure can only be fixed. Every turn is stored, so a run that stops (an outage,
-- a timeout, the budget) continues exactly where it stopped; the same run key started again does nothing.
--
-- The model calls (draft, judge, agent turns) are made in the tool, by one GPT-6 Luna client: Humanus's bilingual judge is a Python callable, and the
-- calls share the run's stored stages and its cost record (reported to the runner through model_usage).
--
-- The result is an unpublished version of the sibling lineage <story>--<language>, author AI, with no board stage: the translation the agent declared done,
-- with its provenance (findings shown, revisions, dismissals with reasons, summary). No translation is held or failed and no review request is raised.
-- It never publishes and never writes the English Story except the advice on stock phrasing it shares with the English.
--
-- Register (from the site repository, or this one):
--   papyrus procedures register --file procedures/newsroom/story_localize.tac --key <site>.story-localize --dry-run --json
-- Specs: features_backend/translation/story-localize.feature and procedures/newsroom/tests/test_story_localize.py (this file through Tactus, models faked).

Toolset "papyrus_localize_story" {
    type = "plugin",
    modules = {"papyrus_newsroom.tactus_tools"}
}

Procedure {
    input = {
        story = field.string{required = true, description = "Primary Story lineage id"},
        language = field.string{required = true, description = "BCP 47 tag of the language to translate into (es-419, zh-Hans)"},
        ceiling_usd = field.number{default = 0, description = "A cap on this run's model spend; 0 leaves it to the learned prediction band"},
        source_version = field.number{default = 0, description = "The source version this run is for; 0 is the published one"},
        run_key = field.string{default = ""},
        automation_id = field.string{default = ""},
        procedure_key = field.string{default = ""}
    },
    output = {
        story = field.string{required = true},
        language = field.string{required = true},
        version = field.string{required = true},
        reason = field.string{required = true, description = "The agent's summary of the saved translation, or why the run waits"},
        outcome = field.string{required = true},
        published = field.boolean{required = true},
        rounds = field.number{required = true, description = "Turns of the translator agent"},
        costUsd = field.number{required = true},
        sourceCharacters = field.number{required = true},
        imagesWithText = field.number{required = true, description = "Figures or the cover that hold words and have no variant in this language yet; advice only, localizing a picture is optional"}
    },
    function(input)
        local localize = Tool.get("papyrus_localize_story")
        local result = localize({story = input.story, language = input.language, ceiling_usd = input.ceiling_usd, source_version = input.source_version, automation_id = input.automation_id, procedure_key = input.procedure_key})
        return {
            story = result.story,
            language = result.language,
            version = result.version,
            reason = result.reason,
            outcome = result.outcome,
            published = result.published,
            rounds = result.rounds,
            costUsd = result.costUsd,
            sourceCharacters = result.sourceCharacters,
            imagesWithText = result.imagesWithText
        }
    end
}
