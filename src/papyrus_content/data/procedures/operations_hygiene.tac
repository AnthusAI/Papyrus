-- papyrus-procedure-kind: operations_hygiene
-- The operations hygiene sweep (PPY-50445c): the daily agent that makes a silent failure loud.
--
-- It sends again the wake of every Overdue record with the key its own timer used, raises one flag for each dead-letter queue that holds a wake and one for a failed deploy, counts the
-- runs whose outcome is unknown, and ends with one line for Today: clean, or what needs a person. It reads, writes flags and re-sends wakes, and nothing else: it never retries a
-- deploy, never purges a cache and never touches an AWS resource but to read it. It calls no model. The run ends `nothing` (clean) or `asked` (needs_a_person).
-- Specs: features_backend/agents/operations-hygiene.feature

Toolset "papyrus_operations_hygiene" {
    type = "plugin",
    modules = {"papyrus_newsroom.tactus_tools"}
}

Procedure {
    input = {},
    output = {
        summary = field.string{required = true, description = "One line: clean, or what needs a person"},
        result = field.object{required = true, description = "What the sweep found and what it flagged"},
        run_outcome = field.string{description = "nothing when clean, asked when something needs a person; the runner records it"},
        run_outcome_reason = field.string{description = "clean or needs_a_person"}
    },
    function(input)
        local sweep = Tool.get("papyrus_operations_hygiene")
        local result = sweep({})
        return {summary = result.summary, result = result.result, run_outcome = result.run_outcome, run_outcome_reason = result.run_outcome_reason}
    end
}
