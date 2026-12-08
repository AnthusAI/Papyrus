"""The ``papyrus images`` commands (PPY-9ee137): pictures made for Stories and the publication's visual style."""
from . import tolerant
from ..command_registry import Former, Group, Positional, Verb

GROUP = Group("images", "Editorial & Visuals", "Generated pictures, cover art and the publication's visual style.",
              ("Discover", "Make", "Choose & Apply", "Style"), cli_migrated=True)

ROUND = Positional("roundId", "round-id")
CANDIDATE = Positional("candidateId", "candidate-id")
GUARD = {"expectedCurrentVersionId": "version-id"}
SECTION = {"sectionId": "section"}
GENERATE_FLAGS = (
    "--story or --reference says what the picture is for; leave both out for a private round (ad assets, section art) that has nothing to apply. --use is cover, inline or social. "
    "--brief says what the picture should show: the publication's style rules are added for you. --image-type names a type from the style (inline pictures must name one; a cover "
    "or social card gets the default). --count asks for several (an agent gets one). --spread is variations (several takes of one type) or types (one take of each type). "
    "--image-types and --references take comma lists. --model, --accept-fallback and --speed are explained by images show-capabilities.")

VERBS: tuple[Verb, ...] = (
    Verb("images:show-capabilities", "images", "show-capabilities", "Discover", "Say which image models this site can use.",
         "Say which image models the site has approved, whether spending on pictures is approved, the ceilings and what was spent today. Run it before generate.",
         ("papyrus images show-capabilities",)),
    Verb("images:preview-prompt", "images", "preview-prompt", "Make", "Show what would be asked of the image model, and what it would cost.",
         f"Show exactly what would be asked of the image model for a brief, and what it would cost. Nothing is made and nothing is spent. {GENERATE_FLAGS}",
         ('papyrus images preview-prompt --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"',), flags=SECTION),
    Verb("images:generate", "images", "generate", "Make", "Make pictures from a brief in the publication's style.",
         f"Make pictures from a brief. This spends money, so the site's image guidelines must configure a model and approve spending; otherwise nothing is made. Read the round with images list-candidates. {GENERATE_FLAGS}",
         ('papyrus images generate --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar" --image-type cover-illustration',), flags=SECTION),
    Verb("images:list-candidates", "images", "list-candidates", "Discover", "List the pictures of a round and say whether they are done.",
         "Read a round of pictures: each picture's id, status and review state, and whether all are finished. Read one picture's full record with images show-candidate.",
         ("papyrus images list-candidates round-1",), positionals=(ROUND,)),
    Verb("images:show-candidate", "images", "show-candidate", "Discover", "Read one picture's record with a preview address.",
         "Read one picture's full record: model, size, cost, checks, prompt and review state. The preview address is short-lived and shows the picture itself.",
         ("papyrus images show-candidate candidate-1",), positionals=(CANDIDATE,)),
    Verb("images:select", "images", "select", "Choose & Apply", "Record a picture as the pick of its round.",
         "Record a picture as the pick. It changes no Story and is not approval: apply puts a picture on a Story. --reason says why this one.",
         ('papyrus images select candidate-1 --reason "Calmest of the four"',), positionals=(CANDIDATE,)),
    Verb("images:apply", "images", "apply", "Choose & Apply", "Put a generated picture on a Story or Reference.",
         "Copy a picture into the site's media and record where it came from. It never publishes. --story or --reference names what it goes on, --use says where, --alt is the alt text written by "
         "someone who has seen the picture (required; it must not repeat the brief). --version-id is the Story's current version-id from stories show; a stale one is refused. Without --reviewed "
         "(only a person may say it) the picture stays unreviewed and a review request is opened. --save false returns the change without saving a Story version.",
         ('papyrus images apply candidate-1 --story story-1 --use cover --alt "A filing cabinet with one drawer open" --version-id v-3',), positionals=(CANDIDATE,), flags=GUARD),
    Verb("images:discard", "images", "discard", "Choose & Apply", "Reject a picture, or a whole round.",
         "Reject one picture (give its id), or every open picture of a round (--round). The private file is deleted and the record stays. --reason is required.",
         ('papyrus images discard candidate-1 --reason "Wrong mood"', 'papyrus images discard --round round-1 --reason "Kept the placeholder"'), positionals=(CANDIDATE,), flags={"roundId": "round"}),
    Verb("images:resolve-style", "images", "resolve-style", "Style", "Show the style that applies to a Story, section and use.",
         "Show the style that would apply, with the layer every field came from. --use is required; --story or --reference and --section narrow it. A publication with no style gets a warning, not an error.",
         ("papyrus images resolve-style --story story-1 --use cover --image-type cover-illustration",), flags=SECTION),
    Verb("images:draft-style", "images", "draft-style", "Style", "Draft a starting visual style from the brand.",
         "Draft a starting style document from the site's brand, for an editor to correct and save. Nothing is saved. Save it with guidelines save-version --kind image.",
         ("papyrus images draft-style",)),
    Verb("images:add-style-example", "images", "add-style-example", "Style", "Add an example or avoid-this picture to the visual style.",
         "Add an uploaded picture to the style as an example (--kind exemplar) or an avoid-this picture (--kind negative), as a new style version. Upload the file first with images upload-picture. "
         "--version-id is the style's current version-id from guidelines show --kind image. --send-to-provider sends it to the image model as a style reference.",
         ('papyrus images add-style-example --attachment-id att-1 --kind exemplar --image-type cover-illustration --note "The calm we want" --reason "Cover from the containment story" --version-id v-4',), flags={**GUARD, "attachmentId": "attachment-id"}),
    Verb("images:remove-style-example", "images", "remove-style-example", "Style", "Remove an example picture from the visual style.",
         "Remove a picture from the style's examples, as a new style version. --image-type limits it to one image type; left out, it leaves every list that has it. --version-id is the style's current version-id.",
         ('papyrus images remove-style-example att-1 --reason "Too photographic" --version-id v-5',), positionals=(Positional("attachmentId", "attachment-id"),), flags=GUARD),
    Verb("images:upload-picture", "images", "upload-picture", "Style", "Upload an example picture from a file on this machine.",
         "Upload a PNG, JPEG or WebP file of up to 10 MB and print its attachment id, for add-style-example. --kind says whether it is an exemplar or a negative. Runs on the command line only.",
         ("papyrus images upload-picture ./calm.png --kind exemplar",), positionals=(Positional("path", "path"),)),
)

