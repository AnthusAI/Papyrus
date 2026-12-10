"""The ``papyrus announcements`` commands: the social announcements of Stories, one Announcement and one Delivery for each channel (PPY-802c06, PPY-50ce3b).

Every verb here runs one row of the operation table (``images/operations.py``), so a person at a terminal, an agent's tool and the newsroom console reach the same code and the same
gates. A verb that only a person may run is refused an agent with ``human_required``.
"""
from ._wrapped import wrapped
from ..command_registry import CLI_ANY, Former, Group, Positional, Verb

GROUP = Group("announcements", "Knowledge & Distribution", "Social announcements.",
              ("Discover", "Edit Deliveries", "Send & Correct", "Control & Budget"), cli_migrated=True, guide="announcements")

S = Positional("story", "story")
D = Positional("delivery", "delivery")
C = Positional("candidate", "candidate")
PERSON = " Only a person may do this; an agent is refused and should ask a person."
PAGE = " --limit sets the size of a page; pass the next value of the last page to continue."


THREAD_GUIDE = ("show-thread", "start-thread", "save-thread", "schedule")


def _v(name: str, stage: str, summary: str, help_text: str, examples: tuple[str, ...], **options) -> Verb:
    if name in THREAD_GUIDE:
        options["guide"] = "x-threads"   # the whole hand-written thread flow, from the console or the command line, is one guide
    return Verb(f"announcements:{name}", "announcements", name, stage, summary, help_text, examples, **options)


