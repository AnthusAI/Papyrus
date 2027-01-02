"""The ``papyrus procedures`` commands: the site's procedures (automations), their runs, the agents that run them, and the definitions the deploy applies (PPY-50ce3b).

The editorial verbs run on the hosted tools too; every verb here runs for an agent in a signed-in session as for the person. The Deploy verbs are command-line commands that pass the words after them, unparsed, to the function they always ran; ``--help`` on one prints the text here.
"""
from ._wrapped import wrapped
from .knowledge import _options
from ..command_registry import CLI_ANY, OPERATOR_WRITE, Group, Positional, Verb, RID

GROUP = Group("procedures", "Automation", "Procedures, their runs and agents.", ("Discover", "Run & Steer", "Deploy"), cli_migrated=True, sub_nouns={"runs": "Runs of a procedure.", "pauses": "The pauses procedure runs are waiting at.", "overdue": "Procedure runs that are overdue.", "runbook": "The generated runbook of an agent.", "evidence": "The evidence for raising an agent's rung."})

AGENT = Positional("agent", "agent")
RUN = Positional("run", "run")

VERBS: tuple[Verb, ...] = (
    Verb("procedures:list", "procedures", "list", "Discover", "List the site's procedures with their last run.",
         "List the site's procedures (automations): each one's id, title, procedure, responsibility, trigger, whether it is on, and its last run. It reads the site's own automation overview, "
         "so it is for editors and admins.", ("papyrus procedures list",)),
    Verb("procedures:show", "procedures", "show", "Discover", "Read one procedure.",
         "Read one procedure (automation) by its id: its trigger, input, limits, router link and last run.", ("papyrus procedures show daily-digest",), positionals=(RID,)),
    Verb("procedures:runs-list", "procedures", "list", "Discover", "List a procedure's recent runs.",
         "List a procedure's recent runs, newest first, with outcome, cost and the Story each touched, and the runs of the same procedure that another automation started. The site returns "
         "its ten most recent; --limit N (1 to 10) asks for fewer. For the runs of a job a person started, give job: and its kind.", ("papyrus procedures runs list daily-digest --limit 5", "papyrus procedures runs list job:catch-up"), positionals=(RID,), sub_noun="runs"),
    Verb("procedures:runs-show", "procedures", "show", "Discover", "Read one run, with what it wrote and its conduct.",
         "Read one run by its run id: status, outcome, cost, tools used, and what it wrote in order and in words. A run that did not complete, or whose agent does not list its writes, "
         "has none to show; a note says why. `conduct` is what the run asked the gate for and the answers (the refused ones apart), its writes by record and version, and what it would have done at "
         "the rung observe, the dry run.", ("papyrus procedures runs show run-123",), positionals=(RUN,), sub_noun="runs"),
    Verb("procedures:pauses-list", "procedures", "list", "Discover", "Show what is paused on the site.",
         "Show what is paused: the site and each agent the agent policy names, with who paused it, when and why. An admin reads the policy document.",
         ("papyrus procedures pauses list",), sub_noun="pauses"),
    Verb("procedures:runbook-show", "procedures", "show", "Discover", "Show an agent's runbook, or list the site's agents.",
         "Show one agent's runbook, generated from its definition, this site's agent policy and the operation table: what wakes it, its rung here and what that allows, what it may write and must never "
         "do, how to pause it, how to undo a run, what Outcome unknown means for it and who it asks. Name no agent to list the site's agents with their rungs. An admin reads the policy document. "
         "An admin reads the policy document.", ("papyrus procedures runbook show announce",), positionals=(RID,), sub_noun="runbook"),
    Verb("procedures:evidence-show", "procedures", "show", "Discover", "Show the evidence for raising an agent's rung.",
         "From the decisions people recorded on what the agent proposed: how many were accepted, changed or rejected, the agreement with its 95% interval, and whether it is ready to promote "
         "(the lower bound meets the target). For the rating agent, also the breakdown by direction and by section. --target SHARE sets the agreement to meet (default: the site's automatic-acceptance "
         "precision); --all-rungs counts every rung the agent has had. Reads only; a person raises the rung. An admin reads the policy document.",
         ("papyrus procedures evidence show rate",), positionals=(RID,), sub_noun="evidence"),
    Verb("procedures:run", "procedures", "run", "Run & Steer", "Start a run of a procedure now.",
         "Start a run of a procedure now (Run now). --input is a JSON object of the procedure's inputs; leave it out to use the automation's own input, which is refused when that input "
         "names an item placeholder. A disabled or unlinked procedure is refused with the reason. With --auth iam on the command line, --dry-run says what would start and starts nothing. "
         "A run spends the site's AI budget.", ('papyrus procedures run daily-digest --input \'{"day": "2026-12-07"}\'',), positionals=(RID,), cli_flags={"dryRun": "dry-run"}),
    Verb("procedures:wake", "procedures", "wake", "Run & Steer", "Wake an agent now for one subject.",
         "Wake the agent now for one subject: its latest wake for that subject goes on the site's wake queue again and runs once, re-reading the subject.",
         ('papyrus procedures wake fact-checker --subject story-1 --reason "New source arrived"',), positionals=(AGENT,)),
    Verb("procedures:redirect", "procedures", "redirect", "Run & Steer", "Redirect an agent for one subject.",
         "Redirect the agent for one subject: its latest wake for that subject goes on the queue again with your instruction (--say, or the body), which the run is given as steering "
         "as written. A paused agent starts nothing.",
         ('papyrus procedures redirect fact-checker --subject story-1',), positionals=(AGENT,), body="say"),
    Verb("procedures:overdue-wake", "procedures", "wake", "Run & Steer", "Wake now one Overdue record.",
         "Wake now one Overdue record that a follow-up timer wakes: a Delivery, or the deadline of a soft review (Today lists them). --record is Delivery or ReviewRequest. It is refused, "
         "sending nothing, when the record is not Overdue.",
         ('papyrus procedures overdue wake delivery-9 --record Delivery --reason "Timer missed"',), positionals=(RID,), sub_noun="overdue"),
    Verb("procedures:pause", "procedures", "pause", "Run & Steer", "Pause one agent, or every agent on the site.",
         "Pause one agent (name it) or every agent on the site (name none), with a reason: a new version of the agent policy with who, when and why. The runner reads the policy at the start "
         "of every run, so the next run starts nothing.", ('papyrus procedures pause fact-checker --reason "Wrong dates"',), positionals=(AGENT,)),
    Verb("procedures:resume", "procedures", "resume", "Run & Steer", "Resume one agent, or the site.",
         "Resume one agent or the site, with a reason, and send once each change wake the pause stopped; a timer's skipped ticks stay skipped.",
         ('papyrus procedures resume fact-checker --reason "Fixed"',), positionals=(AGENT,)),
    Verb("procedures:adopt", "procedures", "adopt", "Run & Steer", "Name the standing responsibility a procedure fills.",
         "Name the responsibility the procedure (automation) --id fills, so the runner enforces the agent policy for it. For the site's admin, or an agent in an admin's session. It sets no rung, so "
         "nothing starts until procedures set-rung. A procedure already adopted moves to another responsibility only with --from naming the one it has now. --on-instruction-of, --quote and "
         "--agent record who asked for it and in which words. --dry-run says what would change and writes nothing.",
         ("papyrus procedures adopt --id daily-digest --responsibility digest --dry-run", "papyrus procedures adopt --id daily-digest --responsibility improve --from research"),
         required=("id", "responsibility"), flags={"movingFrom": "from"}),
    Verb("procedures:set-rung", "procedures", "set-rung", "Run & Steer", "Set how far one agent may go on this site.",
         "Set the rung of the agent --id (procedures runbook show lists the agents), with a --reason: a new version of the agent policy that records who, when and why. For the site's admin, or an "
         "agent in an admin's session. A dry run unless --apply: one of the few commands that do not write by default (papyrus guide getting-started lists them). It prints the agent's policy entry "
         "before and after. Raising and lowering are the same command. Refused: a rung above the highest one the agent's definition uses, and the fully automatic one while a hard floor forbids it. --scope "
         "DIMENSION=VALUE sets the rung for that scope only, for example section=security or channel=linkedin; repeat it to narrow by more than one. On the command line --dir and --core name "
         "folders of definition files to check against, as procedures apply-definitions does; the hosted tools read the definitions the site's deploy registered.",
         ('papyrus procedures set-rung --id rate --rung propose --reason "Agreement is 94%"', 'papyrus procedures set-rung --id rate --rung propose --reason "Agreement is 94%" --apply',
          'papyrus procedures set-rung --id rate --rung propose --scope section=security --reason "Start with one section" --apply'),
         required=("id", "rung", "reason"), cli_flags={"dir": "dir", "core": "core"}, local_inputs=("dir", "core")),
    Verb("procedures:runs-undo", "procedures", "undo", "Run & Steer", "Undo what one run wrote.",
         "Undo one run: take back what it wrote where the records still stand as the run left them, leave alone what somebody changed since, and list what cannot be taken back (a sent email, "
         "a post) without touching it. Safe to run again; who and why are kept on the run record.",
         ('papyrus procedures runs undo run-123 --reason "Rated the wrong Stories"',), positionals=(RUN,), sub_noun="runs"),
)


