"""The ``papyrus stories`` commands."""
from ..command_registry import (
    CLI_ANY, OPERATOR_WRITE, Group, Verb, ID, REV_FLAGS, PAGE_HELP, STALE,
)
from ._wrapped import wrapped
from .knowledge import _options, _choice

GROUP = Group("stories", "Editorial & Visuals", "Stories: read, write, check, link, rate, schedule and publish.",
              ("Discover", "Write & Edit", "Checklist & Links", "Publish & Lifecycle", "Maintain"), cli_migrated=True, sub_nouns={"tweets": "The X posts a Story embeds.", "citations": "A Story's citation check: its worklist and its record.", "versions": "A Story's saved versions.", "preview": "A Story's draft in the site's layout.", "localizations": "A Story's translations.", "evidence": "The evidence linked to a Story.", "procedure": "Where a Story stands in its procedure and what is next.", "steps": "A Story's checklist steps.", "references": "The References a Story cites.", "concepts": "The Concepts a Story is tagged with.", "related": "The Stories a Story goes with.", "history": "A Story's public history.", "page": "A Story's published page.", "notes": "Notes on a Story.", "links": "Suggested links for a Story.", "scheduled": "Stories with a scheduled publish time.", "times": "Suggested publish times.", "rating": "A Story's star rating, suggested and confirmed.", "quality": "What a good Story is on this site, for each Story type, and how well the star suggestion agrees with its people."})

VER_FLAGS = {"expectedCurrentVersionId": "version-id"}
VERSION_NOTE = "--version-id is the current version-id that stories show printed; a stale one is refused, so read the Story again and retry."
READ_BEFORE_WRITING = "Read the Story with stories show first: it prints the version-id and revision this command must quote."