VERBS: tuple[Verb, ...] = (
    _v("list-scheduled", "Discover", "List the Deliveries waiting for a time, soonest first.",
       "List the Deliveries that wait for a release time, soonest first: the Story, the channel, the time, the state and the words. A Delivery that is already overdue is on history. "
       "--before leaves out the ones due at or after that time. --limit sets the size of a page (1 to 100, 25 by default); pass --after the next value of the last page to continue.",
       ("papyrus announcements list-scheduled", "papyrus announcements list-scheduled --limit 10 --before 2026-12-14T00:00:00Z")),
    _v("history", "Discover", "List the Announcements, newest first, and what is overdue.",
       "The Announcements list: Announcements newest first, one line for each live Delivery, and every Delivery that is overdue. A page never splits Announcements released at the same "
       "moment; --before takes the next value of the last page.", ("papyrus announcements history --limit 10",)),
    _v("preview", "Discover", "Build the exact post a Story would get, sending nothing.",
       "Build the post a Story would get (text, link with its UTM tags, length and every check) without sending or recording anything. It makes one model call. Not offered on the hosted tools.",
       ("papyrus announcements preview story-1",), positionals=(S,)),
    _v("preview-delivery", "Discover", "Show a Delivery's words as its channel will show them.",
       "Show a Delivery's saved words, or words you give in the body (--text), the way the channel will show them, with the checks that apply to that channel. --version reads an older version; "
       "--language previews a translation.", ("papyrus announcements preview-delivery delivery-9 --version 2",), positionals=(D,), body="text"),
    _v("list-for-story", "Discover", "Where a Story was announced.", "Where a Story was announced: each Announcement that announces it, one line for each live Delivery, with its review and what it waits for.",
       ("papyrus announcements list-for-story story-1",), positionals=(S,)),
    _v("list-blocked", "Discover", "List the Stories that qualified and are waiting.", "List the Stories that qualified for X and are waiting, each with its reason and the next step that moves it for that reason (resume for a pause, the words or the Story for a failed check). Resuming, a bigger budget or a reconnected account puts them back to ready.",
       ("papyrus announcements list-blocked",)),
    _v("explain", "Discover", "Why a Story was or was not announced.", "Give --story to learn why a Story was or was not announced, for each channel, naming the rule; or --delivery to learn what a Delivery's draft read. Reads the rules and writes nothing.",
       ("papyrus announcements explain --story story-1",)),
    _v("list-hashtags", "Discover", "List the hashtags a Story's announcement may use.", "List the hashtags a Story's announcement may use: its accepted tagged concepts, most-used first.",
       ("papyrus announcements list-hashtags story-1",), positionals=(S,)),
    _v("list-versions", "Discover", "List a Delivery's versions and candidates.", "List a Delivery's versions and candidates: who saved each, when, what it replaced and which blocks are pinned. With --version or --candidate, that one's words.",
       ("papyrus announcements list-versions delivery-9",), positionals=(D,)),
    _v("save-draft", "Edit Deliveries", "Save a Delivery's words as the next version.",
       "Save the words (the body, or --text) as the Delivery's next version; --replaces is the version you read. With --candidate the text or picture (--image-key) is kept beside the draft as a candidate "
       "and nothing changes. A Delivery that is locked or no longer live refuses.", ("papyrus announcements save-draft delivery-9 --replaces 2",), positionals=(D,), body="text"),
    _v("choose-candidate", "Edit Deliveries", "Choose one candidate as the Delivery's words.",
       "Choose one candidate as the Delivery's words: a new version replacing the version --replaces names. The other candidates are kept.",
       ("papyrus announcements choose-candidate delivery-9 candidate-2 --replaces 2",), positionals=(D, C)),
    _v("change-pinned-block", "Edit Deliveries", "Change or unpin a block a person pinned.",
       "Change a block a person pinned (the new words are the body) or unpin it with --unpin, as the next version. --replaces is the version you read and --block the block's number." + PERSON,
       ("papyrus announcements change-pinned-block delivery-9 --replaces 2 --block 1 --unpin",), positionals=(D,), body="text"),
    _v("unlock", "Edit Deliveries", "Unlock a Delivery so it can be edited again.", "Unlock a Delivery after its lock time, so it can be edited again. --lock-at and --release-at move those times." + PERSON,
       ("papyrus announcements unlock delivery-9",), positionals=(D,)),
    _v("show-thread", "Edit Deliveries", "Show a thread Delivery as the posts to edit.",
       "Print a thread Delivery as a YAML document (--json for the data): its delivery and version, the Story's link, the posts (each with text, kind lead, illustration, summary or link, and picture with source, "
       "dark source, alt and caption, or null) and the illustrations a post may carry. --version reads an older version. Edit the posts, then save-thread with the document as the body.",
       ("papyrus announcements show-thread delivery-9", "papyrus announcements show-thread delivery-9 --version 2"), positionals=(D,)),
    _v("start-thread", "Edit Deliveries", "Write the X thread for a Story before it publishes.",
       "Write the X thread for a Story that is not yet published (or is): its X Delivery as a draft, made by you, on the Story's one Announcement, which goes out when the Story publishes, at the time "
       "schedule gives it, under the publication's review and whatever the Story's rating. With no body it starts with only the post that carries the Story's link, to write the posts before; a body (--body-file F, or - for "
       "standard input) of posts, as show-thread prints them, saves them as given. An automatic single post that has not gone is replaced by it; a Story already announced on X, or whose announcement was "
       "withdrawn, is refused in words, because a thread would be a second announcement. Then show-thread, save-thread, preview-delivery and schedule take the Delivery it names. A person, or an agent acting for the signed-in person (--agent NAME records it as {person} via cli (NAME)); whether the thread then goes out is the publication's review, as for any Delivery.",
       ("papyrus announcements start-thread slow-water",), positionals=(S,), body="changes"),
    _v("save-thread", "Edit Deliveries", "Save the whole thread as the Delivery's next version.",
       "Save the thread as the Delivery's next version: the body (--body-file F, or - for standard input) is the YAML or JSON document show-thread prints, whose posts are saved; --replaces is the version you read. "
       "It is refused, with every problem in words and nothing saved, unless the Story's link is once in the last post and nowhere else, every picture is one of the Story's published illustrations with alt text "
       "and used once, every post fits X's weight and there are at least two posts. Posts may be added, removed and reordered, and pictures attached, replaced or removed. An agent's save is a redraft over what a person pinned.",
       ("papyrus announcements save-thread delivery-9 --replaces 3",), positionals=(D,), body="changes"),
    _v("schedule", "Edit Deliveries", "Move a Delivery's release to a time.",
       "Move a Delivery's release (and its lock, which keeps its distance) to --at: an ISO time with its offset, or a local time such as \"2026-12-14 09:00\" with --zone America/New_York. Refused for a past time, a time with no "
       "offset and no zone, and a Delivery that has gone. The answer names every other post of the account closer than its post spacing. A person, or an agent acting for the signed-in person (--agent NAME records it as {person} via cli (NAME)); whether the Delivery then goes out is the publication's review: soft at its lock time unless a person stops it, hard when a person releases it.",
       ("papyrus announcements schedule delivery-9 --at 2026-12-14T09:00:00-05:00", "papyrus announcements schedule delivery-9 --at \"2026-12-14 09:00\" --zone America/New_York"), positionals=(D,)),
    _v("record-example", "Edit Deliveries", "Say how far a person's edit should teach later drafts.",
       "Say how far what a person changed in an announcement should reach, so later drafts follow it: --scope is this one Delivery (written with an underscore), its channel, its kind or the whole publication. With no scope the edit stays a candidate that "
       "changes nothing." + PERSON, ("papyrus announcements record-example delivery-9 --scope channel --reason \"Shorter is better\"",), positionals=(D,)),
    _v("save-preferred-version", "Edit Deliveries", "Save how a sent Delivery should have read.",
       "Save how a Delivery that went out should have read (the body) as a preferred version that is never sent. It teaches later drafts and changes no public text. --replaces is the version that went; --scope and --reason are as for record-example." + PERSON,
       ("papyrus announcements save-preferred-version delivery-9 --replaces 2 --scope kind",), positionals=(D,), body="text"),
    _v("release", "Send & Correct", "Release a Delivery now.", "Hand a Delivery to its channel now, ahead of its release time.", ("papyrus announcements release delivery-9",), positionals=(D,)),
    _v("retry", "Send & Correct", "Try a failed Delivery again.",
       "Try a failed Delivery again: it goes back to ready and the next try is the next attempt; the attempts so far stay in its log. A Delivery whose draft was blocked by a failed check is not retried." + PERSON,
       ("papyrus announcements retry delivery-9",), positionals=(D,)),
    _v("withdraw", "Send & Correct", "Withdraw a Delivery.", "Withdraw a Delivery: stop one that has not gone, or take back one that went where the channel can (a post on X is deleted).",
       ("papyrus announcements withdraw delivery-9",), positionals=(D,)),
    _v("correct", "Send & Correct", "Correct a Delivery that went, with a new public text.",
       "Correct a Delivery that went: the body is the new public text, which supersedes the one that went. It is checked like a new Delivery's.", ("papyrus announcements correct delivery-9",),
       positionals=(D,), body="text"),
    _v("record-manual-post", "Send & Correct", "Record the address of a post a person made by hand.",
       "Record the address (--url) of a post a person made by hand for a manual Delivery: it becomes sent and its attempt names the signed-in person." + PERSON,
       ("papyrus announcements record-manual-post delivery-9 --url https://x.com/example/status/1",), positionals=(D,)),
    _v("pause", "Control & Budget", "Pause announcements.", "Pause announcements: nothing is posted, and a Delivery that comes due waits as Blocked: paused. --reason is kept with who paused and when.",
       ("papyrus announcements pause --reason \"Wrong figures in the digest\"",)),
    _v("resume", "Control & Budget", "Resume announcements.", "Resume announcements and put back the Deliveries that waited. --reason is kept with who resumed and when." + PERSON,
       ("papyrus announcements resume --reason \"Fixed\"",)),
    _v("show-budget", "Control & Budget", "Show the mode, the pause, the cycle's spend and the connected account.", "Show the mode, the pause, the cycle's spend against the budget and the connected account.",
       ("papyrus announcements show-budget",)),
    _v("set-budget", "Control & Budget", "Set the announcement budget.",
       "Set what announcements may spend in a billing cycle: --amount is US dollars with cents (10.00), and --billing-cycle-day the day of the month the cycle starts." + PERSON,
       ("papyrus announcements set-budget --amount 10.00 --billing-cycle-day 1",), flags={"budget": "amount"}),
    _v("show-settings", "Control & Budget", "Show the announcement settings.", "Show the mode, the rules (numbered, each with its Story types, sections, bar and when it took effect), the account, the budget, the prices and the pause.",
       ("papyrus announcements show-settings",)),
    _v("update-settings", "Control & Budget", "Change the announcement settings.",
       "Change the settings. The body is a YAML or JSON document of the settings that are lists and records: the rules to add, change and remove, the prices, the spacing and the edit windows; the flags "
       "set the scalar ones and win over the document. Every rule is checked and every problem listed." + PERSON,
       ("papyrus announcements update-settings --mode on",), body="changes"),
    _v("check-settings", "Control & Budget", "Check a settings change without saving it.",
       "Check a settings change and show the settings as they would be, saving nothing. It takes the same flags and body as update-settings.", ("papyrus announcements check-settings --mode on",), body="changes"),
    _v("show-review", "Control & Budget", "Show the announcement review policy.", "Show the publication's announcement review and each override, and what a channel, kind and list would get with --channel, --kind and --list.",
       ("papyrus announcements show-review --channel x",)),
    _v("set-review", "Control & Budget", "Set the announcement review.",
       "Set the announcement review (--approval none, soft, hard or inherit) for the publication, or for one --channel, --kind or --list, with a reason. It applies to Announcements made afterwards. "
       "An agent acting on a person's instruction names them with --on-instruction-of and quotes them with --quote, and names itself with --agent." + PERSON,
       ("papyrus announcements set-review --approval soft --channel x --reason \"Review every post for now\"",)),
    _v("set-delivery-review", "Control & Budget", "Change the review of one Delivery that has not gone.", "Change the review (--approval none, soft or hard) of one Delivery that has not gone. The publication's policy and the other Deliveries do not change." + PERSON,
       ("papyrus announcements set-delivery-review delivery-9 --approval hard",), positionals=(D,)),
    _v("show-connect-link", "Control & Budget", "Print the page where the X account is connected.", "Print the newsroom page where the X account is connected. Connecting is a browser step; nothing is connected from here.",
       ("papyrus announcements show-connect-link",)),
    wrapped("announcements", "save-x-app-keys", "announcements.cli:save_app_keys_command", "Control & Budget", "Save the X app's client ID and secret.",
            "Save the X app's client ID and secret together (admins; a person only). At a terminal it asks for the ID and the hidden secret; otherwise the secret is read from PAPYRUS_X_CLIENT_SECRET or "
            "standard input, never a flag. Usage: [--client-id ID] [--dry-run].", lane=CLI_ANY, writes=True, note=""),
)

