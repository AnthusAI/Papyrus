"""Work item A04: reference curation duplicates, predictions and reviews of curation, moved onto the caller's own sign-in.

Each verb runs the function it always ran, through the adapter, on the caller's client. Two verbs differ on purpose:

* ``references review-curation`` (which drops the duplicate spelling ``--reasonCode``, since ``--reason-code`` names the same tool argument) records the decision through the site's own review mutation, so the vote names the signed-in person (the older function wrote the
  Reference directly under a fixed label).
* ``references list-predictions`` reads a local steering config when asked for a corpus key; a hosted call has none, so it is refused rather than answered for every corpus.

An editor may run each verb whose reads and mutations the site already admits editors to. ``references review-classification`` deletes a rejected prediction's
``SemanticRelation`` row directly, which the site admits no editor to, so it is for the admin group.

``references merge-duplicate-identifiers`` stays in the ledger: its function always loads the local steering config, which a hosted call cannot have.
"""
from __future__ import annotations

from dataclasses import replace

from ..grammar import references as references_grammar
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

SIGNED_IN_REVIEW_FUNCTION = "papyrus_content.parity.A04:references_review_curation_as_signed_in_person"

LEAST_ROLE_OF_VERB = {
    "references list-duplicates": EDITOR,
    "references list-predictions": EDITOR,
    "references audit-relevance": EDITOR,
    "references review-curation": EDITOR,
    "references review-classification": ADMIN,
    "references retire-junk-suggestions": ADMIN,
    "references queue-predictions": ADMIN,
    "references queue-enrichment": ADMIN,
}

LOCAL_STEERING_ARGUMENTS_REFUSED_ON_THE_CONNECTOR = {"references list-predictions": ("corpusKey", "config")}


def references_review_curation_as_signed_in_person(flags: list[str]) -> None:
    from papyrus_newsroom import reference_actions

    from ..graphql_authoring import create_authoring_client
    from ..options import parse_options
    from ..reference_policy import normalize_reference_rejection_reason_code

    options = parse_options(flags)
    reference_id = options.get("reference") or options.get("reference-id")
    if not reference_id:
        raise ValueError("references review-curation requires --reference <id>.")
    if not options.get("action"):
        raise ValueError("references review-curation requires --action accept|reject|reopen|archive.")
    note = str(options.get("note") or "")
    reason_code = normalize_reference_rejection_reason_code(options.get("reason-code") or options.get("reasonCode"),
                                                            required=str(options.get("action")).lower() == "reject" and not note.strip())
    section = options.get("section") or options.get("section-id")
    if section is True:
        raise ValueError("--section requires a newsroom section id.")
    actor = options.get("actor")
    client, _ = create_authoring_client()
    review = reference_actions.review_reference_curation_as_signed_in_person(
        client.graphql, reference_id=str(reference_id), action=str(options["action"]), note=note, reason_code=reason_code or "",
        section_id=str(section or ""), agent_label="" if actor is None or actor is True else str(actor))
    print(f"references\treview-curation\t{review.get('referenceId')}\t{review.get('action')}\t{review.get('status')}\t{review.get('reasonCode') or ''}")


def _verb_named(words: str):
    return next(verb for verb in references_grammar.VERBS if verb.words == words)


def _refusing_local_steering(handler, words: str):
    refused = LOCAL_STEERING_ARGUMENTS_REFUSED_ON_THE_CONNECTOR.get(words, ())

    def run(staff, principal, **arguments):
        from ..command_runner import InvalidArgument

        if getattr(staff, "through", None) != "cli":
            for name in refused:
                if name in arguments:
                    raise InvalidArgument(f"--{name} is not available on the hosted tools: it reads a steering config kept on a person's own machine.", field=name)
        return handler(staff, principal, **arguments)

    return run


def _move(words: str):
    verb = _verb_named(words)
    if words == "references review-curation":
        verb = replace(verb, cli_function=SIGNED_IN_REVIEW_FUNCTION, options={name: rule for name, rule in verb.options.items() if name != "reasonCode"})
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=LEAST_ROLE_OF_VERB[words]))
    return replace(move, handler=_refusing_local_steering(move.handler, words))


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_move(words) for words in LEAST_ROLE_OF_VERB)
