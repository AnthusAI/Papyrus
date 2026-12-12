"""`papyrus stories backfill-reference-links`: an operator backfill over the stories (Items) of a site."""

from __future__ import annotations

import json

from .graphql_authoring import create_authoring_client
from .options import normalize_string, parse_options, resolve_mutation_apply
from .story_from_reference import plan_reference_links
from .story_reporting import STORY_REFERENCE_ROLES, link_reference_to_story


def items_link_references(flags: list[str]) -> None:
    """papyrus stories backfill-reference-links --site KEY [--role consulted|cited|based_on] [--json] [--dry-run]

    Finds the stories whose text links to the ``sourceUri`` of a Reference of the site (addresses match after the tracking
    parameters, fragment, ``www.`` and trailing slash are dropped) and writes the missing links. A story that matches one
    Reference is ``based_on`` it; one that matches several cites them, unless ``--role`` says otherwise. The backend is the one
    ``PAPYRUS_GRAPHQL_ENDPOINT`` names, as for every command; ``--site`` names it in the output. Safe to repeat: a link that exists is left as it is."""
    options = parse_options(flags)
    site = normalize_string(options.get("site"))
    if not site:
        raise ValueError("stories backfill-reference-links requires --site <key>.")
    role = normalize_string(options.get("role"))
    if role and role not in STORY_REFERENCE_ROLES:
        raise ValueError(f"--role must be one of {', '.join(STORY_REFERENCE_ROLES)}.")
    apply = resolve_mutation_apply(options, "stories backfill-reference-links")
    client, _ = create_authoring_client()
    plan = plan_reference_links(client, role=role)
    wanted = [row for row in plan if not row["exists"]]
    if options.get("json"):
        print(json.dumps({"site": site, "mode": "write" if apply else "dry run", "links": plan}, indent=2))
    else:
        for row in plan:
            state = "exists" if row["exists"] else ("write" if apply else "would link")
            print("\t".join(["items", "link-references", site, row["itemId"], row["referenceId"], row["role"], state, row["sourceUri"]]))
    written = 0
    if apply:
        for row in wanted:
            link_reference_to_story(client, row["lineageId"], row["referenceId"], role=row["role"], actor="papyrus-cli")
            written += 1
    print(f"items\tlink-references\t{site}\t{len(plan)} match(es)\t{len(plan) - len(wanted)} already linked\t{written if apply else len(wanted)} {'written' if apply else 'would be written (dry run)'}")


def items_link_story_references(flags: list[str]) -> None:
    """papyrus stories link-references --file PAIRS.json [--json] [--dry-run]

    The operator's way to link Stories to the References they are based on, cited or consulted: the same link as ``papyrus stories references link`` (it
    calls the same ``link_reference_to_story``), for the operator lane that has no editor session. ``PAIRS.json`` is a list of ``{"story", "reference", "role",
    "note"?, "citationKey"?}``. Every pair is checked before any is written, with the editor path's own refusals (a Story or Reference that does not exist, a role
    that is not consulted, cited or based_on), and one refused pair stops the whole run with nothing written. A pair already linked in that role (or in
    ``based_on``, which is never weakened) is reported and left. Each write carries the declared provenance (PAPYRUS_PROVENANCE) and is attributed to it.
    Hosted tools cannot offer this: they act as one signed-in person's own token (one link at a time is ``stories_link_reference``); this runs on AWS credentials."""
    from .story_provenance import cli_declaration, editing_as
    from .story_reporting import BASED_ON, current_reference, latest_story_version, story_references

    options = parse_options(flags)
    path = normalize_string(options.get("file"))
    if not path:
        raise ValueError("stories link-references requires --file <pairs.json>.")
    apply = resolve_mutation_apply(options, "stories link-references")
    try:
        with open(path, encoding="utf-8") as handle:
            pairs = json.load(handle)
    except (OSError, ValueError) as error:
        raise ValueError(f"The pairs file {path} cannot be read: {error}") from error
    if not isinstance(pairs, list) or not pairs or not all(isinstance(pair, dict) for pair in pairs):
        raise ValueError("The pairs file must be a non-empty list of {story, reference, role} objects.")
    provenance = cli_declaration()
    actor = f"agent:{provenance.get('modelName') or provenance.get('agentProduct')}" if provenance["actorKind"] == "agent" else "person:papyrus-cli"
    client, _ = create_authoring_client()
    plan = []
    for number, pair in enumerate(pairs, 1):
        story, reference, role = (normalize_string(pair.get(key)) for key in ("story", "reference", "role"))
        if not (story and reference and role):
            raise ValueError(f"Pair {number} needs story, reference and role.")
        if role not in STORY_REFERENCE_ROLES:
            raise ValueError(f"Pair {number}: role must be one of {', '.join(STORY_REFERENCE_ROLES)}.")
        current = latest_story_version(client, story)   # raises "No story found ..." as the editor path does
        found = current_reference(client, reference)
        if found is None:
            raise ValueError(f"Pair {number}: Reference not found: {reference}")
        lineage = found.get("lineageId") or reference
        held = next((row["role"] for row in story_references(client, story) if row["referenceLineageId"] == lineage), None)
        exists = held == role or held == BASED_ON
        plan.append({"story": story, "reference": reference, "referenceLineageId": lineage, "role": role, "heldRole": held, "exists": exists,
                     "note": normalize_string(pair.get("note")), "citationKey": normalize_string(pair.get("citationKey")), "storyRow": current})
    written = 0
    for row in plan:
        state = "exists" if row["exists"] else ("write" if apply else "would link")
        if options.get("json") is None:
            print("\t".join(["stories", "link-references", row["story"], row["referenceLineageId"], row["role"], state]))
        if apply and not row["exists"]:
            with editing_as(provenance):
                link_reference_to_story(client, row["story"], row["reference"], role=row["role"], actor=actor, note=row["note"], citation_key=row["citationKey"])
            written += 1
    if options.get("json"):
        print(json.dumps({"mode": "write" if apply else "dry run", "provenance": provenance, "links": [{k: v for k, v in r.items() if k != "storyRow"} for r in plan]}, indent=2))
    print(f"stories\tlink-references\t{len(plan)} pair(s)\t{sum(1 for r in plan if r['exists'])} already linked\t{written if apply else sum(1 for r in plan if not r['exists'])} {'written' if apply else 'would be written (dry run)'}")

