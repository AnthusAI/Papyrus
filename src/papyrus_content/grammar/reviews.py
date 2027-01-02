"""The ``papyrus reviews`` commands: requests for a person's judgment, and the answers (PPY-9ee137, PPY-50ce3b)."""
from ._wrapped import wrapped
from .knowledge import _options, _choice
from ..command_registry import OPERATOR_WRITE, Group, Verb, RID, PAGE_HELP

GROUP = Group("reviews", "Daily & Discovery", "Requests for a person's judgment, and the answers.", ("Discover", "Decide", "Raise & Route"), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("reviews:list", "reviews", "list", "Discover", "List review requests: all of a state or kind, or those about one record.",
         "List the review requests raised about the record named by --subject-type and --subject-id. An editor or admin of the site, who sees every open review on Today, may leave both out to list the site's requests, newest first (--state open lists what waits; --kind flag the flags). --state and --mode narrow the list. --kind narrows by what raised it: flag, soft-review "
         "or hard-gate (the review's mode), publish-approval (the requests that wait for a person to approve publishing, which need no subject), or handoff, which lists the handoffs "
         "(requests to an agent for work) on the Story named by --subject-type story and --subject-id, in place of reviews. --kind and --mode are not given together. On the command line, "
         "--raised-by lists every review request the named person or agent raised, with no subject needed. " + PAGE_HELP,
         ("papyrus reviews list --subject-type story --subject-id story-1 --state open", "papyrus reviews list --kind publish-approval --state open"), cli_flags={"raisedBy": "raised-by"}, view="queue"),
    Verb("reviews:show", "reviews", "show", "Discover", "Read one review request with its revision.",
         "Read a review request. The revision it prints is what reviews answer must quote.", ("papyrus reviews show review-5",), positionals=(RID,)),
    Verb("reviews:answer", "reviews", "answer", "Decide", "Answer a review request.",
         "Answer a review request with --decision. --revision is the one reviews show printed; a stale one is refused as a stale revision, so read the review again and retry. --feedback explains "
         "the decision to the requester, and --steer gives guidance for later work. The answer is recorded under your name when you are a person "
         "and as an agent when you are one. An agent that answers for a person gives --on-instruction-of (their name) and --quote (their words): a knowledge run's plan "
         "needs a person's accept and counts an agent's approval only with both.",
         ('papyrus reviews answer review-5 --revision 2026-12-07T10:00:00Z --decision approve --feedback "Ready"',), positionals=(RID,), flags={"expectedRevision": "revision"}),
    Verb("reviews:reopen", "reviews", "reopen", "Decide", "Put an answered hard gate back to waiting.",
         "Reopen a knowledge run's plan (the hard gate that holds its wiki pages) that was answered, withdrawn or timed out (a wrong answer, or a plan wrongly rejected), so it can be answered again. A person reopens any of them. "
         "An agent reopens only such a plan that an agent's approval closed without a person's name and words, and gives --on-instruction-of and --quote for the person it acts for; it never reopens "
         "what a person answered or an explicit reject. The answer it replaces stays in the request's history; --note says why.",
         ('papyrus reviews reopen review-5 --note "Ryan accepts the plan; the first answer was an agent\'s"',), positionals=(RID,)),
)


_EXAMPLE_FLAGS = {
    "raise": "--subject-type story --subject-id story-1 --mode soft_review --reason \"Check the dates\"", "withdraw": "--id review-5", "wait": "--id review-5", "list-steering": "--all",
    "mark-applied": "--id review-5 --run run-123", "show-recipients": "--mode hard_gate", "set-recipients": "--scope site --roles editor,admin", "backfill-state-index": "",
    "list-submissions": "--kind form_submission --status open", "mark-submission-handled": "--message-id message-3 --dry-run",
}


def _command(words: str, function: str, stage: str, summary: str, help_text: str, *, lane: str, writes: bool, options: dict, required: tuple[str, ...] = ()) -> Verb:
    return wrapped("reviews", words, function, stage, summary, help_text, _EXAMPLE_FLAGS[words], lane=lane, writes=writes, options=options, required=required, note="")