_NOT_BUILT = "is not built yet. Run papyrus images --help to see what is."
FORMER: tuple[Former, ...] = (
    Former("images capabilities", ("images show-capabilities",)),
    Former("images prompt", ("images preview-prompt",)),
    Former("images round", ("images list-candidates",)),
    Former("images show", ("images show-candidate",)),
    Former("images profile get", ("guidelines show",)), Former("images profile diff", ("guidelines diff",)),
    Former("images profile save", ("guidelines save-version",)), Former("images profile history", ("guidelines list-versions",)),
    Former("images profile resolve", ("images resolve-style",)), Former("images profile init", ("images draft-style",)),
    Former("images profile example add", ("images upload-picture", "images add-style-example")),
    Former("images profile example remove", ("images remove-style-example",)),
    *(Former(f"images {word}", (), _NOT_BUILT) for word in ("list", "brief", "search", "figure add", "retry", "iterate", "unapply", "review", "review-queue")),
)


@tolerant
def _candidate_lines(result: dict, arguments: dict) -> list[str]:
    lines = [f"round {result['roundId']}: {result.get('use', '')} {result.get('imageType', '')}".rstrip() + (" (done)" if result.get("done") else " (still making)")]
    lines += [f"  {item['id']}  {item['status']}  {item.get('reviewStatus', 'unreviewed')}" + (f"  {item['error']['message']}" if item.get("error") else "") for item in result["candidates"]]
    return lines


@tolerant
def _candidate_record(result: dict, arguments: dict) -> list[str]:
    row = result["candidate"]
    lines = [f"{row['id']}  {row['status']}  {row.get('imageType', '')}  {row.get('model', '')}  {row.get('width', '?')}x{row.get('height', '?')}  ${row.get('costUsd', 0)}"]
    if result.get("previewUrl"):
        lines.append(f"preview: {result['previewUrl']}")
    if row.get("selection"):
        lines.append(f"selected by {row['selection']['by']}: {row['selection']['reason']}")
    return lines


TEXT_RENDERERS = {"images list-candidates": _candidate_lines, "images show-candidate": _candidate_record}
