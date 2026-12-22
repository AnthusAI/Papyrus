"""The ``papyrus images`` commands (PPY-9ee137): pictures made for Stories and the publication's visual style."""
from dataclasses import replace

from . import tolerant
from ..command_registry import Group, Positional, Verb

GROUP = Group("images", "Editorial & Visuals", "Cover art and the publication's visual style.",
              ("Discover", "Make", "Choose & Apply", "Style"), cli_migrated=True, sub_nouns={"capabilities": "What the site may generate.", "prompt": "The prompt a generation would use.", "candidates": "The candidate pictures of a round.", "style": "The image style profile.", "examples": "Examples that teach the style profile.", "pictures": "Pictures kept for a Story.", "uploads": "Upload addresses for pictures."})

ROUND = Positional("roundId", "round-id")
CANDIDATE = Positional("candidateId", "candidate-id")
GUARD = {"expectedCurrentVersionId": "version-id"}
SECTION = {"sectionId": "section"}
GENERATE_FLAGS = (
    "--story or --reference says what the picture is for; leave both out for a private round (ad assets, section art) that has nothing to apply. --use is cover, inline or social. "
    "--brief says what the picture should show: the publication's style rules are added for you. --image-type names a type from the style (inline pictures must name one; a cover "
    "or social card gets the default). --count asks for several (an agent gets one). --spread is variations (several takes of one type) or types (one take of each type). "
    "--image-types and --references take comma lists. --model, --accept-fallback and --speed are explained by images capabilities show.")