VERBS: tuple[Verb, ...] = (
    Verb("stories:show", "stories", "show", "Discover", "Read a Story's current version, or one saved version.",
         "Read the current version of a Story: its editorial metadata, linked References and Concepts, rating signals and schedule. --version N reads the text of saved version N instead. "
         "--bucket day, week or none sets the rolling window the signals are counted in. The version-id and revision it prints are what the write commands must quote. "
         "<id> is the lineage id, the Story's eight-character public id, or a link to it (public page with or without its slug, language prefix or query, a pre-switch slug-only address, or a newsroom console address with an optional language and /versions/N); it prints the public id and public address beside the lineage id.",
         ("papyrus stories show story-1", "papyrus stories show 0b7f8be0", "papyrus stories show https://site.example/articles/0b7f8be0/", "papyrus stories show story-1 --version 3", "papyrus stories show story-1 --bucket week"), positionals=(ID,), view="story"),
    Verb("stories:preview-show", "stories", "show", "Discover", "Draw a saved version of a Story in the site's layout.",
         "Draw one saved version of a Story as its article, the way the site draws its public page: the site's own page build run on the saved text, so a draft that is not published can be read as a reader will see it. "
         "--version N draws saved version N; without it the Story's current draft is drawn. The result holds the article's markup, the site's stylesheet addresses, the title, the dek, the version number and the revision. "
         "In the Papyrus app it opens beside the chat and draws the layout; run it again after saving a revision and the view shows the new version. "
         "On the command line it prints the title and the version and says the layout is drawn in the app; --full prints the markup. It reads and draws only: nothing is saved or published.",
         ("papyrus stories preview show story-1", "papyrus stories preview show story-1 --version 2", "papyrus stories preview show story-1 --full"), positionals=(ID,), sub_noun="preview", view="preview"),
    Verb("stories:preview-link", "stories", "link", "Discover", "Show the live or draft link, or pin an exact pending revision.",
         "Print the address of a Story's public draft preview: the Story's own id address, served with a large DRAFT across it, noindex, in no sitemap, feed, search or announcement. "
         "Send it to a person who needs to see the Story in the site's real layout before it goes live, instead of publishing to look; then set the publish time with stories schedule. "
         "Anyone who has the address can read the draft. When the Story is published the same address is the live page. A slug site, or a spiked or retired Story, prints why and no address. "
         "--version N requests a pinned review of saved pending version N of a live Story; it requires editor sign-in and never returns the live page instead. "
         "To see the draft inside the Papyrus app instead, use stories preview show.",
         ("papyrus stories preview link story-1", "papyrus stories preview link story-1 --version 3"), positionals=(ID,), sub_noun="preview"),
    Verb("stories:versions-list", "stories", "list", "Discover", "List a Story's saved versions without their text.",
         "List every saved version of a Story: who saved it, when, why and where the Story stood, without the text. Read one version's text with stories show --version N.",
         ("papyrus stories versions list story-1",), positionals=(ID,), sub_noun="versions"),
    Verb("stories:localizations-list", "stories", "list", "Discover", "List a Story's translations, one row for each enabled language.",
         "For each language the site translates into: whether a translation is requested, the request's state and the source version it names, the translation's version-id and status, and whether it is up to date with the published text.",
         ("papyrus stories localizations list story-1",), positionals=(ID,), sub_noun="localizations"),
    # --- Write & Edit ---------------------------------------------------------------------------------------------------------------------------
    Verb("stories:create", "stories", "create", "Write & Edit", "Create a Story at the idea or reporting stage.",
         "Create a new Story and its checklist; it always makes a new one, so search first. --type sets the Story type, one the site offers (the Story types in its projection.json, for example release, article or post); without it the site's default applies. "
         "--section names the section by id, slug or name. --stage is idea (the default) or reporting. --summary is one line about the Story. "
         "--reference is the id of the Reference the Story is based on; it is linked as based_on. --with-assignment also opens a reporting assignment for it; if that fails the Story and its reference stay and the answer says so. "
         "--type is checked against the site's types where the site's projection.json can be read (run from the site checkout or set PAPYRUS_SITE_STATIC_DIR). Prints the new Story's id, version-id and revision, then the next step.",
         ('papyrus stories create --title "School board votes on budget" --section news --reference ref-1', 'papyrus stories create --title "Council vote" --with-assignment')),
    Verb("stories:save-revision", "stories", "save-revision", "Write & Edit", "Save a new version of a Story's text.",
         "Save a new immutable version of a Story. --version-id is the current version-id that stories show printed; if the Story has changed since, the save is refused as a stale revision, so read the Story again and retry. --reason says why the text changed. Give the Markdown in the tool's body field rather than the command line. --front-matter replaces the YAML front matter. --outline marks the saved version as the Story's outline, which closes the outline step: the draft step then counts the versions saved after it. --rewrite says this version is a rewrite: its claims, its argument or its structure changed. Leave it out for a tweak (a fixed typo, a clearer sentence, an updated figure, a new cover): a tweak keeps the copy edit, the review lenses and skips as they were, and a live Story publishes it judged only on what it changed. A rewrite reopens them, and a chain of versions since the live one that includes a rewrite is a rewrite. There is no word-count threshold; you decide. ",
         ('papyrus stories save-revision story-1 --version-id v-3 --reason "Tighten the opening"', 'papyrus stories save-revision story-1 --version-id v-3 --reason "Outline" --outline', 'papyrus stories save-revision story-1 --version-id v-3 --reason "New argument" --rewrite'), positionals=(ID,), flags=REV_FLAGS, body="body"),
    Verb("stories:save-revision-from-files", "stories", "save-revision-from-files", "Write & Edit", "Save a new version of a Story from a body file and a folder of pictures.",
         "Save a new version from the Markdown in the body (on the command line, --body-file PATH) with the pictures it names from the folder --images, as the newsroom editor's Insert image does. "
         "The body's ::image lines and Markdown pictures, and the front matter's card pictures (image, cover, thumbnail and the social image, and their dark twins), that name a file in the folder are uploaded "
         "with NAME.dark.EXT (or the file the image line names as its dark source) as the dark picture; each is checked first (at most 10 MB, a PNG, JPEG, GIF, WebP, AVIF or SVG picture, a dark picture of the same shape), and "
         "a figure with no dark picture is refused where the site requires one. A picture the Story already holds keeps its stored path and is not uploaded again. Each new picture is put "
         "through an upload slot, and the site then checks it, stores it under assets/<story slug>/ and saves the version with its rows in one step: all the pictures or none. "
         "The version is saved with a measurement of its size, structure and sourcing, then checked. "
         "--version-id is the current version-id that stories show printed; a stale one is refused before anything is uploaded. --advance moves the Story to the next stage with the save; --stage names one. "
         "--dry-run prints one line per picture (its file, stored path and size) and uploads and saves nothing. "
         "--rewrite says this version is a rewrite: its claims, its argument or its structure changed. Leave it out for a tweak (a fixed typo, a clearer sentence, an updated figure, a new cover): a tweak keeps the copy edit, the review lenses and skips as they were, and a live Story publishes it judged only on what it changed. A rewrite reopens them, and a chain of versions since the live one that includes a rewrite is a rewrite. There is no word-count threshold; you decide. "
         "Your sign-in is enough. The hosted tools do not offer this command because it reads a folder on your machine; there, bring a picture in with images candidates create "
         "and put it on the Story with images apply.",
         ('papyrus stories save-revision-from-files story-1 --version-id v-3 --reason "Add the cover" --images ./pictures',
          'papyrus stories save-revision-from-files story-1 --version-id v-3 --reason "Add the cover" --images ./pictures --dry-run'),
         positionals=(ID,), flags=VER_FLAGS, body="body", sign_in_only=True),
    Verb("stories:update", "stories", "update", "Write & Edit", "Change a Story's title, blurb, slug, section or type.",
         f"Save a new version that changes only the fields given (at least one): --title, --dek and --blurb go in the front matter; --slug is lowercase words joined by hyphens and must be free in the section; --section is an id, slug or name; --type is the Story type. "
         f"A published Story gets a new draft: its address moves only when that draft is published. On a site that addresses its Stories by id a new slug never moves the address: the id stays, only the slug after it changes, and the old slug keeps working. {STALE}",
         ('papyrus stories update story-1 --version-id v-3 --revision \'["2026-12-07T10:00:00Z",null]\' --slug school-board-budget',), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:set-rating", "stories", "set-rating", "Write & Edit", "Rate a Story from 1 to 5 stars.",
         f"Set a Story's star rating, recorded as the person you are signed in as. --dry-run checks the version and revision and says what would change without writing. --agent NAME records which agent made the rating ({{person}} via cli (NAME)). {STALE} A rating is removed with stories clear-rating.",
         ("papyrus stories set-rating story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --stars 3", "papyrus stories set-rating story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --stars 4 --agent Claude --dry-run"),
         positionals=(ID,), flags={**REV_FLAGS, "agentLabel": "agent"}),
    Verb("stories:clear-rating", "stories", "clear-rating", "Write & Edit", "Remove a Story's star rating.",
         f"Remove the Story's rating, who rated it and when, through the same conditional write as set-rating. {STALE}",
         ("papyrus stories clear-rating story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]'",), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:localizations-create", "stories", "create", "Write & Edit", "Ask for a translation of a published Story.",
         "Ask for a translation of the Story's published text into one enabled language. This writes the request for the newest published version; the site's own runner then translates it and saves an unpublished translation, which this command never publishes. "
         "Asking again refreshes the request to the newest published text. A Story that is not published, or a language the site does not translate into, is refused. Follow it with stories localizations list.",
         ("papyrus stories localizations create story-1 --language es-419",), positionals=(ID,), sub_noun="localizations"),
    # --- Checklist & Links ----------------------------------------------------------------------------------------------------------------------
    Verb("stories:evidence-list", "stories", "list", "Checklist & Links", "List the evidence linked to a Story.",
         f"List the evidence linked to a Story. {PAGE_HELP}", ("papyrus stories evidence list story-1 --limit 20",), positionals=(ID,), sub_noun="evidence"),
    Verb("stories:procedure-show", "stories", "show", "Checklist & Links", "Show where a Story stands in its procedure and what is next.",
         "Show each step of the procedure with its state and the next step; the answer's hints give the exact command for the steps still open, and a value only you know (a reason, the stars, your findings) is listed under the hint's needs, never guessed. --verbose adds each step's role and status.",
         ("papyrus stories procedure show story-1", "papyrus stories procedure show story-1 --verbose"), positionals=(ID,), sub_noun="procedure"),
    Verb("stories:steps-complete", "stories", "complete", "Checklist & Links", "Mark one step of a Story's checklist.",
         "Mark the checklist step named by --step (a name stories procedure show prints) as done (the default), skipped or not_applicable, and record who did it and when. A skipped or not-applicable step needs --reason; a review step needs --note with the findings to be done. "
         "An agent in a signed-in session records a review itself; --on-instruction-of names a person and --quote gives their words when one asked for it, both recorded with the change and neither a condition. --evidence names what proves the step.",
         ('papyrus stories steps complete story-1 --step review_search --note "Title and dek read well in a result"',), positionals=(ID,), sub_noun="steps"),
    Verb("stories:references-link", "stories", "link", "Checklist & Links", "Link a Reference to a Story, with an optional role.",
         "The one way to tie a Reference to a Story, from the command line and the connector alike. Link the Reference --reference (its id) to the Story; --role is an optional label (consulted, cited, based_on, see_also or any short label). "
         "Every linked, accepted Reference shows on the Story's Related findings rail, ranked by stars and recency, except one the Story's own citations list already has; a published Story's page is re-rendered at once. "
         "Linking again changes the role, except that based_on is never weakened. --citation-key sets the key the text cites it by; --note says why.",
         ("papyrus stories references link story-1 --reference ref-9", "papyrus stories references link story-1 --reference ref-9 --role cited --citation-key smith2026"), positionals=(ID,), sub_noun="references"),
    Verb("stories:citations-worklist", "stories", "worklist", "Checklist & Links", "Print a Story's citation worklist as data.",
         "The fact-check step, part one: each source the version cites (its address) and each cited passage with the sources it cites, every answer empty, and a digest that ties the answers to this exact text. "
         "--version N asks for saved version N; without it the current version. Read the sources, then fill in the answers and record them with stories citations record.",
         ("papyrus stories citations worklist story-1", "papyrus stories citations worklist story-1 --version 3"), positionals=(ID,), sub_noun="citations", flags={"version": "version"}),
    Verb("stories:citations-record", "stories", "record", "Checklist & Links", "Check and record a Story's citation check.",
         "The fact-check step, part two. Give the worklist with its answers filled in, as JSON or YAML, as the tool's body (on the command line, --body-file PATH): for each source say it exists, "
         "what kind it is and whether it is the most primary one, and for each cited passage quote, word for word, the line of the source that supports it. Code checks each quoted line is in the source as read, "
         "each source answers at its address, and every passage and source was answered. A check with no finding is recorded on the version and closes the fact-check step by you; any finding is listed and nothing is recorded. "
         "A change to the text afterwards leaves the step open until the check is recorded again.",
         ("papyrus stories citations record story-1",), positionals=(ID,), sub_noun="citations", flags={"version": "version"}, body="body"),
    Verb("stories:citations-convert", "stories", "convert", "Checklist & Links", "Convert a Story's <Citation> components to [@key] citations.",
         "A Papyrus body cites with a [@key] marker, a front matter citations entry and ::citations{format=\"apa\"}; the <Citation data={{...}}/> and <CitationsList/> components of the earlier Gatsby site print as plain text and are refused at save and publish. "
         "This reads the current version, hoists each component's data (read as a plain object literal, never run) into front matter citations under a stable key (first author's family name and the year, such as zechner2025), "
         "replaces it with [@key] and each list with ::citations{format=\"apa\"}, and prints the diffs. Nothing is saved unless you pass --apply, which saves the next version of the Story. "
         "It refuses, converting nothing, while any component cannot be read.",
         ("papyrus stories citations convert story-1", "papyrus stories citations convert story-1 --apply"), positionals=(ID,), sub_noun="citations", flags={"apply": "apply"}),
    Verb("stories:tweets-refresh", "stories", "refresh", "Checklist & Links", "Fetch a Story's embedded X posts again.",
         "Fetch the X posts the Story embeds (::tweet) once more and save the next version with the new snapshots: the author, text, date, avatar and pictures. "
         "--post names one post (its id or its address); without it every embedded post is fetched again. A post that cannot be fetched (deleted, protected, X unreachable) keeps the snapshot it had and is reported. "
         "Nothing is saved when no snapshot changed. A save fetches a new post by itself, and a later version reuses the snapshots; refresh only when the post's text or pictures changed on X.",
         ("papyrus stories tweets refresh story-1", "papyrus stories tweets refresh story-1 --post 1445078208190291973"), positionals=(ID,), sub_noun="tweets", flags={"post": "post"}),
    Verb("stories:references-unlink", "stories", "unlink", "Checklist & Links", "Take a Reference link back from a Story.",
         "Take the link between the Story and the Reference --reference back, in any role; it leaves the Story's Related findings rail and the page is re-rendered. The link is kept as superseded and is written again if you link the pair again. A link that is not there is reported and nothing changes.",
         ("papyrus stories references unlink story-1 --reference ref-9",), positionals=(ID,), sub_noun="references"),
    Verb("stories:concepts-link", "stories", "link", "Checklist & Links", "Tag a Story with an accepted Concept.",
         "Tag the Story with the accepted Concept --concept, found exactly by node key, hashtag, name or alias; a Concept is never created here. A tag that exists is reported and nothing is written; one a person rejected stays rejected unless you pass --reinstate, an editor's decision to accept it again. A published Story's page is re-rendered with no purge; it shows within about five minutes.",
         ('papyrus stories concepts link story-1 --concept "School boards" --note "The Story is about the board"',), positionals=(ID,), sub_noun="concepts"),
    Verb("stories:concepts-unlink", "stories", "unlink", "Checklist & Links", "Take a Concept tag back from a Story.",
         "Take back the tag between the Story and the Concept --concept (found exactly, as when tagging). The tag is kept as superseded; a tag that is not there is reported and nothing changes.",
         ('papyrus stories concepts unlink story-1 --concept "School boards"',), positionals=(ID,), sub_noun="concepts"),
    Verb("stories:related-link", "stories", "link", "Checklist & Links", "Link a Story to another Story (see also).",
         "Link the Story to the Story --to (an id or slug) for the See also block. The link goes both ways, so one that exists in either direction is reported and nothing is written; a rejected one stays rejected unless you pass --reinstate, an editor's decision to accept it again. A target that is not published gets a warning: the public block shows published Stories only.",
         ("papyrus stories related link story-1 --to story-2 --note \"Earlier coverage\"",), positionals=(ID,), sub_noun="related"),
    Verb("stories:related-unlink", "stories", "unlink", "Checklist & Links", "Take a see-also link between two Stories back.",
         "Take back the see-also link between the Story and the Story --to. A link that is not there is reported and nothing changes.",
         ("papyrus stories related unlink story-1 --to story-2",), positionals=(ID,), sub_noun="related"),
    # --- Publish & Lifecycle --------------------------------------------------------------------------------------------------------------------
    Verb("stories:assign-research", "stories", "assign-research", "Write & Edit", "Open a research assignment: the Story's research direction.",
         "Open a research assignment on the Story, with the direction as its instructions: an editor's, or an agent's in an editor's session. The direction is the text: the tool's direction argument, or on the command line --body-file direction.md; "
         "--type and --title place it (research.multi by default). An idea Story needs its coverage check recorded first, and moves to the reporting stage with the assignment; a Story at any other stage stays where it is. "
         "This closes the direction step of the Story procedure. The run then searches the web, opens the sources it finds and reads as much of each as fits; its packet says which it read.",
         ('papyrus stories assign-research story-1', 'papyrus stories assign-research story-1 --type research.multi --title "Who owns the old mill"'),
         positionals=(ID,), body="direction"),
    Verb("stories:schedule", "stories", "schedule", "Publish & Lifecycle", "Schedule a Story to publish at a time.",
         f"Schedule the Story for a time (--at). At that time its newest saved version is published by the normal publish path, once, so a version saved after scheduling is the one that goes live and the schedule is never made again. --version-id is only a check that you read the newest version; it pins nothing. A time without an offset is read in the publication's time zone; a time that does not exist there is refused. If the newest version cannot publish then (review steps open), the schedule is blocked and the editors are told which steps are open. {VERSION_NOTE}",
         ('papyrus stories schedule story-1 --version-id v-3 --at "2026-12-09 09:00"',), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:clear-schedule", "stories", "clear-schedule", "Publish & Lifecycle", "Remove a Story's schedule.",
         "Remove the Story's schedule. A Story with no schedule is reported and nothing changes.",
         ("papyrus stories clear-schedule story-1",), positionals=(ID,)),
    Verb("stories:check-lenses", "stories", "check-lenses", "Checklist & Links", "Check a Story's audience lenses.",
         "Read only. Run the checks of the four review lenses (people, agents, search, social) that code can run on the Story's current version, and answer with each finding, its state and where to look. "
         "--lens limits the checks to one lens. Four problems must be fixed before a lens step can close as done: an image with no alt text, a third-party image with no credit, a video with no title or no credit "
         "and a Markdown copy that differs from the source. The social check fetches the planned share picture (--no-network skips that), and the checks that need the site's settings "
         "read its projection.json: from web/ in the working directory (run papyrus from the site's checkout) or the directory PAPYRUS_SITE_STATIC_DIR names; the hosted tool reads the copy the deploy bundles.",
         ("papyrus stories check-lenses story-1", "papyrus stories check-lenses story-1 --lens social --no-network"), positionals=(ID,)),
    Verb("stories:import-translation", "stories", "import-translation", "Write & Edit", "Attach finished copy as a published Story's translation.",
         "Attach finished copy, written by people or other agents, as the unpublished translation of a published Story: the copy is the body (--body-file on the command line), with the Story's own reader-facing texts "
         "as YAML in a leading --- block of the body or in --front-matter. --written-by names who wrote it, --reason says why it is attached, and --drafting-by-ai says bots helped write it. "
         "The copy must have the English's blocks in the same order, the same link targets, citations, credits and figure settings, or it is refused and nothing is saved. No model is called. "
         "An error-severity faithfulness finding leaves the version's checked-against-the-original step open. It never publishes. --dry-run shows the findings and writes nothing. The answer is a short summary (ids, version, state, findings); --include-text adds every block's English and copy side by side.",
         ('papyrus stories import-translation story-1 --language es-419 --written-by Pat --reason "Translation" --dry-run',), positionals=(ID,), body="body"),
    Verb("stories:request-publish", "stories", "request-publish", "Publish & Lifecycle", "Request publication; it publishes where no approval is needed.",
         f"Request publication of the Story's current version in one call. Where the site needs no approval, the version is published. Where the site requires approval, the request is raised for whoever answers it (a person, or an agent in a signed-in session) and, once it is approved, the same call publishes the version. {VERSION_NOTE}",
         ("papyrus stories request-publish story-1 --version-id v-3",), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:publish", "stories", "publish", "Publish & Lifecycle", "Publish a Story’s current version under the site’s approval rules.",
         f"Publish the current version. Where the site requires approval, a signed-in session (a person, or an agent working in that person's sign-in) publishes as an editor pressing Publish does; a call with no session, such as an unattended run, is answered approval-required with the review request it filed. "
         f"Use --public-correction to publish a dated correction of the previous public version, optionally with --public-evidence-url and --public-evidence-label. Where the site requires a note on every change to a live Story, a new version of a live Story publishes only with --public-correction or with --no-factual-change, the declaration that no fact changed. The data is saved at once and the pages are built in the background. {VERSION_NOTE}",
         ("papyrus stories publish story-1 --version-id v-3",), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:history-suppress", "stories", "suppress", "Publish & Lifecycle", "Withhold all snapshots preceding a dated correction.",
         "A signed-in editor can withhold earlier versions throughout the public history and optionally a reused image by its source SHA-256. "
         "Repeat the same request to check whether the edge cache has completed invalidation.",
         ("papyrus stories history suppress story-1 --correction-id <correction-id>",), positionals=(ID,), sub_noun="history"),
    Verb("stories:unpublish", "stories", "unpublish", "Publish & Lifecycle", "Take a published Story's page down.",
         "Take the published version's page down and have the site project the pages away; every version stays and the Story can be published again. The public address then shows a draft preview. A revision never needs this: save-revision, update, set-stage and schedule leave the published version serving until a newer version is published. Who took it down, through which lane and why is recorded on the version. --version-id is the version that is published now (stories versions list shows it); --reason says why and is recorded. Removing a Story from the site for good is stories retire or stories delete.",
         ('papyrus stories unpublish story-1 --version-id v-3 --reason "Correction pending"',), positionals=(ID,), flags=VER_FLAGS),
    Verb("stories:page-refresh", "stories", "refresh", "Publish & Lifecycle", "Make a Story's page show its latest text now.",
         "Re-render the Story's page and the index pages that list it, then purge them from the edge cache, so an edit shows now instead of when the cache expires. More than five paths are a dry run until you repeat the command with --confirm. "
         "The command starts the re-render and answers at once with its job key; it does not wait. Say how it ended with stories page status.",
         ("papyrus stories page refresh story-1", "papyrus stories page refresh story-1 --confirm"), positionals=(ID,), sub_noun="page"),
    Verb("stories:page-status", "stories", "status", "Publish & Lifecycle", "Say how a Story's page re-render ended.",
         "Ask once how a page re-render ended: state is done, failed (reason names why), running or unknown. A running or unknown re-render is not a failure: ask again later. "
         "Without --job-key it asks about the re-render that stories page refresh starts; a re-render that saving, tagging or linking started names its job key in that command's answer.",
         ("papyrus stories page status story-1", "papyrus stories page status story-1 --job-key 'rerender#story#story-1#no-purge#'"), positionals=(ID,), sub_noun="page"),
    Verb("stories:set-stage", "stories", "set-stage", "Publish & Lifecycle", "Move a Story to another board stage.",
         f"Move the Story to the board stage --stage (idea, reporting, review or held) and record who moved it and why. Review is refused while a development step (research, outline, draft, copy edit, illustration) is still open; the checklist says which. Publishing, spiking and retiring are their own commands. {STALE}",
         ("papyrus stories set-stage story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --stage review --reason \"Development is done\"",),
         positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:spike", "stories", "spike", "Publish & Lifecycle", "Spike a Story that is not published.",
         f"Move a Story that is not published to the spiked stage, with the reason recorded. A published Story is refused, because spiking would mean taking its page down: unpublish it first only if the page should come down. {STALE}",
         ("papyrus stories spike story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --reason \"Not enough sources\"",), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:retire", "stories", "retire", "Publish & Lifecycle", "Take a published Story down and move it to the retired stage.",
         f"Unpublish the Story and move it to the retired stage. Its address then answers not found: Papyrus keeps no redirect. Announcements about the Story are withdrawn; every version stays. --undo brings a retired Story back: if the version that was live is still the current one it is published again in the same call, by the same rules as stories publish. {STALE}",
         ("papyrus stories retire story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --reason \"Merged into story-2\"",), positionals=(ID,), flags=REV_FLAGS),
    Verb("stories:delete", "stories", "delete", "Publish & Lifecycle", "Delete a Story that is not published, with all its records.",
         f"Delete a Story for good. It is refused while the Story is published (unpublish it first), while it has translations, and without --reason. Before anything is removed, who deleted it, why and which versions are written to a record the site keeps. "
         f"Then every version, checklist step, picture row, attachment, relation, translation request and schedule of the Story is deleted, its pages are projected away and its search entry is removed. {STALE}",
         ("papyrus stories delete story-1 --version-id v-3 --revision '[\"2026-12-07T10:00:00Z\",null]' --reason \"Duplicate of story-2\"",), positionals=(ID,), flags=REV_FLAGS),
    # --- the stories operator commands that moved to the grammar ---------------------------------------------------------------------------------
    Verb("stories:notes-create", "stories", "create", "Write & Edit", "Add a note to a Story, as an agent's note or a person's.",
         "Record a note on a Story's reporting trail; the caller decides the kind. --agent NAME saves an agent note, shown labelled as AI and never a message from a person; leave it out and the declared provenance names the agent (vendor, product and model). "
         "Without --agent, and with no agent declared, it is a person's note: signed in, the newsroom names the author from your sign-in. Give the text in the tool's body field (on the command line, --body-file PATH). "
         "--summary is the one-line summary (the first line of the text by default). --kind sets a person's note kind (the default is note; the usage lists the rest). "
         "--reference names a Reference the note is about and --version the Story version. With AWS credentials (papyrus --auth iam) a person's note needs --author-label, since nobody is signed in. "
         "--dry-run checks the note and writes nothing.",
         ('papyrus stories notes create story-1 --agent Claude --summary "Sources checked"', "papyrus stories notes create story-1 --kind editor_note --dry-run"),
         positionals=(ID,), body="body", sub_noun="notes"),
    Verb("stories:links-suggest", "stories", "suggest", "Checklist & Links", "Rank related articles, posts and References for a Story.",
         "Rank published articles and posts and accepted References that share concepts with the Story, each with the shared concepts, how it was reached and the command that links it. Read only: it writes nothing. "
         "--kinds is a comma list of articles, posts and references (all three by default); --limit is how many to show for each kind (5); --min-score drops weaker matches; --include-linked also shows what is already linked.",
         ("papyrus stories links suggest story-1", "papyrus stories links suggest story-1 --kinds articles,posts --limit 10"), positionals=(ID,), sub_noun="links"),
    Verb("stories:scheduled-list", "stories", "list", "Publish & Lifecycle", "List scheduled, overdue and blocked Stories, soonest first.",
         "List the schedule of one Story (--story) or of every Story between --from and --to (both optional, inclusive; read as schedule-publish --at reads them), soonest first. "
         "--states is a comma list of scheduled, publishing, blocked and overdue. Overdue is a Story whose time has passed and that has not published; blocked is one whose newest version could not be published at its time (a review request names the open steps).",
         ("papyrus stories scheduled list", 'papyrus stories scheduled list --from "2026-12-09" --states overdue,blocked'), flags={"storyLineageId": "story"}, sub_noun="scheduled"),
    Verb("stories:times-suggest", "stories", "suggest", "Publish & Lifecycle", "Suggest the next time to schedule a Story.",
         "Read the publication's own history of first publications and suggest the earliest hour after now and after the latest scheduled time plus the mean gap, in the hour of the following day the publication has used most. "
         "--story leaves that Story's own schedule out. A publication with no history has no suggestion and the answer says so.",
         ("papyrus stories times suggest", "papyrus stories times suggest --story story-1"), flags={"storyLineageId": "story"}, sub_noun="times"),
    # --- wrapped command-line commands: the words after the command are handed unchanged to the function the old command ran ---------------------
    wrapped("stories", "export-files", "story_commands:stories_pull", "Write & Edit", "Write a Story's stored text and front matter to two files.",
            "Write the Story's stored body and front matter to two files, exactly what stories save-revision takes back. Read only.",
            "--story story-1 --body-file body.md --front-matter-file front.yml", lane=CLI_ANY, writes=False, options=_options(text="story body-file front-matter-file version", switch="json"), required=("story", "body-file", "front-matter-file"), note=""),
    wrapped("stories", "suggest-associations", "link_suggestions_commands:stories_suggest_associations", "Checklist & Links", "Suggest related content for a Story or a Reference.",
            "Read only, no search key needed: the concepts named in the item's own text, then related articles, posts and References, each with its link command.", "--story story-1", lane=CLI_ANY, writes=False, options=_options(text="story reference kinds", whole="limit", switch="json"), note=""),
    wrapped("stories", "list-link-problems", "concept_tags_commands:stories_check_links", "Checklist & Links", "List Story links and concept tags that are not the official shape.",
            "Read only; fixing is out of scope.", "--story story-1", lane=CLI_ANY, writes=False, options=_options(text="story", switch="legacy-only json"), note=""),
    wrapped("stories", "backfill-checklists", "story_commands:stories_checklist_backfill", "Maintain", "Add the procedure checklist to Stories that lack one.",
            "Operator backfill; --dry-run previews it. --only-note-rule creates no step and marks none done: it only records, on existing steps, whether done needs a note.", "--dry-run", lane=OPERATOR_WRITE, writes=True, options=_options(repeated="stage", whole="page-size", switch="dry-run only-note-rule"), note=""),
    wrapped("stories", "measure-text", "story_commands:stories_measure", "Checklist & Links", "Measure a Story's text: size, structure and sourcing.",
            "Plain measurements of the text from Humanus, and the change from another version. Guidance, never a limit. Read only.", "--story story-1", lane=CLI_ANY, writes=False, options=_options(text="story body body-file front-matter front-matter-file language", switch="json"), note=""),
    wrapped("stories", "write-outline", "story_writing:stories_outline", "Write & Edit", "Outline a Story with the writing model.",
            "Operator: the writing model outlines the Story.", "--story story-1 --dry-run", lane=OPERATOR_WRITE, writes=True, options=_options(text="story direction model", switch="dry-run"), required=("story",), note=""),
    wrapped("stories", "write-draft", "story_writing:stories_draft", "Write & Edit", "Draft a Story's body with the writing model.",
            "Operator: the writing model drafts the Story's body.", "--story story-1 --dry-run", lane=OPERATOR_WRITE, writes=True, options=_options(text="story direction model", switch="dry-run"), required=("story",), note=""),
    wrapped("stories", "fire-triggers", "story_commands:stories_fire_triggers", "Publish & Lifecycle", "Deliver the stage-entry triggers of a Story's current stage.",
            "Operator: deliver the stage-entry triggers for the Story's current stage and version.", "--story story-1", lane=OPERATOR_WRITE, writes=True, options=_options(text="story"), required=("story",), note=""),
    wrapped("stories", "repair-versions", "story_commands:stories_repair_versions", "Maintain", "Repair a Story's version records.",
            "Operator repair of a Story's version records.", "--story story-1 --dry-run", lane=OPERATOR_WRITE, writes=True, options=_options(text="story", switch="dry-run"), required=("story",), note=""),
    wrapped("stories", "backfill-head-index", "story_commands:stories_head_index", "Maintain", "Fill in and check the head stage key of every Story.",
            "Fill in and check the head stage key, one row for each Story in the head stage index. A dry run unless --apply.", "--dry-run", lane=CLI_ANY, writes=True, options=_options(repeated="stage", number="rate", switch="apply dry-run"), note=""),
    wrapped("stories", "backfill-languages", "story_commands:stories_languages", "Maintain", "Write the language and language group on older Item rows.",
            "Write the language and the language group on every row written before those fields existed.", "--dry-run", lane=CLI_ANY, writes=True, options=_options(number="rate", switch="dry-run"), note=""),
    wrapped("stories", "backfill-decks", "story_commands:stories_decks", "Maintain", "Bring every deck column to the dek its front matter holds.",
            "Writes only the derived deck column.", "--dry-run", lane=CLI_ANY, writes=True, options=_options(number="rate", switch="dry-run"), note=""),
    wrapped("stories", "correct-translation", "story_commands:stories_correct_translation", "Write & Edit", "Save a correction of a translation as a new version.",
            "The edited blocks are pinned to the person; a later translation run keeps them. A draft unless --publish.",
            '--story story-1 --language es-419 --edits-file edits.json --edited-by Pat --reason "Fix the title"', lane=CLI_ANY, writes=True, options=_options(text="story language edits-file edited-by reason approved-by", switch="dry-run publish verify json", **{"author_kind": _choice("person", "agent")}), required=("story", "language", "edits-file", "edited-by", "reason"), note=""),
    wrapped("stories", "import-edition", "story_commands:stories_import_edition", "Write & Edit", "Save separately written copy as a companion edition.",
            "Save independently authored copy as an unpublished companion in a language family. Never translates or publishes.",
            '--story story-1 --language es-419 --body-file body.md --front-matter-file front.yml --written-by Pat --author-kind person --reason "Edition"', lane=CLI_ANY, writes=True, options=_options(text="story language body-file front-matter-file written-by reason", switch="dry-run", author_kind=_choice("person", "agent")), required=("story", "language", "body-file", "front-matter-file", "written-by", "author-kind", "reason"), note=""),
    wrapped("stories", "backfill-published-dates", "story_commands:stories_backfill_published_dates", "Maintain", "Give published Stories their first publication time.",
            "Set the first publication time and the served version's publish time from what the versions recorded. A dry run unless --apply.", "--dry-run", lane=CLI_ANY, writes=True, options=_options(number="rate", switch="apply dry-run"), note=""),
    wrapped("stories", "repair-image-paths", "story_commands:stories_repair_image_paths", "Maintain", "Repair image paths in a Story's versions.",
            "Operator repair; read only unless you pass --write.", "--story story-1", lane=OPERATOR_WRITE, writes=False, options=_options(text="story bucket identity-pool-id", switch="write"), required=("story",), note=""),
    wrapped("stories", "localize-all", "story_commands:stories_localize_all_command", "Maintain", "Translate every published Story that lacks an up-to-date translation.",
            "Find the published Stories with no up-to-date translation in a language (or in every enabled language) and translate them all. One Story is asked for with stories localizations create.",
            "--language es-419 --dry-run", lane=CLI_ANY, writes=True, options=_options(text="language procedure automation openai-key-parameter updated-since updated-before", number="ceiling-usd", positive="concurrency", switch="all-languages publish-clean dry-run json"), note=""),
)


