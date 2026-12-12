"""The ``papyrus videos`` commands: render a narrated video from an article and attach it (PPY-e509d3).

Each command passes the words after it, unparsed, to the function it always ran; see docs/video-pipeline.md for the pipeline.
"""
from ..command_registry import CLI_ANY, Group
from ._flag_types import POSITIVE_COUNT, SWITCH, TEXT
from ._wrapped import wrapped

GROUP = Group("videos", "Editorial & Visuals", "Render narrated videos from articles and attach them.", ("Render", "Attach"), cli_migrated=True)

_VIDEOS = "videoml.commands:"

VERBS = (
    wrapped("videos", "render", f"{_VIDEOS}videos_render", "Render", "Render one article's video, in the dark and light themes.",
            "--theme is dark, light or both (the default). --probe-only makes one tiny speech request to check "
            "the key and renders nothing.", "--article the-balance-of-power-is-shifting --theme both", lane=CLI_ANY, writes=False,
            options={"article": TEXT, "theme": TEXT, "from-article": SWITCH, "provider": TEXT, "probe-only": SWITCH, "edition-overview": SWITCH}, required=("article",)),
    wrapped("videos", "render-lead-stories", f"{_VIDEOS}videos_seed", "Render", "Render the videos of the site's lead stories.",
            "Different videos render in parallel (--jobs); --dry-run resolves "
            "every script and prints the planned outputs without probing or rendering.", "--dry-run", lane=CLI_ANY, writes=False,
            options={"slug": TEXT, "theme": TEXT, "jobs": POSITIVE_COUNT, "from-article": SWITCH, "provider": TEXT, "dry-run": SWITCH, "probe-only": SWITCH}),
    wrapped("videos", "attach", f"{_VIDEOS}videos_attach", "Attach", "Upload a rendered video and attach it to its article.",
            "Uploads the MP4 files and writes the media asset on the article; publish the article afterwards so the video reaches readers.",
            "--article the-balance-of-power-is-shifting", lane=CLI_ANY, writes=True, options={"article": TEXT}, required=("article",)),
)

