"""Which grammar commands the hosted tools function offers on one site: the words of every staff verb, minus what this site cannot serve.

The hosted function (``amplify/functions/mcp-tools/handler.py``) calls ``hosted_commands`` once per request and sets the result as
``StaffReads.available_commands``. Every set below is built with ``verb_words``, which refuses a phrase that is not a grammar verb, so a typo or a renamed
command fails when this module is imported. A new grammar command is offered by default; it is removed only by being named in a set here.
"""
from __future__ import annotations

from typing import Mapping

from .command_registry import PARITY, STAFF_COMMAND_WORDS, verb_words
from .tenancy import is_shared_stack
from .staff_system import SYSTEM_READ_COMMANDS, configured_system_commands
from .images import round_wake
from .staff_visuals import HOSTED_UNAVAILABLE_COMMANDS, IMAGE_ROUND_COMMANDS, VISUAL_COMMANDS

#: The Reference reads a tenant backend offers (with the commands below, only where it declares one publication).
REFERENCE_READS = verb_words("references show", "references search", "references list")
#: Accepting, rejecting and rating a Reference, offered only where the decision switch is on.
REFERENCE_DECISIONS = verb_words("references approve", "references reject", "references set-rating")
#: Rows with no tenant key: a tenant-scoped backend offers none of these unless it declares one publication, because only that declaration says the rows are the
#: backend's own. The decisions also need the decision switch.
TENANT_UNKEYED = (REFERENCE_READS | REFERENCE_DECISIONS
                  | verb_words("knowledge concepts show", "knowledge concepts search", "stories evidence list", "assignments list", "assignments show",
                               "reviews list", "reviews show", "reviews answer", "reviews reopen"))
#: Knowledge rows carry no tenant authorization.
KNOWLEDGE_COMMANDS = verb_words("knowledge proposals list", "knowledge proposals show", "knowledge proposals approve", "knowledge proposals reject",
                                "knowledge related list", "knowledge concepts adopt", "knowledge sections list", "knowledge sections show",
                                "knowledge sections create", "knowledge sections update", "knowledge sections list-concepts", "knowledge sections link-concept",
                                "knowledge sections unlink-concept", "knowledge relations list")
#: The Reference writes follow the decision switch.
REFERENCE_WRITES = verb_words("references create", "references clear-rating", "references set-section", "references concepts link", "references concepts unlink",
                              "references related link", "references uploads create", "references attach-pdf")
#: Merging Concepts moves rows the editor's session cannot: it is a command-line operator action. Saving a Story from a body file and a folder of pictures reads files on the
#: caller's machine, which a hosted tool has none of: there a picture comes in with images candidates create (an upload or an address) and goes on with images apply.
COMMAND_LINE_ONLY = verb_words("stories save-revision-from-files")
#: Served from the site's search document; offered only where the site has the document's bucket.
DISCOVERY_COMMANDS = verb_words("stories list", "stories search", "references list", "references search")
#: Answered from the search document alone. A shared stack keeps one document per tenant (search_document.document_prefix), so these read only the caller's
#: tenant's rows and are offered wherever the bucket is wired, though the Reference rows themselves carry no tenant key.
TENANT_DOCUMENT_SEARCH = verb_words("stories search", "references search")
#: References and Concepts carry no tenant key, so a tenant-scoped backend links and unlinks them only where it declares one publication.
STORY_LINKS = verb_words("stories references link", "stories references unlink", "stories concepts link", "stories concepts unlink")
#: A tenant backend never offers these (an Assignment has no tenant ownership key).
TENANT_NEVER = verb_words("assignments create", "assignments apply-research-packet")
#: Written by an editor's session only where the site turns the switch on.
STORY_DRAFTS = verb_words("stories save-revision")
STORY_PUBLISH_REQUESTS = verb_words("stories request-publish")
READ_TEXT = verb_words("references text show")