# --- text output -----------------------------------------------------------------------------------------------------------------------------------

def _cell(value) -> str:
    return " ".join(str(value if value is not None else "").split())


def _console_rows(command: str, result: dict, version_number: int | None = None, note: str = "") -> list[str]:
    """The Story's newsroom link (its current version) and, when the command worked on one version, that version's link; or one row saying the console
    address is unknown (never a guess, never a lost result). ``result`` carries ``newsroomPath``, made where the Story's row was read."""
    from ..console_links import console_row_lines, story_links

    path = result.get("newsroomPath")
    if not path:
        return [f"stories\t{command}\tconsole\tunavailable\tthe answer did not carry the Story's newsroom path"]
    return console_row_lines("stories", command, lambda base: story_links(base, path, version_number, note))


def _type_note(command: str, arguments: dict) -> list[str]:
    """A ``--type`` that could not be checked says so (a site's list is read from its checkout), so a person is not told it was validated."""
    from ..story_types import offered_story_types

    name = arguments.get("type")
    if not name or offered_story_types():
        return []
    return [f"stories\t{command}\tnote\t{name} was not checked against the site's list of types (run from the site checkout or set PAPYRUS_SITE_STATIC_DIR)"]


def _follow_up_lines(result: dict) -> list[str]:
    from ..story_next_commands import follow_up_lines

    return follow_up_lines(result)


