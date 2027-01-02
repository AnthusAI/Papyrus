-- papyrus-procedure-kind: assign_section
-- The section agent's run for one wake (PPY-fa51b5; definition src/papyrus_content/agent_definitions/core/section.yaml).
--
-- One wake starts it: a Reference being accepted (the Reference change feed's accepted), through the site's wake queue. The wake only names the Reference; the run
-- re-reads it and decides its Section once with the site cyclotron's section selector. At a rung that allows it, and when the selector's confidence is at or above
-- the threshold learned from the site's approved Section proof, and the closest editor-filed References agree with its choice (PPY-f41e27, docs/reference-auto-section.md), it sets the Section through the site function's automatic lane. A Section a person set or cleared is
-- never changed. The run ends `acted` (set, or would set at a lower rung) or `nothing` with a reason such as no_learned_threshold, no_store, below_threshold, neighbours_disagree or
-- person_owns_section.
--
-- It is the same procedure on every site and runs only on an agent's wake adopted as the responsibility "section". The work is in the tool
-- (papyrus_content/section_on_accept.py).
-- Specs: features_backend/references/section-on-accept.feature

Toolset "papyrus_assign_section" {
    type = "plugin",
    modules = {"papyrus_newsroom.tactus_tools"}
}

Procedure {
    input = {
        change = field.string{default = "", description = "accepted (a Reference was accepted), from the wake"},
        what = field.string{default = "", description = "What changed, as the wake key names it"},
        subject = field.object{required = false, description = "The record the wake is about: kind Reference and its lineage id"}
    },
    output = {
        summary = field.string{required = true, description = "One sentence: the Section set or the reason none was"},
        result = field.object{required = true, description = "The Reference, the Section or the reason, the confidence and threshold, and the gate's answers"},
        run_outcome = field.string{description = "acted or nothing; the runner records it"},
        run_outcome_reason = field.string{description = "set, proposed, or the reason no Section was set"}
    },
    function(input)
        local assign = Tool.get("papyrus_assign_section")
        local subject = input.subject or {}
        local result = assign({change = input.change, what = input.what, subject_kind = subject.kind or "", subject_id = subject.id or ""})
        return {summary = result.summary, result = result, run_outcome = result.run_outcome, run_outcome_reason = result.run_outcome_reason}
    end
}
