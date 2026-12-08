"""The ``papyrus stories`` commands."""
from ..command_registry import Group, Verb, ID, QUERY, REV_FLAGS, PAGE_HELP, STALE

GROUP = Group("stories", "Editorial & Visuals", "Stories: read, revise, rate and send for publication.", ("Discover", "Write & Edit", "Checklist & Links", "Publish & Lifecycle"))

VERBS: tuple[Verb, ...] = (
    Verb("stories:search", "stories", "search", "Discover", "Find Stories by a phrase in any text field.",
         f"Find current Stories whose title, headline, subtitle, blurb or text contains the phrase, newest first. Spiked and retired Stories are left out unless --include-inactive is given. Translations are left out unless --language names one (es-419) or is all. A search that runs out of time returns the matches so far with a next-token; call again with it to search older Stories. {PAGE_HELP}",
         ('papyrus stories search "school board" --limit 5', "papyrus stories search budget --include-inactive --language es-419"), positionals=(QUERY,)),
    Verb("stories:show", "stories", "show", "Discover", "Read a Story's current version, or one saved version.",
         "Read the current version of a Story with its editorial metadata, linked References and Concepts. --version N reads the text of saved version N instead. The version-id and revision it prints are what the write commands must quote.",
         ("papyrus stories show story-1", "papyrus stories show story-1 --version 3"), positionals=(ID,)),
    Verb("stories:versions", "stories", "list-versions", "Discover", "List a Story's saved versions without their text.",
         "List every saved version of a Story: who saved it, when, why and where the Story stood, without the text. Read one version's text with stories show --version N.",
         ("papyrus stories list-versions story-1",), positionals=(ID,)),
    Verb("stories:evidence", "stories", "list-evidence", "Checklist & Links", "List the evidence linked to a Story.",
         f"List the evidence linked to a Story. {PAGE_HELP}", ("papyrus stories list-evidence story-1 --limit 20",), positionals=(ID,)),
    Verb("stories:next", "stories", "next-steps", "Checklist & Links", "Show where a Story stands in its procedure and what is next.",
         "Show where a Story stands in the procedure and the next step. --verbose adds each step's role and status.",
         ("papyrus stories next-steps story-1", "papyrus stories next-steps story-1 --verbose"), positionals=(ID,)),
    Verb("stories:save-draft", "stories", "save-revision", "Write & Edit", "Save a new version of a Story's text.",
         "Save a new immutable version of a Story. --version-id is the current version-id that stories show printed; if the Story has changed since, the save is refused as a stale revision, so read the Story again and retry. --reason says why the text changed. Give the Markdown in the tool's body field rather than the command line. --front-matter replaces the YAML front matter.",
         ('papyrus stories save-revision story-1 --version-id v-3 --reason "Tighten the opening"',), positionals=(ID,), flags=REV_FLAGS, body="body"),
    Verb("stories:set-stars", "stories", "set-rating", "Write & Edit", "Rate a Story from 1 to 5 stars.",
         f"Set a Story's star rating. {STALE}",
         ("papyrus stories set-rating story-1 --version-id v-3 --revision 2026-12-07T10:00:00Z --stars 3",), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:request-publish", "stories", "request-publish", "Publish & Lifecycle", "Ask a person to approve publishing a Story.",
         "Request a person's approval to publish the Story. Nothing is published until that person approves. --version-id is the current version-id that stories show printed; a stale one is refused, so read the Story again and retry.",
         ("papyrus stories request-publish story-1 --version-id v-3",), positionals=(ID,), flags={"expectedCurrentVersionId": "version-id"}),
)