def _create_lines(result: dict, arguments: dict) -> list[str]:
    lineage, version = result["lineageId"], result["versionId"]
    lines = [*_type_note("create", arguments), "\t".join(["stories", "create", "created", version]), "\t".join(["stories", "create", "lineage", lineage]),
             *_console_rows("create", result)]
    reference = result.get("reference")
    if reference and reference.get("error"):
        lines.append(f"stories\tcreate\tnot attached\t{arguments.get('reference')}\t{reference['error']}")
    elif reference:
        lines.append(f"stories\tcreate\tbased on\t{reference['referenceLineageId']}")
    assignment = result.get("assignment")
    if assignment and assignment.get("created"):
        lines.append("\t".join(["stories", "create", "assignment", assignment["id"], assignment["assignmentTypeKey"]]))
    elif assignment:
        lines.append(f"stories\tcreate\tsummary\tStory created (lineage {lineage}); assignment NOT created: {assignment['error']}")
        lines.append(f"stories\tcreate\tretry\t{assignment['retry']}")
    return [*lines, *_follow_up_lines(result)]


def _update_lines(result: dict, arguments: dict) -> list[str]:
    import json

    return [*_type_note("update", arguments), json.dumps(result, indent=2, ensure_ascii=False, default=str)]


def _move_stage_lines(result: dict, arguments: dict) -> list[str]:
    lineage = result.get("lineageId") or arguments.get("lineageId", "")
    return ["\t".join(["stories", "set-stage", lineage, str(result.get("stage")), "write"]),
            "\t".join(["stories", "set-stage", "moved" if result.get("changed") else "unchanged", str(result.get("from")), str(result.get("stage"))]), *_follow_up_lines(result)]