_EXAMPLE_FLAGS = {
    "validate-definitions": "--dir papyrus-site-agents", "apply-definitions": "--dry-run", "sync-schedules": "--brand shipped --dry-run", "write-listeners": "--dry-run",
    "set-budget": "--amount 25 --period week --reason \"Busy month\"",
    "catch-up": "--agent copy-edit --subject story-1 --monitor hn --publication site", "seed-required": "--dry-run", "register": "--file procedures/digest.tac --key digest --dry-run", "check-wake-guard": "", "convert-run-bodies": "--dry-run", "execute-tactus": "--file digest.tac",
    "check-backend-node-scripts": "", "check-reference-action-contract": "", "create-automation": "--title \"Daily digest\" --procedure digest --dry-run",
    "update-automation": "--id daily-digest --enabled false --dry-run", "list-attention": "", "acknowledge-run": "--run run-123 --dry-run", "list-failed-runs": "--day 2027-01-01", "set-failed-runs-list": "--recipients editor@example.org --hour 7 --dry-run",
    "acknowledge-failed-runs": "--before 2027-01-01 --reason \"Failures of bugs fixed since\" --dry-run", "list-acknowledgements": "", "skip-trigger": "--monitor ttab --source 98956100-EXA_13 --reason \"Analyzed by a hand-started run\" --dry-run",
}


