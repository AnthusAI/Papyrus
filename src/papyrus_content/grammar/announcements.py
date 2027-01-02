"""The ``papyrus announcements`` commands: the social announcements of Stories, one Announcement and one Delivery for each channel (PPY-802c06, PPY-50ce3b).

Every verb here runs one row of the operation table (``images/operations.py``), so a person at a terminal, an agent's tool and the newsroom console reach the same code and the same
gates. Every verb runs for an agent in a signed-in session as for the person.
"""
from ._flag_types import SWITCH, TEXT
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, Group, Positional, Verb

GROUP = Group("announcements", "Knowledge & Distribution", "Social announcements.",
              ("Discover", "Edit Deliveries", "Send & Correct", "Control & Budget"), cli_migrated=True, guide="announcements", sub_nouns={"scheduled": "Deliveries waiting for a time.", "history": "Announcements already made.", "deliveries": "Deliveries of an Announcement.", "testers": "Who may be sent a test copy besides you.", "copies": "Test copies of newsletter issues.", "stories": "The Announcements of a Story.", "blocked": "Announcements that cannot go.", "missed": "Stories that should have been announced and were not.", "hashtags": "Hashtags in use.", "versions": "The saved versions of an announcement.", "candidates": "The candidate posts of a draft.", "pins": "Pinned blocks of an announcement.", "threads": "X threads.", "examples": "Examples that teach the post style.", "posts": "Posts made by hand.", "budget": "The announcement budget.", "settings": "The announcement settings.", "lists": "The newsletter and subscription lists.", "learned": "What the drafter learned from people's edits, and whether an admin accepted it.", "issues": "Newsletter issues: the roundup emails of the site's lists.", "review": "The announcement review policy.", "connection": "The X account connection.", "linkedin": "The LinkedIn connection.", "opportunities": "Places on X to reply to, found for a Reference."})

S = Positional("story", "story")
D = Positional("delivery", "delivery")
MESSAGE = Positional("message", "message id")
ADDRESS = Positional("address", "address")
C = Positional("candidate", "candidate")
L = Positional("list", "list")
RULE = Positional("rule", "learned rule")
REF = Positional("reference", "reference")
PAGE = " --limit sets the size of a page; pass the next value of the last page to continue."


THREAD_GUIDE = ("threads show", "threads create", "threads save-revision", "schedule")


def _v(words: str, stage: str, summary: str, help_text: str, examples: tuple[str, ...], **options) -> Verb:
    """A verb of the group: ``words`` are the sub-noun, when it has one, and the verb."""
    *sub_noun, verb = words.split()
    if words in THREAD_GUIDE:
        options["guide"] = "x-threads"   # the whole hand-written thread flow, from the console or the command line, is one guide
    if sub_noun:
        options["sub_noun"] = sub_noun[0]
    return Verb(f"announcements:{'-'.join(words.split())}", "announcements", verb, stage, summary, help_text, examples, **options)