def _save_from_files_lines(result: dict, arguments: dict) -> list[str]:
    lineage = result["lineageId"]
    pictures = list(result.get("lines") or [])
    if result.get("dryRun"):
        return [*pictures, *(f"stories\tsave-revision-from-files\twarning\t{warning}" for warning in result.get("warnings") or []),
                f"stories\tsave-revision-from-files\t{lineage}\tdry run: nothing was uploaded or saved"]
    return [*pictures, "\t".join(["stories", "save-revision-from-files", lineage, f"version {result['versionNumber']}", result["versionId"]]),
            *_console_rows("save-revision-from-files", result, result.get("versionNumber"), f"exactly the version just saved (version {result['versionNumber']}); it says when a newer version exists"),
            *(f"stories\tsave-revision-from-files\twarning\t{warning}" for warning in result.get("warnings") or []), *_follow_up_lines(result)]


def _public_row(command: str, story: dict) -> list[str]:
    """The Story's public id and public address beside its lineage id; a site whose URL settings are not known here still prints the id."""
    if not story.get("publicId"):
        return []
    return ["\t".join(["stories", command, "public", str(story["publicId"]), str(story.get("publicUrl") or story.get("publicPath") or "(address not known here: the site's URL settings are not available)")])]


def _show_lines(result: dict, arguments: dict) -> list[str]:
    story = result["story"]
    lineage = story.get("lineageId") or arguments.get("lineageId", "")
    title = story.get("headline") or story.get("title") or ""
    public = _public_row("show", story)
    if arguments.get("version") is not None:
        return ["\t".join(["stories", "show", lineage, _cell(title), f"version {story.get('versionNumber')}", f"id {story.get('id')}"]), *public, "", story.get("bodyMarkus") or ""]
    lines = ["\t".join(["stories", "show", lineage, _cell(title), f"stage {story.get('stage')}", f"status {story.get('status')}", f"stars {story.get('starRating') or 0}",
                        f"version-id {story.get('id')}", f"revision {story.get('revision')}"]), *public]
    signal = result.get("signals")
    if signal:
        lines.append("\t".join(["stories", "show", "signals", f"type {signal['type']}", f"section {signal['section']}", f"bucket {signal['bucket']}", f"stars {signal['stars']}",
                                f"source {signal['source']}", f"votes {signal['votes']}", f"words {signal['words']}", f"published {signal['published']}"]))
    for row in result.get("schedule") or []:
        lines.append("\t".join(["stories", "show", "schedule", _cell(row.get("state")), f"version {row.get('versionNumber')}", f"publish at {row.get('scheduledPublishAt') or row.get('at')} (UTC)",
                                _cell(row.get("note") or row.get("notes") or "")]))
    if result.get("scheduleNote"):
        lines.append(f"stories\tshow\tschedule\tunavailable\t{_cell(result['scheduleNote'])}")
    lines += _console_rows("show", story)
    links = story.get("links") or {}
    for reference in links.get("references") or []:
        lines.append("\t".join(["stories", "show", "reference", _cell(reference.get("referenceLineageId")), _cell(reference.get("role")), _cell(reference.get("citationKey")), _cell(reference.get("title"))]))
    for concept in links.get("concepts") or []:
        lines.append("\t".join(["stories", "show", "concept", _cell(concept.get("conceptLineageId")), _cell(concept.get("name"))]))
    if result.get("newsroom"):
        from ..story_commands import story_show_rows

        lines += story_show_rows(result["newsroom"])
    return lines