def _wrapped(words: str, function: str, summary: str, help_text: str, *, lane: str, writes: bool, options: dict, required: tuple[str, ...] = (), positionals: tuple = (),
             before_site_checks: bool = False) -> Verb:
    """A Deploy command: the words after it go, unparsed, to the function it always ran, once they match the flags declared here."""
    return wrapped("procedures", words, function, "Deploy", summary, help_text, _EXAMPLE_FLAGS.get(words, ""), lane=lane, writes=writes, before_site_checks=before_site_checks,
                   options=options, required=required, positionals=positionals, note="")


_DEFINITIONS = "agent_definitions.cli:"
VERBS += (
    _wrapped("validate-definitions", f"{_DEFINITIONS}validate_command", "Check a folder of agent definition files offline.",
             "Usage: --dir DIR [--core DIR]. Checks the definition files (one <id>.yaml each) with no network, sign-in or model: every line of the template filled, known operations and responsibilities, "
             "and a site that only adds to a core definition. Exits 2 when any is refused, naming each by definition and line.", lane=CLI_ANY, writes=False, before_site_checks=True, options=_options(text="dir core"), required=("dir",)),
    _wrapped("apply-definitions", f"{_DEFINITIONS}apply_command", "Apply the agent definitions to the site, as its deploy does.",
             "Usage: [--dir DIR] [--core DIR] [--root DIR] [--site-registry FILE] [--dry-run | --check]. Each definition becomes the registered copy on an automation named for it (created "
             "disabled when the site has none); one gone from Git is retired. It never writes the agent policy. --check exits 2 when anything differs from Git.", lane=OPERATOR_WRITE, writes=True, options=_options(text="dir core root site-registry", switch="dry-run check")),
    _wrapped("sync-schedules", f"{_DEFINITIONS}schedules_command", "Make the site's schedule group agree with the applied definitions.",
             "Usage: --brand BRAND [--entry NAME [--as-if-enabled]] [--dry-run | --check]. One scheduler entry for each switched-on agent that names a schedule, and none that no agent names. --check exits 2 on any difference.", lane=OPERATOR_WRITE, writes=True, options=_options(text="brand entry", switch="dry-run check as-if-enabled"), required=("brand",)),
    _wrapped("write-listeners", f"{_DEFINITIONS}listeners_command", "Write the site's listener index from the agent definitions.",
             "Usage: [--dir DIR] [--core DIR] [--root DIR] [--dry-run | --check]. One small document that says which agents listen for which change; the deploy writes it right after sync-schedules.", lane=OPERATOR_WRITE, writes=True, options=_options(text="dir core root", switch="dry-run check")),
    _wrapped("set-budget", f"{_DEFINITIONS}set_budget_command", "Set the site's AI budget, or one agent's budget for a run.",
             "Usage: --amount USD --period day|week|month --reason TEXT [--apply]; or --agent RESPONSIBILITY --per-run USD --reason TEXT [--apply]. Admin only, a person or an agent in an admin's session. A dry run unless --apply.",
             lane=CLI_ANY, writes=True, options=_options(text="period reason agent", number="amount per-run", switch="apply"), required=("reason",)),
    _wrapped("catch-up", "agent_catch_up:catch_up_command", "Send an agent the wakes it missed for one Story.",
             "Usage: --agent AGENT --subject STORY --monitor MONITOR --publication PUBLICATION [--send]. Builds the wakes the Item change feed would have sent for the Story as it stands now (its stage and each "
             "checklist step's state), keeps those the agent listens for, and with --send puts them on the wake queue under the feed's own keys, so a wake the agent already ran for is reported and not sent again. "
             "A dry run unless --send. A switched-off agent is refused.", lane=OPERATOR_WRITE, writes=True, options=_options(text="agent subject monitor publication", switch="send"), required=("agent", "subject", "monitor", "publication")),
    _wrapped("seed-required", "newsroom_commands:newsroom_seed_required_procedures", "Register the procedures every site needs.", "Takes the flags it always took.", lane=OPERATOR_WRITE, writes=True, options=_options(text="site-registry root", switch="dry-run check json")),
    _wrapped("register", "site_procedures:procedures_register", "Register a Tactus procedure file on the site.",
             "Usage: --file PATH.tac --key PROCEDURE_KEY [--root DIR] [--title TEXT] [--description TEXT] [--dry-run] [--json].", lane=OPERATOR_WRITE, writes=True, options=_options(text="file key root title description", switch="dry-run json"), required=("file", "key")),
    _wrapped("check-wake-guard", "wake_guard_check:procedures_check_wake_guard", "Check that every procedure that wakes an agent has its wake guard.", "Takes the flags it always took.", lane=OPERATOR_WRITE, writes=False, before_site_checks=True, options=_options(text="procedure-key request-id", switch="dry-run json"), required=("procedure-key",)),
    _wrapped("convert-run-bodies", "run_body_conversion:procedures_convert_run_bodies", "Move old run bodies to the stored form.", "Takes the flags it always took.", lane=OPERATOR_WRITE, writes=True, options=_options(switch="json")),
    _wrapped("execute-tactus", "papyrus.operator.group_commands:procedures_execute_tactus", "Run a Tactus procedure here.", "Takes the flags it always took.", lane=OPERATOR_WRITE, writes=True, options=_options(text="tactus file harness assignment-id assignment-item-json corpus-key research-mode", whole="max-evidence-items"), positionals=(Positional("tactus", "tactus"),)),
    _wrapped("check-backend-node-scripts", "policy_checks:check_backend_node_scripts", "Check the backend's Node scripts against the policy.", "Takes the flags it always took; it reads only.", lane=OPERATOR_WRITE, writes=False, before_site_checks=True, options={}),
    _wrapped("check-reference-action-contract", "policy_checks:check_reference_action_contract", "Check the Reference action contract.", "Takes the flags it always took; it reads only.", lane=OPERATOR_WRITE, writes=False, before_site_checks=True, options={}),
    _wrapped("create-automation", "automations:create_command", "Create an automation record.",
             "Takes the flags it always took (--title, --procedure, --trigger and the rest); it writes unless --dry-run is given.", lane=OPERATOR_WRITE, writes=True, options=_options(text="id title description procedure enabled input kind monitor publication config on-stage next-stage timeout-seconds max-concurrent max-hops serial-by", switch="dry-run json")),
    _wrapped("update-automation", "automations:update_command", "Change an automation record.", "Usage: --id AUTOMATION_ID and the fields to change; it writes unless --dry-run.", lane=OPERATOR_WRITE, writes=True, options=_options(text="id title description procedure enabled input kind monitor publication config on-stage next-stage timeout-seconds max-concurrent max-hops serial-by", switch="dry-run json"), required=("id",)),
    _wrapped("list-attention", "automations:list_attention_command", "List the runs that need a person.",
             "Usage: [--json]. The runs that failed or whose outcome is unknown and are not yet acknowledged, oldest first (one indexed read).", lane=CLI_ANY, writes=False, options=_options(switch="json")),
    _wrapped("acknowledge-run", "automations:acknowledge_command", "Take one run off the attention list.",
             "Usage: --run RUN_ID [--dry-run] [--json]. Clears its attention key; the run stays as history.", lane=CLI_ANY, writes=True, options=_options(text="run", switch="dry-run json"), required=("run",)),
    _wrapped("list-failed-runs", "failed_runs_list:list_failed_runs_command", "List one day's failed runs by cause, as the daily list says it.",
             "Usage: [--day YYYY-MM-DD] [--json]. Yesterday of the site by default. The failed runs of that day that still need a person, grouped by cause as Today groups them, with how many older ones wait. It reads only.",
             lane=CLI_ANY, writes=False, options=_options(text="day", switch="json")),
    _wrapped("set-failed-runs-list", "failed_runs_list:set_failed_runs_list_command", "Show or change the settings of the daily list of failed runs.",
             "Usage: [--enabled true|false] [--recipients a@example.org,b@example.org] [--hour 0-23] [--dry-run] [--json]. With no setting named it shows them. The list is off until a person switches it on, and it cannot be on with no recipients. The hour is an hour of the site's day.",
             lane=CLI_ANY, writes=True, options=_options(text="enabled recipients hour", switch="dry-run json")),
    _wrapped("acknowledge-failed-runs", "failed_runs_list:acknowledge_failed_runs_command", "Take every failed run before a date off the attention list.",
             "Usage: --before DATE --reason WHY [--dry-run] [--json]. Every failed run that finished before DATE (a date is the start of that day of the site) leaves the attention list, and a record keeps who, when, why, the groups by cause and each run id. A run whose outcome is unknown is never taken. Run it with --dry-run first.",
             lane=CLI_ANY, writes=True, options=_options(text="before reason", switch="dry-run json"), required=("before", "reason")),
    _wrapped("list-acknowledgements", "failed_runs_list:list_acknowledgements_command", "List the bulk acknowledgements of failed runs.",
             "Usage: [--id ID] [--json]. Each bulk acknowledgement the site keeps: who, when, why and how many; with --id, its groups by cause and every run it took. It reads only.",
             lane=CLI_ANY, writes=False, options=_options(text="id", switch="json")),
    _wrapped("skip-trigger", "automations:skip_trigger_command", "Close a monitor's waiting item so it is never started.",
             "Usage: --monitor ID --source SOURCE_ID --reason WHY [--procedure KEY] [--dry-run] [--json]. Only an item that is waiting, was refused or failed to start; a started or finished one is refused. Records who skipped it and why.",
             lane=CLI_ANY, writes=True, options=_options(text="monitor source reason procedure", switch="dry-run json"), required=("monitor", "source", "reason")),
)
