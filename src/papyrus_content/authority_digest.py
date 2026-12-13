"""``papyrus system authority digest --since TIME``: the daily record of what ran on delegated authority (PPY-964ed6, first slice).

While the typed change-set confirmation is gone and admins may bypass the main ruleset, agents merge and deploy on their own word. This command is the
record that replaces a human gate: it lists, read only, what a person would want to skim once a day.

  * pull requests merged into develop or main whose required checks were not green at the merge (an admin bypass), from the GitHub API;
  * local change sets executed, from the local operator's run log (``local-operator-runs.jsonl`` in the Papyrus state folder);
  * edits to ``infra/pipeline/allowed-changes.json``, from git, and whether the same commit also edited the approvals file;
  * agent-policy changes, from the policy's version history on the site.

It uses only the standard library at import time so the daily workflow (``.github/workflows/authority-digest.yml``) can run the GitHub and git parts on a
bare runner with ``--no-local``. Every external call goes through an injectable function, so the tests never reach GitHub, git or a site.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

REQUIRED_CHECKS = ("ts", "python")
BASES = ("develop", "main")
ALLOWED_FILE = "infra/pipeline/allowed-changes.json"
APPROVALS_FILE = "infra/pipeline/allowed-changes-approvals.json"
RELATIVE = re.compile(r"^(\d+)\s*([hdw])$")

Run = Callable[[list[str]], str]


def parse_since(text: str, now: datetime | None = None) -> datetime:
    """``24h``, ``2d``, ``1w`` (back from now) or an ISO date or time (UTC when it names no zone)."""
    now = now or datetime.now(timezone.utc)
    text = (text or "").strip()
    match = RELATIVE.match(text)
    if match:
        unit = {"h": "hours", "d": "days", "w": "weeks"}[match.group(2)]
        return now - timedelta(**{unit: int(match.group(1))})
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"--since must be like 24h, 2d, 1w or an ISO time such as 2026-12-12T08:00:00Z, not {text!r}.") from error
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _shell(argv: list[str]) -> str:
    done = subprocess.run(argv, capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(argv[:3])} failed: {(done.stderr or done.stdout).strip()[:300]}")
    return done.stdout


def _api(run: Run, path: str) -> Any:
    return json.loads(run(["gh", "api", "--paginate", "--slurp", path]) or "[]")


def _flatten(pages: Any) -> list[Any]:
    out: list[Any] = []
    for page in pages if isinstance(pages, list) else [pages]:
        out.extend(page if isinstance(page, list) else [page])
    return out


# --- merges without green checks -----------------------------------------------------------------------------------------------------------------


def check_states(run: Run, repo: str, sha: str, before: datetime) -> dict[str, str]:
    """The newest state of each check name on ``sha`` at or before ``before``: ``success``, or what else it was. A name never reported is absent."""
    states: dict[str, tuple[datetime, str]] = {}

    def note(name: str, when: str | None, state: str) -> None:
        moment = _time(when)
        if moment is None or moment > before:
            return
        if name not in states or moment >= states[name][0]:
            states[name] = (moment, state)

    for status in _flatten(_api(run, f"repos/{repo}/commits/{sha}/statuses?per_page=100")):
        note(status["context"], status.get("created_at"), status["state"])
    for page in _api(run, f"repos/{repo}/commits/{sha}/check-runs?per_page=100"):
        for check in page.get("check_runs", []) if isinstance(page, dict) else []:
            note(check["name"], check.get("completed_at") or check.get("started_at"), check.get("conclusion") or check.get("status") or "unknown")
    return {name: state for name, (_, state) in states.items()}


def merged_without_green_checks(run: Run, repo: str, since: datetime, now: datetime, required: tuple[str, ...] = REQUIRED_CHECKS, bases: tuple[str, ...] = BASES) -> list[dict]:
    """Pull requests merged into a base branch since ``since`` for which some required check was not green on the head commit when the merge happened."""
    found: list[dict] = []
    day = since.astimezone(timezone.utc).strftime("%Y-%m-%d")
    for base in bases:
        numbers = []
        for page in _api(run, f"search/issues?q=repo:{repo}+is:pr+is:merged+base:{base}+merged:>={day}&per_page=100"):
            numbers += [item["number"] for item in (page.get("items", []) if isinstance(page, dict) else [])]
        for number in numbers:
            pull = json.loads(run(["gh", "api", f"repos/{repo}/pulls/{number}"]))
            merged_at = _time(pull.get("merged_at"))
            if merged_at is None or merged_at < since or merged_at > now:
                continue
            states = check_states(run, repo, pull["head"]["sha"], merged_at)
            bad = {name: states.get(name, "never reported") for name in required if states.get(name) != "success"}
            if not bad:
                continue
            found.append({"number": number, "title": pull["title"], "base": base, "mergedAt": _stamp(merged_at),
                          "mergedBy": (pull.get("merged_by") or {}).get("login", "unknown"), "url": pull.get("html_url", ""), "checks": bad})
    return sorted(found, key=lambda row: row["mergedAt"])


# --- edits to allowed-changes.json ------------------------------------------------------------------------------------------------------------------


def allowed_changes_edits(run: Run, since: datetime, root: Path | None = None) -> list[dict]:
    """Commits on the checked-out history that touched allowed-changes.json since ``since``, each saying whether it also touched the approvals file."""
    base = ["git", "-C", str(root)] if root else ["git"]
    log = run([*base, "log", f"--since={_stamp(since)}", "--format=%H%x1f%an%x1f%aI%x1f%s", "--", ALLOWED_FILE])
    edits = []
    for line in log.splitlines():
        sha, author, date, subject = line.split("\x1f")
        files = run([*base, "show", "--name-only", "--format=", sha]).split()
        edits.append({"sha": sha[:9], "author": author, "at": date, "subject": subject, "approvalsEdited": APPROVALS_FILE in files})
    return edits


# --- local change sets ------------------------------------------------------------------------------------------------------------------------------


def local_runs(log: Path, since: datetime) -> list[dict]:
    """Lines of the local operator's run log at or after ``since``. A missing file is no runs; a line that is not JSON is reported, never skipped."""
    if not log.exists():
        return []
    runs = []
    for number, line in enumerate(log.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            runs.append({"at": "", "stack": f"unreadable line {number} of {log}", "changeSet": "", "operator": "", "changes": []})
            continue
        moment = _time(entry.get("at"))
        if moment is not None and moment >= since:
            runs.append(entry)
    return runs


# --- agent policy changes --------------------------------------------------------------------------------------------------------------------------


def policy_changes(store: Any, tenant_id: str, since: datetime) -> list[dict]:
    """Versions of the agent policy saved at or after ``since``, newest first walked back until one is older. ``store`` is an AgentPolicyStore."""
    changes = []
    version = store.read(tenant_id).version
    while version >= 1:
        record = store.version_record(tenant_id, version)
        moment = _time(record.get("at"))
        if moment is not None and moment < since:
            break
        changes.append(record)
        version -= 1
    return list(reversed(changes))


def _site_policy_changes(since: datetime) -> list[dict]:
    from .agent_definitions.cli import _policy_store_for_site
    from .graphql_authoring import create_authoring_client

    client = create_authoring_client()[0]
    return policy_changes(_policy_store_for_site(client), client.tenant_id, since)


# --- the digest ------------------------------------------------------------------------------------------------------------------------------------


def build_digest(since: datetime, *, now: datetime | None = None, repo: str | None = None, run: Run = _shell, log: Path | None = None, local: bool = True,
                 policy_reader: Callable[[datetime], list[dict]] = _site_policy_changes, root: Path | None = None) -> dict:
    """Each section is ``{"rows": [...]}`` or ``{"unavailable": "why"}``: a section that could not be read says so and never reads as empty."""
    now = now or datetime.now(timezone.utc)
    digest: dict[str, Any] = {"since": _stamp(since), "until": _stamp(now), "requiredChecks": list(REQUIRED_CHECKS)}

    def section(name: str, produce: Callable[[], list]) -> None:
        try:
            digest[name] = {"rows": produce()}
        except Exception as error:  # noqa: BLE001 - a digest that stops at the first unreadable source hides the rest
            digest[name] = {"unavailable": f"{type(error).__name__}: {str(error)[:300]}"}

    def merges() -> list:
        name = repo or json.loads(run(["gh", "repo", "view", "--json", "nameWithOwner"]))["nameWithOwner"]
        digest["repo"] = name
        return merged_without_green_checks(run, name, since, now)

    section("adminMerges", merges)
    section("allowedChangesEdits", lambda: allowed_changes_edits(run, since, root))
    if local:
        from_state = _run_log_path()
        section("localChangeSets", lambda: local_runs(from_state, since))
        section("policyChanges", lambda: policy_reader(since))
    else:
        digest["localChangeSets"] = {"unavailable": "not read here: the run log is a file on the operator's machine (run the command there)"}
        digest["policyChanges"] = {"unavailable": "not read here: the policy history is read from the site with the operator's sign-in (run the command locally)"}
    return digest


def _run_log_path() -> Path:
    here = Path(__file__).resolve().parents[2] / "infra" / "pipeline"
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    import local_operator  # noqa: PLC0415

    return local_operator.run_log_path()


def render_markdown(digest: dict) -> str:
    lines = [f"# Delegated authority digest", "", f"From {digest['since']} to {digest['until']}" + (f" in {digest['repo']}" if digest.get("repo") else "") + ".", ""]

    def block(title: str, key: str, row: Callable[[dict], str], empty: str) -> None:
        lines.append(f"## {title}")
        data = digest[key]
        if "unavailable" in data:
            lines.append(f"Not available: {data['unavailable']}")
        elif not data["rows"]:
            lines.append(empty)
        else:
            lines.extend(row(item) for item in data["rows"])
        lines.append("")

    block(f"Merges without green required checks ({', '.join(digest['requiredChecks'])})", "adminMerges",
          lambda r: f"- #{r['number']} into {r['base']} at {r['mergedAt']} by {r['mergedBy']}: {r['title']} ({', '.join(f'{k}: {v}' for k, v in r['checks'].items())}) {r['url']}".rstrip(),
          "None: every merge had its required checks green.")
    block("Local change sets executed", "localChangeSets",
          lambda r: f"- {r['at']} {r['stack']} ({r['changeSet']}) by {r['operator']}: " + (", ".join(f"{c['action']} {c['logicalId']}" for c in r["changes"]) or "no resource changes"),
          "None.")
    block("Edits to allowed-changes.json", "allowedChangesEdits",
          lambda r: f"- {r['sha']} {r['at']} {r['author']}: {r['subject']} (approvals file {'edited in the same commit' if r['approvalsEdited'] else 'NOT edited in the same commit'})",
          "None.")
    block("Agent-policy changes", "policyChanges",
          lambda r: f"- version {r.get('version')} at {r.get('at')} by {r.get('by')}: {r.get('reason')}", "None.")
    return "\n".join(lines).rstrip() + "\n"


def digest_command(flags: list[str]) -> None:
    """``papyrus system authority digest --since TIME [--repo OWNER/NAME] [--no-local] [--json]``. Read only."""
    from .options import parse_options

    options = parse_options(flags, values={"since": "a time such as 24h, 2d or 2026-12-12T08:00:00Z", "repo": "the GitHub repository as OWNER/NAME"})
    if not options.get("since"):
        raise ValueError("--since is required: a time such as 24h, 2d or 2026-12-12T08:00:00Z.")
    digest = build_digest(parse_since(str(options["since"])), repo=options.get("repo") or None, local=not options.get("no-local"))
    print(json.dumps(digest, indent=2) if options.get("json") else render_markdown(digest), end="" if not options.get("json") else "\n")


if __name__ == "__main__":   # the daily workflow: python -m papyrus_content.authority_digest --since 24h --no-local
    digest_command(sys.argv[1:])
