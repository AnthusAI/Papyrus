"""The ``papyrus reviews`` commands."""
from ..command_registry import Group, Verb, RID, PAGE_HELP

GROUP = Group("reviews", "Daily & Discovery", "Requests for a person's judgment, and the answers.", ("Discover", "Decide"))

VERBS: tuple[Verb, ...] = (
    Verb("reviews:list", "reviews", "list", "Discover", "List review requests about one record.",
         f"List the review requests raised about the record named by --subject-type and --subject-id. --state and --mode narrow the list. {PAGE_HELP}",
         ("papyrus reviews list --subject-type Story --subject-id story-1 --state open",)),
    Verb("reviews:show", "reviews", "show", "Discover", "Read one review request with its revision.",
         "Read a review request. The revision it prints is what reviews answer must quote.", ("papyrus reviews show review-5",), positionals=(RID,)),
    Verb("reviews:answer", "reviews", "answer", "Decide", "Answer a review request.",
         "Answer a review request with --decision. --revision is the one reviews show printed; a stale one is refused as a stale revision, so read the review again and retry. --feedback explains the decision to the requester, and --steer gives guidance for later work.",
         ('papyrus reviews answer review-5 --revision 2026-12-07T10:00:00Z --decision approve --feedback "Ready"',), positionals=(RID,), flags={"expectedRevision": "revision"}),
)
