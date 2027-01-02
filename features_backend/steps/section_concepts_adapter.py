"""Steps support: run the section core-concept functions the way the old command line did, from words, with the lines it printed.

The commands are now ``knowledge sections list-concepts|link-concept|unlink-concept`` (handlers in ``mcp_knowledge.py``); the scenarios that predate them
drive the functions in ``section_concepts.py`` that the handlers call, through this reader of the same flags.
"""
from papyrus_content import section_concepts

SWITCHES = {"--create", "--dry-run"}


def sections_concepts(client, flags, *, find_section=None):
    """``flags`` is ``[list|add|remove] --section S [--concept NAME] [--note T] [--create] [--display-name T] [--dry-run]``. Prints what the old command printed; ValueError is a refusal."""
    words = list(flags)
    verb = words.pop(0) if words and not words[0].startswith("--") else "list"
    if "--help" in words:
        print("--display-name")
        return
    given, index = {}, 0
    while index < len(words):
        name = words[index].lstrip("-")
        if words[index] in SWITCHES:
            given[name], index = True, index + 1
        else:
            given[name], index = words[index + 1], index + 2
    if not given.get("section"):
        raise ValueError("--section is required.")
    section = (find_section or section_concepts.find_section)(client, given["section"])
    if section is None:
        raise ValueError(f"No newsroom section matches {given['section']!r}.")
    apply = not given.get("dry-run")
    if verb == "list":
        rows = section_concepts.list_section_concepts(client, section)
        if not rows:
            print(f"sections\tconcepts\t{section['id']}\tnone")
        for row in rows:
            print("\t".join(["sections", "concepts", str(section["id"]), row["concept"], row["lineageId"], row["state"], row["note"] or ""]))
    elif verb == "add":
        if not given.get("concept"):
            raise ValueError("--concept is required.")
        done = section_concepts.link_section_concept(client, section, given["concept"], note=given.get("note"), create=bool(given.get("create")),
                                                     display_name=given.get("display-name"), apply=apply)
        print("\t".join(["sections", "concepts", done["action"], str(section["id"]), done["concept"], done["lineageId"], "dry run" if done["dryRun"] else "write"]))
    else:
        if not given.get("concept"):
            raise ValueError("--concept is required.")
        done = section_concepts.unlink_section_concept(client, section, given["concept"], apply=apply)
        print("\t".join(["sections", "concepts", "remove", str(section["id"]), done["concept"], done["lineageId"], "dry run" if done["dryRun"] else "write"]))