VERBS: tuple[Verb, ...] = (
    _v("scheduled list", "Discover", "List the Deliveries waiting for a time, soonest first.",
       "List the Deliveries that wait for a release time, soonest first: the Story, the channel, the time, the state and the words. A Delivery that is already overdue is on history. "
       "--before leaves out the ones due at or after that time. --limit sets the size of a page (1 to 100, 25 by default); pass --after the next value of the last page to continue.",
       ("papyrus announcements scheduled list", "papyrus announcements scheduled list --limit 10 --before 2026-12-14T00:00:00Z")),
    _v("history list", "Discover", "List the Announcements, newest first, and what is overdue.",
       "The Announcements list: Announcements newest first, one line for each live Delivery, and every Delivery that is overdue. A page never splits Announcements released at the same "
       "moment; --before takes the next value of the last page. Each line has the account, every attempt with its time and the channel's answer, the checks its words passed, the cost and the "
       "post's address. --text adds the words themselves (what went, or the newest draft); each is a file read, so use it with a short --limit.",
       ("papyrus announcements history list --limit 10", "papyrus announcements history list --limit 5 --text")),
    _v("preview", "Discover", "Build the exact post a Story would get, sending nothing.",
       "Build the post a Story would get (text, link with its UTM tags, length and every check) without sending or recording anything. It makes one model call, on the site's own function (its public address, URL settings and model key), from the command line and the hosted tools alike.",
       ("papyrus announcements preview story-1",), positionals=(S,)),
    _v("deliveries preview", "Discover", "Show a Delivery's words as its channel will show them.",
       "Show a Delivery's saved words, or words you give in the body (--text), the way the channel will show them, with the checks that apply to that channel. --version reads an older version; "
       "--language previews a translation. For an issue of a roundup list (template roundup) the answer is the whole message as the site would send it: subject, intro, entries, HTML and plain text, "
       "in the site's look given as --email-settings (a YAML or JSON document with the site's name, its public address, its email theme and, if you have it, its postal address); --html FILE and --plain-text FILE write the message without sending it. The reader's own links are placeholders.",
       ("papyrus announcements deliveries preview delivery-9 --version 2",
        "papyrus announcements deliveries preview delivery-9 --email-settings \"$(cat email.yaml)\" --html issue.html"), positionals=(D,), body="text",
       cli_flags={"html": "html", "plainText": "plain-text"}, local_inputs=("html", "plainText"), local_outputs={"html": "rendering.html", "plainText": "rendering.plainText"}),
    _v("stories list", "Discover", "Where a Story was announced.", "Where a Story was announced: each Announcement that announces it, one line for each live Delivery, with its review and what it waits for.",
       ("papyrus announcements stories list story-1",), positionals=(S,)),
    _v("opportunities search", "Discover", "Run one X search; list the posts and their links.",
       "Run one public X Recent Search for any query, and list the posts with their exact links, their context and the receipt. It spends from the site's "
       "separate X search allowance (reserved in full before X is asked), makes one GET, keeps the receipt in the search history, never posts and never retries. --query is the X query; one page of ten posts is asked for. --reference optionally seeds the search from an accepted Reference rated 4 or 5 stars (refused before anything is reserved if it is not). "
       "A signed-in editor or admin runs it, and so does an agent in that session; it needs X search turned on in the newsroom (Administration, Announcements, Opportunities search) and no other grant. --request-id names the request: "
       "the site admits one id once, so a repeat is refused before anything is reserved.",
       ("papyrus announcements opportunities search --query \"independent audit -is:retweet\"", "papyrus announcements opportunities search --query \"independent audit\" --reference reference-1")),
    _v("blocked list", "Discover", "List the Stories that qualified and are waiting.", "List the Stories that qualified for X and are waiting, each with its reason and the next step that moves it for that reason (resume for a pause, the words or the Story for a failed check). Resuming, a bigger budget or a reconnected account puts them back to ready.",
       ("papyrus announcements blocked list",)),
    _v("explain", "Discover", "Why a Story was or was not announced.", "Give --story to learn why a Story was or was not announced, for each channel, naming the rule; or --delivery to learn what a Delivery's draft read. Reads the rules and writes nothing.",
       ("papyrus announcements explain --story story-1",)),
    _v("missed list", "Discover", "List the Stories that met a rule and were never announced.",
       "List the Stories that meet an announcement rule and have no Delivery a day after they could be announced, each with the rule that matches and the command that explains it. --days sets how far back to look (14), --quiet-hours how long a Story may wait (24). It lists only: it wakes nothing and posts nothing.",
       ("papyrus announcements missed list", "papyrus announcements missed list --days 30 --quiet-hours 48")),
    _v("hashtags list", "Discover", "List the hashtags a Story's announcement may use.", "List the hashtags a Story's announcement may use: its accepted tagged concepts, most-used first.",
       ("papyrus announcements hashtags list story-1",), positionals=(S,)),
    _v("versions list", "Discover", "List a Delivery's versions and candidates.", "List a Delivery's versions and candidates: who saved each, when, what it replaced and which blocks are pinned. With --version or --candidate, that one's words.",
       ("papyrus announcements versions list delivery-9",), positionals=(D,)),
    _v("save-revision", "Edit Deliveries", "Save a Delivery's words as the next version.",
       "Save the words (the body, or --text) as the Delivery's next version; --replaces is the version you read. With --candidate the text or picture (--image-key) is kept beside the draft as a candidate "
       "and nothing changes. A Delivery that is locked or no longer live refuses.", ("papyrus announcements save-revision delivery-9 --replaces 2",), positionals=(D,), body="text"),
    _v("candidates select", "Edit Deliveries", "Choose one candidate as the Delivery's words.",
       "Choose one candidate as the Delivery's words: a new version replacing the version --replaces names. The other candidates are kept.",
       ("papyrus announcements candidates select delivery-9 candidate-2 --replaces 2",), positionals=(D, C)),
    _v("pins update", "Edit Deliveries", "Change or unpin a block a person pinned.",
       "Change a block a person pinned (the new words are the body) or unpin it with --unpin, as the next version. --replaces is the version you read and --block the block's number.",
       ("papyrus announcements pins update delivery-9 --replaces 2 --block 1 --unpin",), positionals=(D,), body="text"),
    _v("unlock", "Edit Deliveries", "Unlock a Delivery so it can be edited again.", "Unlock a Delivery after its lock time, so it can be edited again. --lock-at and --release-at move those times.",
       ("papyrus announcements unlock delivery-9",), positionals=(D,)),
    _v("threads show", "Edit Deliveries", "Show a thread Delivery as the posts to edit.",
       "Print a thread Delivery as a YAML document (--json for the data): its delivery and version, the Story's link, the posts (each with text, kind lead, illustration, summary or link, and picture with source, "
       "dark source, alt and caption, or null) and the illustrations a post may carry. --version reads an older version. Edit the posts, then threads save-revision with the document as the body.",
       ("papyrus announcements threads show delivery-9", "papyrus announcements threads show delivery-9 --version 2"), positionals=(D,)),
    _v("threads create", "Edit Deliveries", "Write the X thread for a Story before it publishes.",
       "Write the X thread for a Story that is not yet published (or is): its X Delivery as a draft, made by you, on the Story's one Announcement, which goes out when the Story publishes, at the time "
       "schedule gives it, under the publication's review and whatever the Story's rating. With no body it starts with only the post that carries the Story's link, to write the posts before; a body (--body-file F, or - for "
       "standard input) of posts, as threads show prints them, saves them as given. An automatic single post that has not gone is replaced by it; a Story already announced on X, or whose announcement was "
       "withdrawn, is refused in words, because a thread would be a second announcement. Then threads show, threads save-revision, deliveries preview and schedule take the Delivery it names. A person, or an agent acting for the signed-in person (--agent NAME records it as {person} via cli (NAME)); whether the thread then goes out is the publication's review, as for any Delivery.",
       ("papyrus announcements threads create slow-water",), positionals=(S,), body="changes"),
    _v("threads save-revision", "Edit Deliveries", "Save the whole thread as the Delivery's next version.",
       "Save the thread as the Delivery's next version: the body (--body-file F, or - for standard input) is the YAML or JSON document threads show prints, whose posts are saved; --replaces is the version you read. "
       "It is refused, with every problem in words and nothing saved, unless the Story's link is once in the last post and nowhere else, every picture is one of the Story's published illustrations with alt text "
       "and used once, every post fits X's weight and there are at least two posts. Posts may be added, removed and reordered, and pictures attached, replaced or removed. The link is the Story's published canonical address (link in threads show). An agent acting for the signed-in person (--agent NAME records it as {person} via cli (NAME)) replaces what an agent or threads create wrote and keeps what a person pinned; the thread as it would be saved is the one checked.",
       ("papyrus announcements threads save-revision delivery-9 --replaces 3",), positionals=(D,), body="changes"),
    _v("schedule", "Edit Deliveries", "Move a Delivery's release to a time.",
       "Move a Delivery's release (and its lock, which keeps its distance) to --at: an ISO time with its offset, or a local time such as \"2026-12-14 09:00\" with --zone America/New_York. Refused for a past time, a time with no "
       "offset and no zone, and a Delivery that has gone. The answer names every other post of the account closer than its post spacing. A person, or an agent acting for the signed-in person (--agent NAME records it as {person} via cli (NAME)); whether the Delivery then goes out is the publication's review: soft at its lock time unless a person stops it, hard when a person releases it.",
       ("papyrus announcements schedule delivery-9 --at 2026-12-14T09:00:00-05:00", "papyrus announcements schedule delivery-9 --at \"2026-12-14 09:00\" --zone America/New_York"), positionals=(D,)),
    _v("examples create", "Edit Deliveries", "Say how far a person's edit should teach later drafts.",
       "Say how far what a person changed in an announcement should reach, so later drafts follow it: --scope is this one Delivery (written with an underscore), its channel, its kind or the whole publication. With no scope the edit stays a candidate that "
       "changes nothing.", ("papyrus announcements examples create delivery-9 --scope channel --reason \"Shorter is better\"",), positionals=(D,)),
    _v("set-preferred-version", "Edit Deliveries", "Save how a sent Delivery should have read.",
       "Save how a Delivery that went out should have read (the body) as a preferred version that is never sent. It teaches later drafts and changes no public text. --replaces is the version that went; --scope and --reason are as for examples create.",
       ("papyrus announcements set-preferred-version delivery-9 --replaces 2 --scope kind",), positionals=(D,), body="text"),
    _v("release", "Send & Correct", "Release a Delivery now.", "Hand a Delivery to its channel now, ahead of its release time.", ("papyrus announcements release delivery-9",), positionals=(D,)),
    _v("retry", "Send & Correct", "Try a failed Delivery again.",
       "Try a failed Delivery again: it goes back to ready and the next try is the next attempt; the attempts so far stay in its log. A Delivery whose draft was blocked by a failed check is not retried.",
       ("papyrus announcements retry delivery-9",), positionals=(D,)),
    _v("recheck", "Edit Deliveries", "Run the facts check on a Delivery's newest words.",
       "Run the facts check on the newest words of an X Delivery, against the Story it is about. A pass takes a Delivery that a failed check blocked back to ready under the review it has; a failure says which "
       "sentence of this version the Story does not support. Saving new words (save-revision) runs the same check on the saved version; this is for words saved earlier. It makes one model call and sends nothing.",
       ("papyrus announcements recheck delivery-9",), positionals=(D,)),
    _v("withdraw", "Send & Correct", "Withdraw a Delivery.", "Withdraw a Delivery: stop one that has not gone, or take back one that went where the channel can (a post on X is deleted).",
       ("papyrus announcements withdraw delivery-9",), positionals=(D,)),
    _v("correct", "Send & Correct", "Correct a Delivery that went, with a new public text.",
       "Correct a Delivery that went: the body is the new public text, which supersedes the one that went. It is checked like a new Delivery's.", ("papyrus announcements correct delivery-9",),
       positionals=(D,), body="text"),
    _v("posts create", "Send & Correct", "Record the address of a post a person made by hand.",
       "Record the address (--url) of a post a person made by hand for a manual Delivery: it becomes sent and its attempt names the signed-in person.",
       ("papyrus announcements posts create delivery-9 --url https://x.com/example/status/1",), positionals=(D,)),
    _v("pause", "Control & Budget", "Pause announcements.", "Pause announcements: nothing is posted, and a Delivery that comes due waits as Blocked: paused. --reason is kept with who paused and when.",
       ("papyrus announcements pause --reason \"Wrong figures in the digest\"",)),
    _v("resume", "Control & Budget", "Resume announcements.", "Resume announcements and put back the Deliveries that waited. --reason is kept with who resumed and when.",
       ("papyrus announcements resume --reason \"Fixed\"",)),
    _v("budget show", "Control & Budget", "Show the mode, the pause, the cycle's spend and the connected account.", "Show the mode, the pause, the cycle's spend against the budget and the connected account.",
       ("papyrus announcements budget show",)),
    _v("set-budget", "Control & Budget", "Set the announcement budget.",
       "Set what announcements may spend in a billing cycle: --amount is US dollars with cents (10.00), and --billing-cycle-day the day of the month the cycle starts.",
       ("papyrus announcements set-budget --amount 10.00 --billing-cycle-day 1",), flags={"budget": "amount"}),
    _v("settings show", "Control & Budget", "Show the announcement settings.", "Show the mode, the rules (numbered, each with its Story types, sections, bar and when it took effect), the account, the budget, the prices and the pause.",
       ("papyrus announcements settings show",)),
    _v("settings update", "Control & Budget", "Change the announcement settings.",
       "Change the settings. The body is a YAML or JSON document of the settings that are lists and records: the rules to add, change and remove, the prices, the spacing and the edit windows; the flags "
       "set the scalar ones and win over the document. Every rule is checked and every problem listed.",
       ("papyrus announcements settings update --mode on",), body="changes"),
    _v("settings check", "Control & Budget", "Check a settings change without saving it.",
       "Check a settings change and show the settings as they would be, saving nothing. It takes the same flags and body as settings update.", ("papyrus announcements settings check --mode on",), body="changes"),
    _v("lists show", "Control & Budget", "Show the site's newsletter and subscription lists.",
       "Show each list's cadence (each, daily or weekly), send time and time zone, rule, working document and rung, and the version of the lists. Name one list to show only it.",
       ("papyrus announcements lists show", "papyrus announcements lists show daily"), positionals=(L,)),
    _v("lists check", "Control & Budget", "Check a list's settings without saving them.",
       "Check a list's settings, given as a YAML or JSON entry in the body (or --body-file; the entry is required: read the current one with lists show LIST), through every check a save makes, and show what would change. Saves nothing.",
       ("papyrus announcements lists check daily",), positionals=(L,), body="entry"),
    _v("lists assemble", "Edit Deliveries", "Make or refill a list's coming issue now.",
       "Run the assembler for one periodic list on demand: it makes the coming issue's Announcement and a draft email Delivery, or adds what is new to the one that exists, from the Stories that qualify (best rated first; "
       "a list that never sent reads its own last week or day). It prints the issue's entries, the Stories it left out and why, and the Delivery's id. It is draft work and never approves or sends: look at the issue "
       "with deliveries preview and release it with release. A list set to a rung below draft only says what it would add. A draft that is over the list's size limit is rebuilt to fit: the machine's own "
       "unpinned Stories leave it, the worst ranked first, and are listed as left out for size; a Story a person wrote or pinned stays (the answer says when those alone are too big), and an issue a person "
       "approved is not touched. --dry-run says what the run would keep, take out and leave out, and writes nothing.",
       ("papyrus announcements lists assemble weekly", "papyrus announcements lists assemble weekly --dry-run"), positionals=(L,)),
    _v("lists update", "Control & Budget", "Add a list or replace one whole.",
       "Add a list or replace one whole with the entry in the body (or --body-file; required), with a --reason. A new list has no readers until they choose it; a change to its time is the next send's, never one already decided. "
       "There is no --dry-run: run lists check with the same entry first. An editor or an admin, a person or an agent acting for one.", ("papyrus announcements lists update daily --reason \"The daily summary\"",), positionals=(L,), body="entry"),
    _v("lists delete", "Control & Budget", "Remove a list from the site's settings.",
       "Remove a list, with a --reason. Its schedule entry goes at the next reconcile; what it already decided stays. An editor or an admin, a person or an agent acting for one.", ("papyrus announcements lists delete daily --reason \"Not wanted\"",), positionals=(L,)),
    _v("learned show", "Control & Budget", "Show the learned rules.",
       "Show the rules the announce drafter learned from people's edits, each with the Deliveries that show it and where it stands (proposed, accepted, rejected or retired). Name a rule, or --state, to narrow. "
       "Only an accepted rule reaches the drafter.", ("papyrus announcements learned show", "papyrus announcements learned show --state proposed"), flags={"rule": "rule"}),
    _v("learned propose", "Control & Budget", "Propose a rule for the drafter.",
       "Propose a rule with --channel, --kind, --guidance, --reason and the Deliveries that show it (--evidence, their ids separated by commas; --against for any that argue against it). It starts as guidance or warn, never as a check that "
       "refuses a post, and has no effect until an admin accepts it. The same words for the same channel and kind are one rule; a rejected one is refused unless a new Delivery shows it.",
       ("papyrus announcements learned propose --channel x --kind story_published --guidance \"Open with what changed.\" --reason \"Two edits agree\" --evidence delivery-1,delivery-2",)),
    _v("learned list", "Control & Budget", "List everything the drafter has learned, and how each is doing.",
       "List the active examples and the learned rules (accepted or retired) for a channel (--channel x, and --kind for the kind of announcement), each with who, when and its health: of the drafts written under it, how many "
       "were sent unedited, how many a person changed and how many have not gone out. Health is read from the stored Deliveries each time.", ("papyrus announcements learned list",)),
    _v("examples stop", "Control & Budget", "Turn an example off.",
       "Turn an example off with a --reason: the next draft does not read it, and the Delivery's history records who and why. Only an active example can be turned off; to retire a learned rule use learned retire.",
       ("papyrus announcements examples stop announcement-1#x#handle#g1 --reason \"It no longer matches how we write\"",), positionals=(D,)),
    _v("learned learn", "Control & Budget", "Run the learner now.",
       "Read what people changed in earlier posts and propose the rules those edits teach, each tested against the posts people approved unchanged. It only proposes: one edit with no stated reason proposes nothing, "
       "and nothing it proposes has any effect until an admin accepts it. Shows what it proposed and what it left out, with why.", ("papyrus announcements learned learn", "papyrus announcements learned learn --channel x --kind story_published")),
    _v("learned accept", "Control & Budget", "Accept a proposed rule.", "Accept a proposed rule, with a --reason: from the next draft the drafter for its channel reads it. An admin only, a person or an agent in that admin's session.",
       ("papyrus announcements learned accept rule-0123 --reason \"Matches how we write\"",), positionals=(RULE,)),
    _v("learned reject", "Control & Budget", "Reject a proposed rule.", "Reject a proposed rule, with a --reason. It is remembered: the same words are not proposed again unless a Delivery not seen before shows them. An admin only.",
       ("papyrus announcements learned reject rule-0123 --reason \"Too narrow\"",), positionals=(RULE,)),
    _v("learned retire", "Control & Budget", "Retire an accepted rule.", "Retire an accepted rule at any time, with a --reason: the next draft does not read it. Drafts already made keep their text. An admin only.",
       ("papyrus announcements learned retire rule-0123 --reason \"No longer wanted\"",), positionals=(RULE,)),
    _v("review show", "Control & Budget", "Show the announcement review policy.", "Show the publication's announcement review and each override, and what a channel, kind and list would get with --channel, --kind and --list.",
       ("papyrus announcements review show --channel x",)),
    _v("set-review", "Control & Budget", "Set the announcement review.",
       "Set the announcement review (--approval none, soft, hard or inherit) for the publication, or for one --channel, --kind or --list, with a reason. It applies to Announcements made afterwards. "
       "An agent acting on a person's instruction names them with --on-instruction-of and quotes them with --quote, and names itself with --agent.",
       ("papyrus announcements set-review --approval soft --channel x --reason \"Review every post for now\"",)),
    _v("set-delivery-review", "Control & Budget", "Change the review of one Delivery that has not gone.", "Change the review (--approval none, soft or hard) of one Delivery that has not gone. The publication's policy and the other Deliveries do not change.",
       ("papyrus announcements set-delivery-review delivery-9 --approval hard",), positionals=(D,)),
    _v("connection show", "Control & Budget", "Print the page where the X account is connected.", "Print the newsroom page where the X account is connected. Connecting is a browser step; nothing is connected from here.",
       ("papyrus announcements connection show",)),
    _v("issues list", "Discover", "List the newsletter issues with their list, status and console link.",
       "List the site's newsletter issues (the roundup emails of its lists), newest first: the id (a Delivery id), the list, its status (draft, scheduled, sending, sent, stopped, cancelled), the send time, "
       "the counts and a note, and each issue's console link (the draft editor). --list-id and --status narrow the list and --limit (1 to 200, 50 by default) sizes it. It reads the "
       "site's announcement records, so it works on every site whichever plugin sends its mail, and is for editors and admins. An issue that is not here yet is made with lists assemble.",
       ("papyrus announcements issues list", "papyrus announcements issues list --list-id weekly --status draft")),
    _v("issues show", "Discover", "Show one newsletter issue and its console link.",
       "Show one newsletter issue by its id: its list, status, send time, counts, who approved it and whether it was edited after, its lead and the titles of its entries, and its console link. Read the id from issues list.",
       ("papyrus announcements issues show delivery-9",), positionals=(D,)),
    _v("deliveries test-send", "Send & Correct", "Mail one test copy of a newsletter issue to the signed-in account.",
       "Mail one copy of the issue's newest words to the address of the account signed in here (never to an address you give): the subject starts with [Test], the footer links do not work, there are no "
       "unsubscribe headers and nothing is recorded as a send. It does not approve, schedule or release the issue and reaches no reader. It is the console's Test send, for editors and admins; "
       "the site's postal address must be set, the issue must have entries and your account must have a verified email address. The copy is rendered as a real issue is: the site's name, theme, footer and "
       "postal address. --dry-run checks and renders it and sends nothing. Preview first with deliveries preview.", ("papyrus announcements deliveries test-send delivery-9", "papyrus announcements deliveries test-send delivery-9 --dry-run"), positionals=(D,)),
    _v("deliveries render", "Discover", "Show the exact HTML and text of an issue's email as it would go.",
       "Return the subject, the HTML, the plain text and the size of the issue's email, rendered by the site as a real issue is (its name, theme, footer and postal address; the footer links are the "
       "inactive ones of a test copy). Nothing is mailed, recorded, approved or scheduled. Look at it, and render the HTML at phone and tablet width, before any deliveries test-send. "
       "For editors and admins, signed in with papyrus login. Unlike deliveries preview, it needs no email settings from you.",
       ("papyrus announcements deliveries render delivery-9",), positionals=(D,)),
    _v("copies show", "Send & Correct", "Show what the mail provider reported for one test copy.",
       "Show what became of one test copy, by the message id that deliveries test-send answered with: delivered, delayed, bounced, complained, rejected, or not confirmed (the provider has said nothing yet), "
       "with each event and its time. Only copies sent after this was kept are known. It reads nothing about readers' mail.",
       ("papyrus announcements copies show 0100019b-example",), positionals=(MESSAGE,)),
    _v("testers list", "Send & Correct", "List the addresses besides yours that may be sent a test copy.",
       "List the site's tester list: the addresses an admin allowed to be sent a test copy with deliveries test-send --to, in addition to your own verified address.",
       ("papyrus announcements testers list",)),
    _v("testers create", "Send & Correct", "Allow an address to be sent test copies (admins).",
       "Put one address on the site's tester list (admins only, at most 10). A test copy goes only to the signed-in account's own verified address or to a listed one, never to any address given on the command.",
       ("papyrus announcements testers create reviewer@example.com",), positionals=(ADDRESS,)),
    _v("testers delete", "Send & Correct", "Stop allowing an address to be sent test copies (admins).",
       "Take one address off the site's tester list (admins only).", ("papyrus announcements testers delete reviewer@example.com",), positionals=(ADDRESS,)),
    _v("linkedin show", "Control & Budget", "Show the LinkedIn connection and how long its access lasts.",
       "Show who posts on LinkedIn (a company page or a member), whether it is connected, the permissions LinkedIn granted, the days of access left and the warning that comes ten days before they run out. Never a secret.",
       ("papyrus announcements linkedin show",)),
    _v("linkedin author", "Control & Budget", "Choose who posts on LinkedIn: a company page or a member.",
       "Choose who posts on LinkedIn: --author-type organization with --author-id <the company page's numeric id> (the default), or --author-type person for the member who signs in. Changing it forgets the earlier connection.",
       ("papyrus announcements linkedin author --author-type organization --author-id 5515715",)),
    _v("linkedin mode", "Control & Budget", "Choose whether Stories are announced on LinkedIn.",
       "Choose --mode off (the default), as a dry run (builds and checks the posts, sends nothing; type the value with an underscore) or on. Dry run and On need LinkedIn connected. LinkedIn's mode is its own: X's mode does not turn it on.",
       ("papyrus announcements linkedin mode --mode dry_run",)),
    _v("linkedin connect", "Control & Budget", "Start signing in to LinkedIn and print the address to open.",
       "Print the address to open, signed in to LinkedIn as the company page's admin (or as the member), the redirect address to register at LinkedIn and the state to bring back. Needs the app's keys and the author first.",
       ("papyrus announcements linkedin connect",)),
    _v("linkedin complete", "Control & Budget", "Finish signing in to LinkedIn with the code LinkedIn gave.",
       "Finish signing in with --code (the code in the address LinkedIn sent you to), --state and --redirect-uri (both printed by linkedin connect). Checks the permission granted and stores the tokens.",
       ("papyrus announcements linkedin complete --code CODE --state STATE --redirect-uri URL",)),
    _v("linkedin disconnect", "Control & Budget", "Forget the LinkedIn tokens and pause LinkedIn announcements.",
       "Forget the LinkedIn tokens and pause LinkedIn announcements. Sign in again with linkedin connect.", ("papyrus announcements linkedin disconnect",)),
    wrapped("announcements", "save-linkedin-app-keys", "announcements.cli:save_linkedin_app_keys_command", "Control & Budget", "Save the LinkedIn app's client ID and secret.",
            "Save the LinkedIn app's client ID and secret together (admins). At a terminal it asks for the ID and the hidden secret; otherwise the secret is read from PAPYRUS_LINKEDIN_CLIENT_SECRET or "
            "standard input, never a flag.", lane=CLI_ANY, writes=True, note="", options={"client-id": TEXT, "dry-run": SWITCH, "input-file": TEXT}),
    wrapped("announcements", "save-x-app-keys", "announcements.cli:save_app_keys_command", "Control & Budget", "Save the X app's client ID and secret.",
            "Save the X app's client ID and secret together (admins). At a terminal it asks for the ID and the hidden secret; otherwise the secret is read from PAPYRUS_X_CLIENT_SECRET or "
            "standard input, never a flag.", lane=CLI_ANY, writes=True, note="", options={"client-id": TEXT, "dry-run": SWITCH, "input-file": TEXT}),
)