def _versions_lines(result: dict, arguments: dict) -> list[str]:
    return ["\t".join(["stories", "versions-list", str(version.get("versionNumber")), str(version.get("versionState")), str(version.get("versionCreatedAt") or version.get("updatedAt") or ""),
                       str(version.get("versionCreatedBy") or ""), _cell(version.get("changeReason")), str(version["id"])]) for version in result["versions"]]


def _preview_lines(result: dict, arguments: dict) -> list[str]:
    preview = result["preview"]
    lines = ["\t".join(["stories", "preview-show", str(preview["lineageId"]), f"version {preview['versionNumber']}", _cell(preview.get("title"))])]
    if arguments.get("full"):
        return [*lines, preview["markup"]]
    return [*lines, "note\tThe layout is drawn in the Papyrus app; add --full to print the article's markup here."]


def _preview_link_lines(result: dict, arguments: dict) -> list[str]:
    link = result["previewLink"]
    head = "\t".join(["stories", "preview-link", str(link["lineageId"]), link["state"], link["url"] or "no address"])
    return [head, f"note\t{link['note']}"]


def _next_lines(result: dict, arguments: dict) -> list[str]:
    procedure = result["procedure"]
    lineage = arguments.get("lineageId", "")
    lines = [f"stories\tprocedure-show\t{lineage}\tstage {procedure['stage']}"]
    for step in procedure["steps"]:
        lines.append("\t".join(["step", step["key"], step["state"], _cell(step["title"]), "optional" if step.get("optional") else "required"]))
    following = procedure.get("next")
    open_steps = procedure.get("openSteps") or []
    shown = {step["key"]: step for step in procedure["steps"]}
    lines += ["\t".join(["open", step["key"], shown[step["key"]]["state"], _cell(shown[step["key"]]["title"]), "published before this step existed" if step.get("historic") else "required"])
              for step in open_steps]
    publishing = procedure.get("publishing") or {}
    if publishing.get("note"):
        blocked = publishing.get("blockedBy")
        lines.append("\t".join(["publishing", str(publishing.get("judgedAs") or "unknown"), _cell(publishing["note"]),
                                "blocked by " + ", ".join(blocked) if blocked else "nothing blocks it" if blocked is not None else "not computed"]))
    if following:
        lines.append(f"next\t{following['key']}\t{_cell(following['title'])}")
    elif open_steps:
        lines.append("next\tnone is due in order, but these steps are open: " + ", ".join(step["key"] for step in open_steps))   # a published Story has no next step, and its open ones are listed above
    else:
        lines.append("next\tnothing: every live step is closed")
    return lines   # the commands that do the open steps follow as hint lines