_REVIEW = "review_requests:"
VERBS += (
    _command("raise", f"{_REVIEW}raise_command", "Raise & Route", "Raise a review request.",
             "Usage: --subject-type TYPE --subject-id ID --mode MODE (flag, soft followed by _review, or hard followed by _gate) --reason TEXT [--ask TEXT] [--raised-by NAME] [--deadline TIME | --deadline-days N] [--links JSON] [--id ID] "
             "[--wait [--poll-seconds N] [--max-wait-seconds N]].", lane=OPERATOR_WRITE, writes=True,
             options=_options(text="subject-type subject-id mode reason ask raised-by deadline links id", number="deadline-days poll-seconds max-wait-seconds", switch="wait json"),
             required=("subject-type", "subject-id", "mode", "reason")),
    _command("withdraw", f"{_REVIEW}withdraw_command", "Raise & Route", "Withdraw an open review request.", "Usage: --id REVIEW_ID [--note TEXT].", lane=OPERATOR_WRITE, writes=True,
             options=_options(text="id note", switch="json"), required=("id",)),
    _command("wait", f"{_REVIEW}wait_command", "Raise & Route", "Wait for a review request to be answered.", "Usage: --id REVIEW_ID [--poll-seconds N] [--max-wait-seconds N].", lane=OPERATOR_WRITE, writes=False,
             options=_options(text="id", number="poll-seconds max-wait-seconds", switch="json"), required=("id",)),
    _command("list-steering", f"{_REVIEW}list_steering_command", "Raise & Route", "List the steering that answers gave and nothing has applied yet.", "Usage: [--raised-by NAME] [--all] [--json].", lane=OPERATOR_WRITE, writes=False,
             options=_options(text="raised-by", switch="all json")),
    _command("mark-applied", f"{_REVIEW}mark_applied_command", "Raise & Route", "Record that a run applied an answer's steering.", "Usage: --id REVIEW_ID --run RUN_ID.", lane=OPERATOR_WRITE, writes=True,
             options=_options(text="id run", switch="json"), required=("id", "run")),
    _command("show-recipients", f"{_REVIEW}show_recipients_command", "Raise & Route", "Show who is told about a review.", "Usage: [--mode MODE] [--automation ID]. It reads only.", lane=OPERATOR_WRITE, writes=False,
             options=_options(text="mode automation", switch="json")),
    _command("set-recipients", f"{_REVIEW}set_recipients_command", "Raise & Route", "Set who is told about reviews.", "Usage: --scope SCOPE [--key KEY] [--roles ROLE,ROLE] [--emails ADDRESS,ADDRESS].", lane=OPERATOR_WRITE, writes=True,
             options=_options(text="scope key roles emails", switch="json"), required=("scope",)),
    _command("backfill-state-index", f"{_REVIEW}backfill_state_index_command", "Raise & Route", "Write the state key on review requests that predate the state index.",
             "Usage: [--apply]. Run once, after the deploy that adds the index; a dry run unless --apply.", lane=OPERATOR_WRITE, writes=True,
             options=_options(switch="apply json")),
    _command("list-submissions", "form_submissions_commands:messages_list", "Raise & Route", "List the form submissions readers sent.", "Usage: --kind KIND [--status open|handled|all] [--form ID] [--limit N] [--json].", lane=OPERATOR_WRITE, writes=False,
             options=_options(text="kind form", whole="limit", switch="json", status=_choice("open", "handled", "all")), required=("kind",)),
    _command("mark-submission-handled", "form_submissions_commands:messages_handle", "Raise & Route", "Mark a form submission handled.",
             "Usage: --message-id ID [--note TEXT] [--author-label NAME] [--dry-run]. It needs operator credentials: the Message model is append-only for editors.", lane=OPERATOR_WRITE, writes=True,
             options=_options(text="message-id note author-label", switch="dry-run json"), required=("message-id",)),
)

