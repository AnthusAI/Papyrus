"""The ``papyrus files`` commands: ask a person for a file the agent could not fetch (PPY-c08b0b)."""
from ..command_registry import Group, Verb

GROUP = Group("files", "Editorial & Visuals", "Ask a person for a file you could not fetch.", ("Make",), cli_migrated=True)

VERBS: tuple[Verb, ...] = (
    Verb("files:request", "files", "request", "Make", "Ask the person for a file you could not fetch.",
         "Run this when you cannot fetch a picture (behind a sign-in, on the person's computer, in a chat attachment) instead of asking for a workaround. --purpose says in a sentence what "
         "the file is for, which the person sees. --accept lists the kinds you can take (comma list); image and pdf are accepted (a pdf by itself, for a Reference, with no image type), and text is refused as not built yet. "
         "--story or --reference says what the picture is for, and --image-type names its image type (images style resolve lists them). It reads and writes nothing and takes no upload "
         "slot: in a host that draws the Papyrus app the result is the upload view, where the person drops the file, gives its credit and you are told the candidate id (then run "
         "images candidates show and images apply); anywhere else the answer is the one line the person runs on the command line, images candidates create --file.",
         ('papyrus files request --purpose "The cover for the budget Story" --accept image --story story-1 --image-type cover-illustration',),
         view="upload", local=True),
)


def _request(result: dict, arguments: dict) -> list[str]:
    return [result["instruction"]]


TEXT_RENDERERS = {"files request": _request}