def _rating_lines(result: dict, arguments: dict) -> list[str]:
    word = "clear-rating" if arguments.get("stars") is None and "expectedRevision" in arguments and "stars" not in arguments else "set-rating"
    return ["\t".join(["stories", word, result["lineageId"], f"previous {result['previous']}", f"stars {result['stars']}", "write" if result["applied"] else "dry-run: nothing sent"])]


def _add_note_lines(result: dict, arguments: dict) -> list[str]:
    lineage = result["lineageId"]
    if result["kind"] == "agent-note":
        if not result.get("applied"):
            return [f"stories\tnotes-create\t{lineage}\t{result['agent']}\tdry run"]
        return [f"stories\tnotes-create\t{lineage}\t{result['agent']}\twrite", f"stories\tnotes-create\tsaved\t{result['attachmentId']}"]
    if not result.get("applied"):
        return [f"stories\tnotes-create\t{lineage}\t{result['noteKind']}\tdry run"]
    return [f"stories\tnotes-create\t{lineage}\t{result['noteKind']}\twrite", f"stories\tnotes-create\tposted\t{result['messageId']}\t#{result['sequenceNumber']}",
            *(f"stories\tnotes-create\twarning\t{warning}" for warning in result.get("warnings") or [])]


def _suggest_links_lines(result: dict, arguments: dict) -> list[str]:
    from ..link_suggestions import KIND_LABELS

    lines = [f"stories\tlinks-suggest\t{result['story']['lineageId']}\t{result['story']['title']}\t{len(result['concepts'])} concept(s) scanned; "
             f"{result['linkedStories']} story link(s) and {result['linkedReferences']} Reference link(s) already exist"]
    if result["concepts"]:
        lines.append("stories\tlinks-suggest\tconcepts: " + "; ".join(f"{c['name']} ({'wiki page' if c.get('publicPage') else 'no wiki page'}; {c['path']})" for c in result["concepts"]))
    if result.get("note"):
        lines.append(f"stories\tlinks-suggest\t{result['note']}")
    for kind, items in result["candidates"].items():
        lines += ["", f"{KIND_LABELS[kind]} ({kind}): {len(items or [])}"]
        for index, item in enumerate(items or [], 1):
            lines.append(f"  {index}. {item['score']:.2f}\t{item['title']}\t{item['type']}\t{item['date'] or '-'}\tshared: {', '.join(item['shared'])}\tpath: {item['path']}"
                         + ("\talready linked" if item.get("alreadyLinked") else ""))
            lines.append(f"     {item['command']}")
    return lines