FORMER = (
    Former("announcements dry-run", ("announcements preview",)), Former("announcements recent", ("announcements history",)), Former("announcements where", ("announcements list-for-story",)),
    Former("announcements blocked", ("announcements list-blocked",)), Former("announcements hashtags", ("announcements list-hashtags",)), Former("announcements versions", ("announcements list-versions",)),
    Former("announcements draft", ("announcements save-draft",)), Former("announcements candidate choose", ("announcements choose-candidate",)), Former("announcements pinned", ("announcements change-pinned-block",)),
    Former("announcements example", ("announcements record-example",)), Former("announcements preferred", ("announcements save-preferred-version",)), Former("announcements record-manual", ("announcements record-manual-post",)),
    Former("announcements account status", ("announcements show-budget",)), Former("announcements account connect", ("announcements show-connect-link",)),
    Former("announcements account set-app", ("announcements save-x-app-keys",)), Former("announcements settings show", ("announcements show-settings",)),
    Former("announcements settings set", ("announcements update-settings", "announcements set-budget")), Former("announcements settings check", ("announcements check-settings",)),
    Former("announcements review show", ("announcements show-review",)), Former("announcements review set", ("announcements set-review",)),
    Former("announcements delivery review", ("announcements set-delivery-review",)),
)


def _thread_yaml(result: dict, arguments: dict) -> list[str]:
    return str(result["yaml"]).rstrip("\n").split("\n")


def _preview_lines(result: dict, arguments: dict) -> list[str]:
    """A thread's preview as a person reads it: each post numbered N/M with its weight, picture and checks, then the checks of the whole and the cost. Any other preview is the answer as JSON."""
    import json

    shown = result.get("thread")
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


TEXT_RENDERERS = {"announcements show-thread": _thread_yaml, "announcements preview-delivery": _preview_lines}
