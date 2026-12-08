"""The ``papyrus references`` commands."""
from ..command_registry import Group, Verb, ID, QUERY, REV_FLAGS, PAGE_HELP, STALE

GROUP = Group("references", "Daily & Discovery", "Sources the newsroom has collected, to accept or reject.", ("Discover", "Curate"))

VERBS: tuple[Verb, ...] = (
    Verb("references:search", "references", "search", "Discover", "Find References by a phrase in the title or address.",
         f"Find current References whose title or source address contains the phrase, in any case. Each hit shows its id, version-id and revision, star rating, curation status and the Cyclotron's predicted accept probability. A search that runs out of time returns partial results with a next-token. {PAGE_HELP}",
         ('papyrus references search "climate bill" --limit 10',), positionals=(QUERY,)),
    Verb("references:show", "references", "show", "Discover", "Read one Reference with its version-id and revision.",
         "Read a current Reference: its title, source address, star rating, curation status and the Cyclotron's prediction. The version-id and revision it prints are what approve, reject and set-rating must quote.",
         ("papyrus references show ref-123",), positionals=(ID,)),
    Verb("references:decide", "references", "approve", "Curate", "Accept a Reference into the newsroom's sources.",
         f"Accept the Reference. {STALE} --note records why.",
         ('papyrus references approve ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Primary source"',), positionals=(ID,), flags=REV_FLAGS, fixed={"decision": "accept"}),
    Verb("references:decide", "references", "reject", "Curate", "Reject a Reference, with a reason.",
         f"Reject the Reference. {STALE} --note is the reason and is required.",
         ('papyrus references reject ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --note "Off topic"',), positionals=(ID,), flags=REV_FLAGS, fixed={"decision": "reject"}, required=("note",)),
    Verb("references:set-stars", "references", "set-rating", "Curate", "Rate a Reference from 1 to 5 stars.",
         f"Set a Reference's star rating. {STALE}",
         ("papyrus references set-rating ref-123 --version-id v-9 --revision 2026-12-07T10:00:00Z --stars 4",), positionals=(ID,), flags=REV_FLAGS),
)