def _list_scheduled_lines(result: dict, arguments: dict) -> list[str]:
    from ..story_schedule_commands import schedule_line

    schedules = result.get("schedules") or []
    return [*("\t".join(["stories", "scheduled-list", str(entry.get("lineageId")), *schedule_line(entry)]) for entry in schedules),
            f"stories\tscheduled-list\t{len(schedules)} schedules\tnow {result.get('now')}\tpublication time zone {result.get('timeZone') or 'not set'}"]


def _suggest_publish_time_lines(result: dict, arguments: dict) -> list[str]:
    suggestion = result.get("suggestion")
    if not suggestion:
        return ["\t".join(["stories", "times-suggest", "none", str(result.get("reason") or "")])]
    return ["\t".join(["stories", "times-suggest", str(suggestion.get("label")), str(suggestion.get("at")),
                       f"from {suggestion.get('publications')} first publications, a mean gap of {suggestion.get('meanGapHours')} hours"])]


TEXT_RENDERERS = {
    "stories create": _create_lines,
    "stories update": _update_lines,
    "stories set-stage": _move_stage_lines,
    "stories save-revision-from-files": _save_from_files_lines,
    "stories show": _show_lines,
    "stories versions list": _versions_lines,
    "stories preview show": _preview_lines,
    "stories preview link": _preview_link_lines,
    "stories procedure show": _next_lines,
    "stories set-rating": _rating_lines,
    "stories clear-rating": _rating_lines,
    "stories notes create": _add_note_lines,
    "stories links suggest": _suggest_links_lines,
    "stories scheduled list": _list_scheduled_lines,
    "stories times suggest": _suggest_publish_time_lines,
}
