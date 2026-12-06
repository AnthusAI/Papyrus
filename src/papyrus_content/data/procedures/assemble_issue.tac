-- papyrus-procedure-kind: assemble_issue
-- The newsletter assembler agent's run for one wake (PPY-cb3cc9; definition src/papyrus_content/agent_definitions/core/assembler.yaml).
--
-- A Story's page going live (its Item record entering the published stage) and a published Story's rating changing reach this agent from the Item change feed,
-- through the site's wake queue, and from nowhere else. All of its wakes wait on ONE quiet-window timer (foldedBy: agent), so a burst of Stories is one run. The wake only
-- says that a Story changed: the run fills the coming issue of each periodic list whose working document is the Delivery from every Story that qualified since the list's last
-- sent issue, as the records are now. It never approves, locks, releases or sends an issue. At the rung observe it writes nothing but its run record.
--
-- It runs only on an agent's wake adopted as the responsibility "newsletter": `papyrus automations adopt --id assembler --responsibility newsletter`.
-- Specs: features_backend/announcements/newsletter-assembler-agent.feature, features_backend/announcements/newsletter-assembly.feature

Toolset "papyrus_assemble_issue" {
    type = "plugin",
    modules = {"papyrus_newsroom.tactus_tools"}
}

Procedure {
    input = {
        story = field.string{default = "", description = "The Story's lineage id from the wake that started the run; the run does not read it, it fills from every Story that qualified"},
        version = field.string{default = "", description = "The version row the change was made on, from the wake"},
        change = field.string{default = "", description = "stage_entered (the page went live) or rated, from the wake"},
        what = field.string{default = "", description = "What changed, as the wake key names it"},
        stage = field.string{default = "", description = "The stage the Story entered, from the wake"}
    },
    output = {
        summary = field.string{required = true, description = "One sentence for each list: what was added to its coming issue, what was left out, and why"},
        lists = field.array{required = true, description = "For each periodic list: its coming issue, the Stories added, left out with the reason, and taken out"},
        run_outcome = field.string{description = "nothing when no issue was written to; the runner records it"},
        run_outcome_reason = field.string{description = "why nothing was written"}
    },
    function(input)
        local assemble = Tool.get("papyrus_assemble_issue")
        local result = assemble({story = input.story, version = input.version, change = input.change, what = input.what, stage = input.stage})
        return {summary = result.summary, lists = result.lists, run_outcome = result.run_outcome, run_outcome_reason = result.run_outcome_reason}
    end
}
