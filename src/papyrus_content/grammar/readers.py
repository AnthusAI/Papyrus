"""The ``papyrus readers`` commands: reader proposals, the votes on them and the reader feedback (PPY-e509d3, docs/reader-steering.md).

``readers`` takes in the old ``proposals`` group (a top-level ``proposals`` next to ``knowledge proposals`` invited mistakes) and ``reader feedback export``. Every command passes
the words after it, unparsed, to the function it always ran. The editor commands need an editor or admin session (``papyrus login``); an operator with AWS credentials
(``papyrus --auth iam``) can only file a proposal, move a draft to steering or decline it, and publish.
"""
from ..command_registry import CLI_ANY, Former, Group
from ._wrapped import wrapped

GROUP = Group("readers", "Knowledge & Distribution", "Reader proposals, the votes on them and reader feedback.", ("Proposals", "Decide", "Votes", "Publish & Export"), cli_migrated=True)

_PROPOSALS = "proposals_commands:"
_EDITORS = "Editors and admins only."

VERBS = (
    wrapped("readers", "file-proposal", f"{_PROPOSALS}file_proposal", "Proposals", "File a proposal readers can vote on.",
            "Usage: --kind KIND --title TEXT (--body TEXT | --body-file FILE) [--summary LINE] [--target TYPE:ID ...] [--signals N --source TEXT] [--json]. A proposal starts as a draft; "
            "--help lists the kinds.",'--kind rename --title "Rename the topic" --body-file proposal.md --target concept:agents', lane=CLI_ANY, writes=True),
    wrapped("readers", "list-proposals", f"{_PROPOSALS}list_proposals_command", "Proposals", "List proposals, newest first.",
            "Usage: [--state STATE] [--json]. Reading proposals needs an editor or admin session.", "--state editor_review", lane=CLI_ANY, writes=False),
    wrapped("readers", "show-proposal", f"{_PROPOSALS}show_proposal", "Proposals", "Read one proposal with its history and flags.",
            "Usage: PROPOSAL_ID [--json]. Prints its state, kind, title, pins and holds, vote exclusions, reasons an editor should look, targets and history, then its text.", "proposal-1", lane=CLI_ANY, writes=False),
    wrapped("readers", "move-proposal", f"{_PROPOSALS}move_proposal", "Proposals", "Move a proposal to another state.",
            "Usage: PROPOSAL_ID --to STATE [--reason TEXT] [--result approved|declined] [--json]. An operator may only move a draft to steering or declined.", "proposal-1 --to in_steering", lane=CLI_ANY, writes=True),
    wrapped("readers", "approve-proposal", f"{_PROPOSALS}approve_proposal", "Decide", "Approve a proposal that is in editor review.",
            f"Usage: PROPOSAL_ID [--reason TEXT] [--json]. {_EDITORS}", "proposal-1", lane=CLI_ANY, writes=True),
    wrapped("readers", "decline-proposal", f"{_PROPOSALS}decline_proposal", "Decide", "Decline a draft or a proposal in editor review.",
            f"Usage: PROPOSAL_ID [--reason TEXT] [--json]. {_EDITORS}", "proposal-1 --reason \"Out of scope\"", lane=CLI_ANY, writes=True),
    wrapped("readers", "override-proposal", f"{_PROPOSALS}override_proposal", "Decide", "Decide against the community's vote, with a public reason.",
            f"Usage: PROPOSAL_ID --result approved|declined --reason TEXT [--json]. The reason is public. {_EDITORS}", "proposal-1 --result declined --reason \"Too broad\"", lane=CLI_ANY, writes=True),
    wrapped("readers", "pin-proposal", f"{_PROPOSALS}pin_proposal", "Decide", "Pin a proposal so it is shown first.", f"Usage: PROPOSAL_ID [--json]. {_EDITORS}", "proposal-1", lane=CLI_ANY, writes=True),
    wrapped("readers", "unpin-proposal", f"{_PROPOSALS}unpin_proposal", "Decide", "Unpin a proposal.", f"Usage: PROPOSAL_ID [--json]. {_EDITORS}", "proposal-1", lane=CLI_ANY, writes=True),
    wrapped("readers", "hold-proposal", f"{_PROPOSALS}hold_proposal", "Decide", "Hold a proposal so it cannot move.", f"Usage: PROPOSAL_ID [--json]. A held proposal cannot move. {_EDITORS}", "proposal-1", lane=CLI_ANY, writes=True),
    wrapped("readers", "release-proposal", f"{_PROPOSALS}release_proposal", "Decide", "Release a held proposal.", f"Usage: PROPOSAL_ID [--json]. {_EDITORS}", "proposal-1", lane=CLI_ANY, writes=True),
    wrapped("readers", "exclude-votes", f"{_PROPOSALS}exclude_votes", "Votes", "Leave a group of votes out of a proposal's count.",
            f"Usage: PROPOSAL_ID --rule new-accounts-24h [--json]. Prints the exclusion id that restore-votes takes. {_EDITORS}", "proposal-1 --rule new-accounts-24h", lane=CLI_ANY, writes=True),
    wrapped("readers", "restore-votes", f"{_PROPOSALS}restore_votes", "Votes", "Count the votes an exclusion left out again.",
            f"Usage: PROPOSAL_ID --exclusion EXCLUSION_ID [--json]. readers show-proposal lists a proposal's exclusions. {_EDITORS}", "proposal-1 --exclusion exclusion-1", lane=CLI_ANY, writes=True),
    wrapped("readers", "list-vote-alerts", f"{_PROPOSALS}list_vote_alerts", "Votes", "List proposals whose votes need an editor's look.",
            f"Usage: [--json]. Vote spikes, new-account surges, and where the community and the AI disagree. They are kept private and never published. {_EDITORS}", lane=CLI_ANY, writes=False),
    wrapped("readers", "publish-proposals", f"{_PROPOSALS}publish_proposals", "Publish & Export", "Run the reader snapshot that publishes the proposals.",
            "Usage: [--json]. Asks the site to run the reader snapshot. It writes the public proposal files only when the site sets proposals.publish; otherwise proposals stay private.", lane=CLI_ANY, writes=True),
    wrapped("readers", "export-feedback", "reader_commands:reader_feedback_export", "Publish & Export", "Export reader comments and their ratings as JSON Lines.",
            "Usage: [--since ISO_TIME] [--out FILE]. Reader comments and the ratings they explain, as JSON Lines for the Cyclotron loop. It reads only.", "--since 2026-12-01T00:00:00Z --out feedback.jsonl", lane=CLI_ANY, writes=False),
)

