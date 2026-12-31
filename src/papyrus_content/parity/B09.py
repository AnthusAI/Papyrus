"""Work item B09, the part that needs no new right: ``knowledge runs publish``, moved onto the caller's own site sign-in.

The command imports a workstation run (clusters, Concepts and their links, read from the files Biblicus left on the workstation) into the site through the site's data API, as
the caller. The site already lets an admin's token write each of those rows, so the existing function runs unchanged on the caller's client through the adapter and no AWS
credential and no staff door is involved.

* The least role is admin: one call can create Concepts and links across the whole publication.
* A person on the command line names the run's files as they always did and the command reads them from disk. The hosted tools have no disk, so each file travels as the
  ``<name>Text`` argument of its flag (at most 1 MB each, the adapter's limit). A run with larger files goes from the command line.
* Without ``--apply`` it is a dry run on both surfaces and writes nothing.
* ``--amplify-outputs`` is gone, as from every moved verb: it runs on the site the caller is signed in to.
* ``--monitor-ledger`` is a file the command reads and then rewrites on the machine that holds it. A hosted call has no such machine, so it is refused there; without a ledger
  the import compares with what the site already holds and writes only what is missing, so a second run writes nothing twice.
* A hosted call runs one worker (``--parallel`` above 1 is refused): a worker thread opens a client of its own, and a hosted call has only the caller's.

The corpus verbs of the same item (``system corpora sync-from-cloud``, ``sync-to-cloud``, ``check-local``, ``bootstrap-worker``) are in ``B09_corpora.py``: they go through the admin door.
"""
from __future__ import annotations

from dataclasses import replace

from ..grammar.knowledge import VERBS as KNOWLEDGE_VERBS
from .adapter import MAX_FILE_BYTES, module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

PUBLISH_WORDS = "knowledge runs publish"
SIGN_IN_CHOOSING_FLAG = "amplify-outputs"
SECONDS_ON_THE_CONNECTOR = 24.0
FILES_OF_THE_RUN = {
    "identity": "identity",
    "trends": "trends",
    "entities": "entities",
    "monitorRecords": "monitor-records",
    "referenceDocuments": "reference-documents",
    "stopWords": "stop-words",
    "vocabulary": "vocabulary",
}
LEDGER_ARGUMENT = "monitorLedger"
WORKERS_ARGUMENT = "parallel"
HOSTED_WORKERS = 1


def _bound_a_hosted_publish(arguments: dict) -> None:
    from ..command_runner import InvalidArgument

    if arguments.get(LEDGER_ARGUMENT) is not None:
        raise InvalidArgument("--monitor-ledger is a file on your machine that the command reads and rewrites, so it is for the command line only. Leave it out: the import "
                              "compares with what the site already holds and writes only what is missing.", field=LEDGER_ARGUMENT)
    workers = arguments.get(WORKERS_ARGUMENT)
    if workers is not None and workers > HOSTED_WORKERS:
        raise InvalidArgument(f"--parallel may be {HOSTED_WORKERS} on the hosted tools. Run it from the command line to use more workers.", field=WORKERS_ARGUMENT)
    for name, spelling in FILES_OF_THE_RUN.items():
        text = arguments.get(f"{name}Text")
        if text is not None and len(text.encode("utf-8")) > MAX_FILE_BYTES:
            raise InvalidArgument(f"The text for --{spelling} is longer than {MAX_FILE_BYTES} bytes, too long for one hosted call. Run it from the command line, which reads "
                                  "the file from disk.", field=f"{name}Text")


def _moved_publish():
    old = {verb.words: verb for verb in KNOWLEDGE_VERBS if verb.cli_function}[PUBLISH_WORDS]
    verb = replace(old, options={name: rule for name, rule in old.options.items() if name != SIGN_IN_CHOOSING_FLAG},
                   help="Import a workstation run's clusters and Concepts into the site you are signed in to, as the site's admin. It is a dry run unless --apply is given. "
                        "On the command line --identity, --trends, --entities, --monitor-records, --reference-documents, --stop-words and --vocabulary name files on this "
                        "machine. On the hosted tools each file is sent as the text of its flag (for example --entities-text), at most 1 MB each, with one worker; a run "
                        "too large for one hosted call is finished by running it again (nothing is written twice) or from the command line.",
                   examples=("papyrus knowledge runs publish --entities entities.json --corpus-key shipped",
                             "papyrus knowledge runs publish --entities entities.json --corpus-key shipped --apply"))
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=ADMIN, file_inputs=FILES_OF_THE_RUN, scheduled_knowledge_run_needs_no_instruction=True), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        if getattr(staff, "through", None) != "cli":
            _bound_a_hosted_publish(arguments)
        return move.handler(staff, principal, **arguments)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved_publish(),))