#: Every set this module names, for the test that each word is a grammar verb.
ALL_SETS = (REFERENCE_READS, REFERENCE_DECISIONS, TENANT_UNKEYED, KNOWLEDGE_COMMANDS, REFERENCE_WRITES, COMMAND_LINE_ONLY, DISCOVERY_COMMANDS, TENANT_DOCUMENT_SEARCH,
            STORY_LINKS, TENANT_NEVER, STORY_DRAFTS, STORY_PUBLISH_REQUESTS, READ_TEXT, HOSTED_UNAVAILABLE_COMMANDS, IMAGE_ROUND_COMMANDS, VISUAL_COMMANDS,
            SYSTEM_READ_COMMANDS)


def moved_reference_writes() -> frozenset[str]:
    """The Reference verbs a parity module moved that write: they follow the same switch as the other Reference writes (PAPYRUS_MCP_REFERENCE_SINGLE_TENANT)."""
    from .command_registry import BY_PATH

    return frozenset(words for words in PARITY.declarations if words.startswith("references ") and BY_PATH[tuple(words.split())].access == "write")


def hosted_commands(environ: Mapping[str, str], *, tenant: str | None, single_publication: bool, shared_stack: bool | None = None) -> frozenset[str]:
    """The words of the verbs this site's tools function runs. ``tenant`` is the backend's tenant key (None when it has none), or on a shared stack the
    caller's tenant; ``single_publication`` is its own declaration that it serves one publication (docs/multi-tenancy.md). ``shared_stack`` defaults to
    ``is_shared_stack()``."""
    available = set(STAFF_COMMAND_WORDS)
    # A backend with no tenant key serves one publication by construction; one that carries a tenant says so with its declaration. Where neither holds, a row
    # that has no tenant key cannot be shown to be this site's, so the commands that read or write such rows are not offered.
    owns_unkeyed_rows = not tenant or single_publication
    if not owns_unkeyed_rows or environ.get("PAPYRUS_MCP_STORY_PUBLISH_REQUEST_ENABLED") != "true":
        available -= STORY_PUBLISH_REQUESTS
    if environ.get("PAPYRUS_MCP_STORY_DRAFT_ENABLED") != "true":
        available -= STORY_DRAFTS
    reference_decisions = environ.get("PAPYRUS_MCP_REFERENCE_SINGLE_TENANT") == "true"
    if tenant:
        # A tenant-scoped backend offers the Reference commands (read, decide, rate) only when it declares one publication, and decisions also need the switch
        # (PPY-427b05, PPY-f02343). Nothing else that has no tenant key is offered unless it declares one publication.
        reference_decisions = reference_decisions and single_publication
        if not single_publication:
            available -= TENANT_UNKEYED
    if not reference_decisions:
        available -= REFERENCE_DECISIONS
    elif tenant:
        available |= REFERENCE_DECISIONS
    available -= COMMAND_LINE_ONLY
    if tenant and not single_publication:
        available -= KNOWLEDGE_COMMANDS | READ_TEXT | REFERENCE_WRITES
    if not reference_decisions:
        available -= REFERENCE_WRITES | moved_reference_writes()
    elif tenant:
        available |= REFERENCE_WRITES
    if tenant:
        available -= TENANT_NEVER
    if not owns_unkeyed_rows:
        available -= STORY_LINKS
    available -= HOSTED_UNAVAILABLE_COMMANDS
    if round_wake.wiring_problem(environ):
        available -= IMAGE_ROUND_COMMANDS   # a site that cannot hand a round to its background runner makes no pictures here
    if tenant and not single_publication:
        available -= VISUAL_COMMANDS   # guideline and candidate rows need a one-publication backend
    available -= SYSTEM_READ_COMMANDS - configured_system_commands(environ)
    on_shared_stack = is_shared_stack() if shared_stack is None else shared_stack
    if on_shared_stack and tenant and environ.get("PAPYRUS_SEARCH_DOCUMENT_BUCKET"):
        available |= TENANT_DOCUMENT_SEARCH   # the caller's tenant's own document
    available -= PARITY.withheld_words(shared_stack=on_shared_stack, tenant=tenant, single_publication=single_publication)   # a moved verb's own declaration of where it is offered
    return frozenset(available)