FORMER = (
    Former("proposals", (), "is gone. Its commands are papyrus readers file-proposal, list-proposals, show-proposal, move-proposal, approve-proposal, decline-proposal, "
           "override-proposal, pin-proposal, unpin-proposal, hold-proposal, release-proposal, exclude-votes, restore-votes, list-vote-alerts and publish-proposals."),
    Former("proposals create", ("readers file-proposal",)), Former("proposals list", ("readers list-proposals",)), Former("proposals show", ("readers show-proposal",)),
    Former("proposals transition", ("readers move-proposal",)), Former("proposals approve", ("readers approve-proposal",)), Former("proposals decline", ("readers decline-proposal",)),
    Former("proposals override", ("readers override-proposal",)), Former("proposals pin", ("readers pin-proposal",)), Former("proposals unpin", ("readers unpin-proposal",)),
    Former("proposals hold", ("readers hold-proposal",)), Former("proposals release", ("readers release-proposal",)), Former("proposals exclude-votes", ("readers exclude-votes",)),
    Former("proposals undo-exclusion", ("readers restore-votes",)), Former("proposals needs-a-look", ("readers list-vote-alerts",)),
    Former("proposals publish", ("readers publish-proposals",)),
    Former("reader", (), "is gone. Reader feedback is papyrus readers export-feedback; the proposal commands are under papyrus readers."),
    Former("reader feedback", ("readers export-feedback",)),
)
