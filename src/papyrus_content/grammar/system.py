"""The ``papyrus system`` commands: operator commands for the site itself.

Every verb here is an operator write and runs only on the command line with AWS credentials (``papyrus --auth iam system ...``); none is reachable from the
hosted tools. Keep this module append-only: several changes add their own verb.
"""
from ..command_registry import OPERATOR_WRITE, Group, Verb

GROUP = Group("system", "System & Navigation", "Operator commands for the site itself.", ("Operate",),
              sub_nouns={"search-document": "The derived document that stories and references list and search read."}, cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("", "system", "rebuild", "Operate", "Build the search document from the Stories and References that exist.",
         "Build the search document that stories list, stories search, references list and references search read. Run it once on a site after the deploy "
         "that adds the document, and again to repair it; the document is derived data, so a rebuild never loses anything. It previews by default and "
         "writes only with --write. --kind stories, references or all (the default) limits what is built; --corpus-key KEY[,KEY] limits the References to "
         "those corpora (the default is every corpus of the site); --no-text leaves out the captured text of References. Needs AWS credentials.",
         ("papyrus system search-document rebuild", "papyrus system search-document rebuild --kind stories --write"),
         sub_noun="search-document", lane=OPERATOR_WRITE, cli_function="search_document.cli:command"),
)

# The second words of ``system`` that the old dispatch still serves: none yet.
LEGACY_ROUTES: tuple[str, ...] = ()
