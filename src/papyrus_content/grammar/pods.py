"""The ``papyrus pods`` commands (PPY-6326a5): a folder of Markdown notes as a pod. They run on the command line only and pass the words after the verb to the pod commands."""
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, Group, Positional, Verb

GROUP = Group("pods", "Knowledge & Distribution", "A folder of Markdown notes as a pod: create, check and load.", ("Files", "Site"), cli_migrated=True)

_FILES = "Works on a folder of files on this machine: no sign-in and no site."


POD = Positional("pod", "pod")
POD_RULE = {"type": "string"}


def _pod(verb: str, stage: str, summary: str, help_text: str, function: str, examples: tuple[str, ...], *, writes: bool, before_site_checks: bool = False,
         options: dict, positionals: tuple[Positional, ...] = (POD,)) -> Verb:
    return wrapped("pods", verb, f"papyrus.pod.cli:{function}", stage, summary, help_text, examples=examples, lane=CLI_ANY, writes=writes, note="", before_site_checks=before_site_checks,
                   options={"pod": POD_RULE, **{name: {key: value for key, value in rule.items() if key != "required"} for name, rule in options.items()}}, positionals=positionals, required=("pod", *(name for name in options if options[name].get("required"))))


VERBS: tuple[Verb, ...] = (
    _pod("create", "Files", "Start a level 1 pod in a folder.",
         f"Write context.jsonld (the id base) and the generated papyrus.context.jsonld in the folder. Changes no note; refuses a folder that already has context.jsonld. {_FILES}",
         "create_command", ("papyrus pods create ./notes --id-base https://example.org/id/",), writes=False, before_site_checks=True,
         options={"id-base": {"type": "string", "required": True}, "namespace": {"type": "string"}}),
    _pod("generate-ids", "Files", "Print new permanent ids for notes.",
         f"Print new permanent ids, each the pod's id base and a random identifier (never made from a file name). Writes nothing. {_FILES}",
         "generate_ids_command", ("papyrus pods generate-ids ./notes 3",), writes=False, before_site_checks=True,
         options={"count": {"type": "integer", "minimum": 1}}, positionals=(POD, Positional("count", "n"))),
    _pod("check", "Files", "Report a pod's level and every problem.",
         f"Report a pod's level and every problem: ids, types, keys, links and the context files. Reads only; exits 1 when there is any problem. {_FILES}",
         "check_command", ("papyrus pods check ./notes",), writes=False, before_site_checks=True, options={}),
    _pod("build", "Files", "Refuses a pod that names a site; nothing is built.",
         f"Building a site from a pod is not part of papyrus pods yet: this refuses a pod that names a site and builds nothing. {_FILES}",
         "build_command", ("papyrus pods build ./notes",), writes=False, before_site_checks=True, options={}),
    _pod("load", "Site", "Load a pod's notes into a site as private newsroom data.",
         "Load a pod's notes into the signed-in site as private newsroom data under the pod's commit. In a pod with a site, a note whose front matter says stage: published is then "
         "published through the site's publish step, and every publish rule still applies. --dry-run shows the plan and writes nothing; --tenant names the tenant.",
         "load_command", ("papyrus pods load ./notes --dry-run",), writes=True, options={"dry-run": {"type": "boolean"}, "tenant": {"type": "string"}}),
)