VERBS: tuple[Verb, ...] = (
    Verb("images:capabilities-show", "images", "show", "Discover", "Say which image models this site can use.",
         "Say which image models the site has approved, whether spending on pictures is approved, the ceilings and what was spent today. Run it before generate.",
         ("papyrus images capabilities show",), sub_noun="capabilities"),
    Verb("images:prompt-preview", "images", "preview", "Make", "Show what would be asked of the image model, and what it would cost.",
         f"Show exactly what would be asked of the image model for a brief, and what it would cost. Nothing is made and nothing is spent. {GENERATE_FLAGS}",
         ('papyrus images prompt preview --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar"',), flags=SECTION, sub_noun="prompt"),
    Verb("images:generate", "images", "generate", "Make", "Make pictures from a brief in the publication's style.",
         f"Make pictures from a brief. This spends money, so the site's image guidelines must configure a model and approve spending; otherwise nothing is made. Every refusal is answered at once, before anything is made. The answer gives the round id with its pictures running: they are made in the background (by the site's runner over the connector, on your machine at a command line), so read the round with images candidates list until it is done; a picture that could not be made says why. --request-id is your own id for the request: the same id again gives the first round back and charges nothing more. {GENERATE_FLAGS}",
         ('papyrus images generate --story story-1 --use cover --brief "A locked filing cabinet with one drawer ajar" --image-type cover-illustration',), flags={**SECTION, "requestId": "request-id"}),
    Verb("images:candidates-list", "images", "list", "Discover", "List the pictures of a round and say whether they are done.",
         "Read a round of pictures: each picture's id, status and review state, and whether all are finished. Read one picture's full record with images candidates show.",
         ("papyrus images candidates list round-1",), positionals=(ROUND,), sub_noun="candidates"),
    Verb("images:candidates-show", "images", "show", "Discover", "Read one picture's record with a preview address.",
         "Read one picture's full record: model, size, cost, checks, prompt and review state. The preview address is short-lived and shows the picture itself.",
         ("papyrus images candidates show candidate-1",), positionals=(CANDIDATE,), sub_noun="candidates"),
    Verb("images:candidates-select", "images", "select", "Choose & Apply", "Record a picture as the pick of its round.",
         "Record a picture as the pick. It changes no Story and is not approval: apply puts a picture on a Story. --reason says why this one.",
         ('papyrus images candidates select candidate-1 --reason "Calmest of the four"',), positionals=(CANDIDATE,), sub_noun="candidates"),
    Verb("images:apply", "images", "apply", "Choose & Apply", "Put a candidate picture on a Story as its cover or an inline picture.",
         "Copy a candidate picture, and its dark twin, into the site's media and put it on the Story as a new draft version. It runs on the site with your sign-in alone and never publishes. "
         "--story names the Story, --use says cover or inline (a cover is set in the front matter only and adds no line to the text; an inline picture goes at the end of the first section unless --after-heading \"Heading text\" puts it right below that heading or --after-paragraph N after the Nth paragraph), --alt is the alt text written by someone who has seen the picture (required; it must not repeat the brief). --caption adds a caption. "
         "--version-id is the Story's current version-id from stories show; a stale one is refused and nothing changes. A third-party picture is applied with its credit, our own figure with none. "
         "Without --reviewed (only a person may say it) the picture stays unreviewed. To change a picture, apply another candidate; images unapply puts the earlier one back.",
         ('papyrus images apply candidate-1 --story story-1 --use cover --alt "A filing cabinet with one drawer open" --version-id v-3',
          'papyrus images apply candidate-2 --story story-1 --use inline --after-heading "What changed" --alt "A before and after table" --version-id v-4'), positionals=(CANDIDATE,), flags=GUARD),
    Verb("images:unapply", "images", "unapply", "Choose & Apply", "Take an applied picture off a Story.",
         "Take a picture put on a Story by images apply off again, as a newer version: a cover goes back to the one it replaced (or to no cover), an inline picture's line is taken out. "
         "--media-asset is the id the apply answer gave. --version-id is the Story's current version-id; --reason says why. It never publishes.",
         ('papyrus images unapply --story story-1 --media-asset media-asset-1 --reason "Wrong picture" --version-id v-4',), flags={**GUARD, "mediaAssetId": "media-asset"}),
    Verb("images:candidates-discard", "images", "discard", "Choose & Apply", "Reject a picture, or a whole round.",
         "Reject one picture (give its id), or every open picture of a round (--round). The private file is deleted and the record stays. --reason is required.",
         ('papyrus images candidates discard candidate-1 --reason "Wrong mood"', 'papyrus images candidates discard --round round-1 --reason "Kept the placeholder"'), positionals=(CANDIDATE,), flags={"roundId": "round"}, sub_noun="candidates"),
    Verb("images:style-resolve", "images", "resolve", "Style", "Show the style that applies to a Story, section and use.",
         "Show the style that would apply, with the layer every field came from. --use is required; --story or --reference and --section narrow it. A publication with no style gets a warning, not an error.",
         ("papyrus images style resolve --story story-1 --use cover --image-type cover-illustration",), flags=SECTION, sub_noun="style"),
    Verb("images:style-create", "images", "create", "Style", "Draft a starting visual style from the brand.",
         "Draft a starting style document from the site's brand, for an editor to correct and save. Nothing is saved. Save it with guidelines save-revision --kind image.",
         ("papyrus images style create",), sub_noun="style"),
    Verb("images:examples-create", "images", "create", "Style", "Add an example or avoid-this picture to the visual style.",
         "Add an uploaded picture to the style as an example (--kind exemplar) or an avoid-this picture (--kind negative), as a new style version. Upload the file first with images pictures create. "
         "--version-id is the style's current version-id from guidelines show --kind image. --send-to-provider sends it to the image model as a style reference.",
         ('papyrus images examples create --attachment-id att-1 --kind exemplar --image-type cover-illustration --note "The calm we want" --reason "Cover from the containment story" --version-id v-4',), flags={**GUARD, "attachmentId": "attachment-id"}, sub_noun="examples"),
    Verb("images:examples-delete", "images", "delete", "Style", "Remove an example picture from the visual style.",
         "Remove a picture from the style's examples, as a new style version. --image-type limits it to one image type; left out, it leaves every list that has it. --version-id is the style's current version-id.",
         ('papyrus images examples delete att-1 --reason "Too photographic" --version-id v-5',), positionals=(Positional("attachmentId", "attachment-id"),), flags=GUARD, sub_noun="examples"),
    Verb("images:uploads-create", "images", "create", "Make", "Ask for an upload address for one picture.",
         "Ask for a private upload address for one picture of a Story (--story) or Reference (--reference). Give the file's --filename, its --media-type (image/png, image/jpeg, image/gif, image/webp, "
         "image/avif or image/svg+xml), its length in --bytes and its --sha256. The answer has the address, the headers to send with it, and an upload id; the address is good for ten minutes and for "
         "exactly that length. PUT the file there, then add the candidate with images candidates create --upload. On the command line, images candidates create --file does all of this.",
         ("papyrus images uploads create --story story-1 --filename cover.png --media-type image/png --bytes 2097152 --sha256 0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a0f3a",),
         flags={"byteSize": "bytes"}, sub_noun="uploads"),
    Verb("images:candidates-create", "images", "create", "Make", "Bring a picture in as a candidate, with its dark twin and its credit.",
         "Bring a picture in as a candidate for a Story (--story) or Reference (--reference) under --image-type. Give --upload, the upload id from images uploads create after you put the file to its address; "
         "--dark-upload is the same picture for dark mode, in the same shape. --ours says the picture is ours; otherwise --credit is needed, with --licence and --source-url when you have them. The stored "
         "bytes are judged, not what you said: the type is read from them (PNG, JPEG, GIF, WebP, AVIF or SVG), the picture must decode and be within the size limits, and a file that fails is deleted and "
         "nothing is recorded. On the command line, --file and --dark-file (instead of --upload and --dark-upload) take the pictures from this machine and do the whole thing in one command, and "
         "--figure figure.json records a drawn figure (the pictures are then the figure's light and dark renderings). --url (and --dark-url) instead of --upload has the server fetch the picture "
         "from a web address: https only, public hosts only, every redirect checked, the size limit applied, no SVG, the type read from the bytes. A picture from an address always needs --credit "
         "(and --licence when you have it), and the address is recorded as its source, so --ours and --source-url do not go with it. --dry-run says what would be fetched and where the candidate would go, and fetches nothing.",
         ('papyrus images candidates create --story story-1 --image-type cover-illustration --upload picture-upload-... --ours',
          'papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png --dark-file cover.dark.png --ours',
          "papyrus images candidates create --story story-1 --image-type cover-photo --url https://images.example/a.jpg --credit 'Photo: A. Person'"),
         flags={"darkUpload": "dark-upload", "darkUrl": "dark-url", "dryRun": "dry-run"}, cli_flags={"file": "file", "darkFile": "dark-file", "figure": "figure"}, local_inputs=("file", "darkFile", "figure"), sub_noun="candidates"),
    Verb("images:pictures-create", "images", "create", "Style", "Upload an example picture from a file on this machine.",
         "Upload a PNG, JPEG or WebP file of up to 10 MB and print its attachment id, for add-style-example. --kind says whether it is an exemplar or a negative. Runs on the command line only.",
         ("papyrus images pictures create ./calm.png --kind exemplar",), positionals=(Positional("path", "path"),), sub_noun="pictures"),
)
# Every images command is picture work: it runs on the person's sign-in, never with AWS credentials (PPY-7ddedb, docs/operating-without-aws.md).
VERBS = tuple(replace(verb, sign_in_only=True) for verb in VERBS)

_NOT_BUILT = "is not built yet. Run papyrus images --help to see what is."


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


TEXT_RENDERERS = {"images candidates list": _candidate_lines, "images candidates show": _candidate_record}