def _thread_yaml(result: dict, arguments: dict) -> list[str]:
    return str(result["yaml"]).rstrip("\n").split("\n")


def _preview_lines(result: dict, arguments: dict) -> list[str]:
    """A thread's preview as a person reads it: each post numbered N/M with its weight, picture and checks, then the checks of the whole and the cost. Any other preview is the answer as JSON."""
    import json

    shown = result.get("thread")
    issue = result.get("rendering") or {}
    if "html" in issue:   # an issue of a roundup list: the message is long, so the terminal gets its outline and --html or --plain-text FILE gets the message itself
        lines = [f"{result['id']} version {result['version']}: an issue of {issue['listName']}", f"subject: {issue['subject']}", f"intro: {issue['intro']}", f"entries: {len(issue['entries'])}"]
        lines += [f"  {number}. {entry['title'] or '(a note)'}" + (f"  {entry['url']}" if entry["url"] else "") for number, entry in enumerate(issue["entries"], 1)]
        written = result.get("written") or {}
        lines += [f"wrote {name}: {target}" for name, target in written.items()] or ["The message is in the JSON answer (--json), or write it with --html FILE and --plain-text FILE."]
        return [*lines, "passed" if result["passed"] else "not passed"]
    if not shown:
        return json.dumps(result, indent=2, ensure_ascii=False, default=str).split("\n")
    lines = [f"{result['id']} version {result['version']}: {shown['words']}", f"link: {shown.get('link') or 'none'}", ""]
    for post in shown["posts"]:
        lines.append(f"[{post['label']}] {post['kind']}  weight {post['weight']} of {post['limit']}" + (f", {post['over']} over" if post["over"] else ""))
        lines += [f"    {line}" for line in post["text"].split("\n")]
        if post["picture"]:
            lines.append(f"    picture: {post['picture']['source']}" + (f" (dark {post['picture']['sourceDark']})" if post["picture"].get("sourceDark") else "") + f"; alt: {post['picture']['alt'] or 'MISSING'}")
        lines += [f"    {check['name']}: {problem}" for check in post["checks"] for problem in check["problems"]]
    lines.append("")
    lines += [f"{'ok' if check['passed'] else 'FAILED'}  {check['name']}" + "".join(f"\n      {problem}" for problem in check["problems"]) for check in shown["checks"]]
    lines += ["", shown["estimateWords"], "passed" if result["passed"] else "not passed"]
    return lines


TEXT_RENDERERS = {"announcements threads show": _thread_yaml, "announcements deliveries preview": _preview_lines}
