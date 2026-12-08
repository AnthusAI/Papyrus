"""``papyrus ideas write-digest|generate-from-digest|generate-from-trends|generate-from-monitors``: the first version of the idea pipeline (docs/idea-pipeline.md).

Both run on this machine against the site named by PAPYRUS_GRAPHQL_ENDPOINT, with the operator's IAM credentials
(PAPYRUS_GRAPHQL_AUTH=iam) or a `papyrus login` session. Generated ideas are filed as Items at the ``idea``
stage (``--store items``, the default; ``--store json`` keeps them as local files only). An IAM operator role of the site's own account may file them.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..graphql_authoring import create_authoring_client
from ..machine_writes import run_id_from_environment
from ..options import normalize_string, parse_options
from .excluded_hosts import normalize_hosts
from ..papyrus_config import resolve_openai_api_key
from . import digest as digest_module
from ..knowledge_snapshot.trends import TrendConfig
from . import monitor_stories, synthesis, trends
from .context import corpus_ids_for, hosted_corpora, load_context
from .digest import parse_window
from .pipeline import DEFAULT_MAXIMUM_COST_USD, RunRefused, render_report, synthesize
from .review import load_feedback
from .items import ItemStore
from .store import ITEMS, STORES, JsonStore, assert_private, default_root, legacy_story_drafts

USAGE = (
    "Usage:\n"
    "  papyrus ideas write-digest --publication KEY [--since 7d] [--status accepted[,pending]] [--max-references N] [--excerpts]\n"
    "      [--out DIR] [--json]\n"
    "  papyrus ideas generate-from-digest --publication KEY [--digest ID|PATH | --since 7d [--status ...] [--excerpts]] [--max 5]\n"
    "      [--store items|json (default items)] [--feedback FILE (manual override of review steering)] [--model gpt-6-luna] [--dedupe-threshold X (default: learned from editors' duplicate decisions)] [--max-cost-usd 0.50]\n"
    "      [--story-days N (default: every story the site has)] [--out DIR] [--report FILE] [--json]\n"
    "  papyrus ideas generate-from-trends --site KEY --snapshot PATH|URL [--store items|json (default items)] [--dry-run] [--max 3] [--trend-config FILE] [--model gpt-6-luna]\n"
    "      [--dedupe-threshold X (default: learned from editors' duplicate decisions)] [--max-cost-usd 0.50] [--story-days N (default: every story the site has)] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json]\n"
    "      (--snapshot: a weekly archive entry history/<asOf>.json, an index.json, or the _data/knowledge/ directory or address)\n"
    "  papyrus ideas generate-from-monitors --site KEY [--corpus-key KEY (default: the site key)] [--limit 3] [--since 7d (optional; default: every undrafted item)] [--status accepted[,pending] (default: accepted only)] [--store items|json (default items)] [--dry-run] [--model gpt-6-luna]\n"
    "      [--dedupe-threshold X (default: learned from editors' duplicate decisions)] [--max-cost-usd 0.50] [--story-days N (default: every story the site has)] [--exclude-host HOST ...] [--out DIR] [--report FILE] [--json]\n"
    "      [--packs-only | --single-only]\n"
    "      (with --store items, one queue of context packs and single items ranked by the newsroom's own signals; --packs-only drafts only theme ideas from packs,\n"
    "       --single-only is the single-item path ranked by the relevance Cyclotron's verdict, with no packs; --dry-run prints the packs and writes nothing)\n"
    "  papyrus ideas convert-old-proposals [--write] [--json]   (open story_draft Proposals to Items at the idea stage; a dry run unless --write; needs an editor session)\n"
    "  papyrus ideas export-decisions [--out FILE]   (editors' accept and decline decisions on generated ideas as JSON Lines for a Cyclotron; read-only)\n"
    "Ideas are private: JSON files under --out (default ~/.papyrus/ideas/KEY), or Items at the idea stage with --store items, the default (the editors accept an idea by moving it forward and decline it by spiking it with a reason)."
)


def _client_and_corpora(publication: str) -> tuple[Any, list[str]]:
    client, _ = create_authoring_client()
    return client, corpus_ids_for(hosted_corpora(client), publication)


def _publication(options: dict[str, Any]) -> str:
    publication = normalize_string(options.get("publication"))
    if not publication:
        raise ValueError("ideas commands need --publication KEY (the knowledge corpus key).")
    return publication


def _root(options: dict[str, Any], publication: str) -> Path:
    out = normalize_string(options.get("out"))
    return assert_private(Path(out)) if out else default_root(publication)


def _excluded_hosts(flags: list[str]) -> tuple[str, ...]:
    """Every ``--exclude-host HOST`` in the flags (repeatable; a comma-separated value is several hosts). ``parse_options`` keeps only the last of a repeated flag."""
    values = [flags[index + 1] for index, flag in enumerate(flags[:-1]) if flag == "--exclude-host" and not flags[index + 1].startswith("--")]
    if "--exclude-host" in flags and not normalize_hosts(values):
        raise ValueError("--exclude-host needs a host such as ipwatchdog.com.")
    return normalize_hosts(values)


def _integer(options: dict[str, Any], key: str, default: int) -> int:
    value = normalize_string(options.get(key))
    if value is None:
        return default
    if not value.isdigit() or int(value) < 1:
        raise ValueError(f"--{key} must be a positive whole number.")
    return int(value)


def _optional_integer(options: dict[str, Any], key: str) -> int | None:
    return None if normalize_string(options.get(key)) is None else _integer(options, key, 1)


def _optional_number(options: dict[str, Any], key: str) -> float | None:
    return None if normalize_string(options.get(key)) is None else _number(options, key, 0.0)


def _number(options: dict[str, Any], key: str, default: float) -> float:
    value = normalize_string(options.get(key))
    try:
        return default if value is None else float(value)
    except ValueError as error:
        raise ValueError(f"--{key} must be a number.") from error


def _build_digest(client: Any, corpus_ids: list[str], publication: str, options: dict[str, Any]) -> dict[str, Any]:
    return digest_module.make_digest(
        client,
        publication=publication,
        corpus_ids=corpus_ids,
        since=normalize_string(options.get("since")) or digest_module.DEFAULT_WINDOW,
        statuses=digest_module.parse_statuses(normalize_string(options.get("status"))),
        maximum_references=_integer(options, "max-references", digest_module.DEFAULT_MAXIMUM_REFERENCES),
        excerpts=bool(options.get("excerpts")),
    )


def digest_command(flags: list[str]) -> None:
    options = parse_options(flags)
    publication = _publication(options)
    store = JsonStore(_root(options, publication))
    client, corpus_ids = _client_and_corpora(publication)
    digest = _build_digest(client, corpus_ids, publication, options)
    path = store.save_digest(digest)
    if options.get("json"):
        print(json.dumps({"ok": True, "command": "ideas digest", "path": str(path), "digest": digest}, indent=2))
        return
    counts = digest["counts"]
    print(f"ideas\tdigest\t{digest['digestId']}\t{path}")
    print(f"window\t{digest['window']['since']}\t{digest['window']['until']}\tstatuses {','.join(digest['statuses'])}")
    print(f"references\tconsidered {counts['considered']}\tincluded {counts['included']}")
    for group in digest["groups"]:
        print(f"group\t{group['section']}\t{group['label']}\t{group['count']}")


def _idea_store(name: str, client: Any):
    """The store a run files into: Items at the idea stage (they also see the older story draft Proposals when readable), or none for ``json``."""
    if name == ITEMS:
        from .gate import HumanusGate

        return ItemStore(client, legacy=lambda: legacy_story_drafts(client), gate=HumanusGate.for_site(), run_id=run_id_from_environment(os.environ))
    return None


def synthesize_command(flags: list[str]) -> None:
    options = parse_options(flags)
    publication = _publication(options)
    store_name = normalize_string(options.get("store")) or ITEMS
    if store_name not in STORES:
        raise ValueError(f"--store must be {' or '.join(STORES)}.")
    json_store = JsonStore(_root(options, publication))
    client, corpus_ids = _client_and_corpora(publication)
    reference = normalize_string(options.get("digest"))
    digest = json_store.load_digest(reference) if reference else _build_digest(client, corpus_ids, publication, options)
    if digest["publication"] != publication:
        raise ValueError(f"Digest {digest['digestId']} is for {digest['publication']}, not {publication}.")
    json_store.save_digest(digest)
    now = datetime.now(timezone.utc)
    context = load_context(client, now=now, story_days=_optional_integer(options, "story-days"))
    api_key = resolve_openai_api_key()
    if not api_key:
        raise ValueError("Synthesis needs OPENAI_API_KEY (or openai.apiKey in the Papyrus config).")
    try:
        run = synthesize(
            digest=digest,
            context=context,
            json_store=json_store,
            transport=synthesis.openai_transport(api_key),
            idea_store=_idea_store(store_name, client),
            review_client=client,
            feedback=load_feedback(normalize_string(options.get("feedback"))),
            model=normalize_string(options.get("model")) or synthesis.DEFAULT_MODEL,
            maximum=_integer(options, "max", synthesis.DEFAULT_MAXIMUM_IDEAS),
            threshold=_optional_number(options, "dedupe-threshold"),
            maximum_cost_usd=_number(options, "max-cost-usd", DEFAULT_MAXIMUM_COST_USD),
            now=now,
        )
    except (RunRefused, synthesis.SynthesisError) as error:
        raise ValueError(str(error)) from error
    report = normalize_string(options.get("report"))
    if report:
        target = assert_private(Path(report))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_report(run, digest), encoding="utf-8")
    if options.get("json"):
        print(json.dumps({"ok": True, "command": "ideas synthesize", "run": run}, indent=2))
        return
    inputs, usage = run["inputs"], run.get("usage") or {}
    print(f"ideas\tsynthesize\t{run['runId']}\t{run['store']}")
    print(f"inputs\treferences {inputs['references']}\tstories {inputs['stories']}\tdrafts {inputs['earlierDrafts']}\tdigest {digest['digestId']}")
    print(f"ideas\tproposed {run['proposed']}\tinvalid {len(run['invalid'])}\tduplicates {len(run['duplicates'])}\tcreated {run['ideasCreated']}")
    print(f"llm\t{run['model']}\tin {usage.get('inputTokens', 0)}\tout {usage.get('outputTokens', 0)}\tcost ${usage.get('costUsd', 0)}")
    review = run["review"]
    print(f"review\t{review['status']}\trequested {str(review['requested']).lower()}" + (f"\t{review['error']}" if review.get("error") else ""))
    print(f"steering\tentries {run['steering']['entries']}" + (f"\t{run['steering']['error']}" if run["steering"].get("error") else ""))
    for idea in run["ideas"]:
        print(f"idea\t{idea['ideaId']}\t{idea['section']}\t{idea['title']}")


def _trend_config(options: dict[str, Any]) -> TrendConfig:
    """``--trend-config FILE``: a JSON object of the ``TrendConfig`` settings to override (watchlist, thresholds); none means the defaults.
    There is no window or cooldown setting: the window is chosen per entity from the data and a repeat needs new evidence (docs/idea-pipeline.md)."""
    path = normalize_string(options.get("trend-config"))
    values = json.loads(Path(path).expanduser().read_text(encoding="utf-8")) if path else {}
    for retired in ("window-days", "cooldown-days"):
        if normalize_string(options.get(retired)):
            raise ValueError(f"--{retired} is retired: the window is chosen from the data and a repeat needs materially new evidence (docs/idea-pipeline.md).")
    return TrendConfig.from_mapping(values)


def trends_command(flags: list[str]) -> None:
    options = parse_options(flags)
    site = normalize_string(options.get("site"))
    source = normalize_string(options.get("snapshot"))
    if not site or not source:
        raise ValueError("ideas generate-from-trends needs --site KEY and --snapshot PATH|URL.")
    store_name = normalize_string(options.get("store")) or ITEMS
    if store_name not in STORES:
        raise ValueError(f"--store must be {' or '.join(STORES)}.")
    dry_run = bool(options.get("dry-run"))
    snapshot = trends.load_snapshot(source)
    json_store = JsonStore(_root(options, site))
    client, _ = create_authoring_client()
    now = datetime.now(timezone.utc)
    context = load_context(client, now=now, story_days=_optional_integer(options, "story-days"))
    api_key = resolve_openai_api_key()
    if not api_key:
        raise ValueError("Trend drafting needs OPENAI_API_KEY (or openai.apiKey in the Papyrus config).")
    try:
        run = trends.draft_trends(
            snapshot=snapshot,
            site=site,
            context=context,
            json_store=json_store,
            transport=synthesis.openai_transport(api_key),
            idea_store=_idea_store(store_name, client),
            review_client=client,
            model=normalize_string(options.get("model")) or synthesis.DEFAULT_MODEL,
            maximum=_integer(options, "max", trends.DEFAULT_MAXIMUM_DRAFTS),
            threshold=_optional_number(options, "dedupe-threshold"),
            maximum_cost_usd=_number(options, "max-cost-usd", DEFAULT_MAXIMUM_COST_USD),
            dry_run=dry_run,
            now=now,
            fetch_text=trends.read_item_summary,
            config=_trend_config(options),
            excluded_hosts=_excluded_hosts(flags),
        )
    except (RunRefused, synthesis.SynthesisError) as error:
        raise ValueError(str(error)) from error
    report = normalize_string(options.get("report"))
    if report:
        target = assert_private(Path(report))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(trends.render_report(run), encoding="utf-8")
    if options.get("json"):
        print(json.dumps({"ok": True, "command": "ideas trends", "run": run}, indent=2))
        return
    inputs, usage = run["inputs"], run.get("usage") or {}
    print(f"ideas\ttrends\t{run['runId']}\t{run['store']}")
    print(f"snapshot\t{run['snapshot']['asOf']}\t{run['snapshot']['source']}\tsignals {inputs['signals']} (clusters {inputs['clusterSignals']}, entities {inputs['entitySignals']})\titems {inputs.get('items', 0)} ({inputs.get('itemsWithSummary', 0)} with a summary)\texcluded by host {inputs.get('itemsExcludedByHost', 0)}")
    print(f"drafts\tproposed {run['proposed']}\tfailed the citation check {len(run['invalid'])}\tduplicates {len(run['duplicates'])}\t{'would file' if dry_run else 'filed'} {len(run['drafts'])}")
    print(f"llm\t{run['model']}\tin {usage.get('inputTokens', 0)}\tout {usage.get('outputTokens', 0)}\tcost ${usage.get('costUsd', 0)}")
    if run["priorDrafts"]:
        print("prior\t" + ", ".join(
            f"{row['key']} (draft filed {row['filed']}, {row['state']}: {row['reported']['count']} in {row['reported']['windowWeeks']}w; now {row['now']['count']} in {row['now']['windowWeeks']}w; "
            f"{'new evidence' if row['renewed'] else 'no new evidence'})" for row in run["priorDrafts"]))
    review = run["review"]
    print(f"review\t{review['status']}\trequested {str(review['requested']).lower()}" + (f"\t{review['error']}" if review.get("error") else ""))
    for draft in run["drafts"]:
        check = draft["citationCheck"]
        print(f"draft\t{draft['ideaId']}\t{draft['section']}\t{draft['title']}\tcitation check {check['status']} ({check['sentences']} sentences, {len(draft['citedSignalIds'])} signals, {len(draft.get('citedItemIds', []))} sources)" + (f"\t{draft['itemLineageId']}" if draft.get("itemLineageId") else ""))
        if dry_run:
            print(draft["body"].rstrip() + "\n")
    for failed in run["invalid"]:
        print(f"failed\t{failed['title'] or '(untitled)'}\t{failed['reason']}")
        for problem in (failed.get("citationCheck") or {}).get("problems", []):
            print(f"  problem\t{problem['where']}\t{problem['reason']}" + (f"\t{problem['text']}" if problem["text"] else ""))
    for duplicate in run["duplicates"]:
        print(f"duplicate\t{duplicate['title']}\t{duplicate['reason']}")


def monitor_stories_command(flags: list[str]) -> None:
    options = parse_options(flags)
    site = normalize_string(options.get("site"))
    if not site:
        raise ValueError("ideas generate-from-monitors needs --site KEY.")
    store_name = normalize_string(options.get("store")) or ITEMS
    if store_name not in STORES:
        raise ValueError(f"--store must be {' or '.join(STORES)}.")
    dry_run = bool(options.get("dry-run"))
    limit = _integer(options, "limit", monitor_stories.DEFAULT_LIMIT)
    since = normalize_string(options.get("since")) or None
    if since:
        parse_window(since)
    statuses = digest_module.parse_statuses(normalize_string(options.get("status")))
    packs_only, single_only = bool(options.get("packs-only")), bool(options.get("single-only"))
    if packs_only and single_only:
        raise ValueError("--packs-only and --single-only cannot be used together.")
    if packs_only and store_name != ITEMS:
        raise ValueError("--packs-only needs --store items: pack ideas are filed as Items.")
    json_store = JsonStore(_root(options, site))
    client, _ = create_authoring_client()
    now = datetime.now(timezone.utc)
    context = load_context(client, now=now, story_days=_optional_integer(options, "story-days"))
    api_key = resolve_openai_api_key()
    if not api_key:
        raise ValueError("Monitor story drafting needs OPENAI_API_KEY (or openai.apiKey in the Papyrus config).")
    idea_store = _idea_store(store_name, client)
    signal_run = None
    if store_name == ITEMS and not single_only:
        from .signal_queue import prepare_signal_run

        signal_run = prepare_signal_run(
            client, site=normalize_string(options.get("corpus-key")) or site, context=context, now=now, signals=None, single_items=not packs_only,
            gate=idea_store.gate)
    run = monitor_stories.draft_monitor_stories(
        client=client,
        site=site,
        context=context,
        json_store=json_store,
        transport=synthesis.openai_transport(api_key),
        idea_store=idea_store,
        review_client=client,
        model=normalize_string(options.get("model")) or synthesis.DEFAULT_MODEL,
        limit=limit,
        since=since,
        threshold=_optional_number(options, "dedupe-threshold"),
        maximum_cost_usd=_number(options, "max-cost-usd", DEFAULT_MAXIMUM_COST_USD),
        dry_run=dry_run,
        now=now,
        fetch=monitor_stories.fetch_source,
        explorer=monitor_stories.explore_item,
        corpus_key=normalize_string(options.get("corpus-key")),
        excluded_hosts=_excluded_hosts(flags),
        statuses=statuses,
        signal_run=signal_run,
    )
    report = normalize_string(options.get("report"))
    if report:
        target = assert_private(Path(report))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(monitor_stories.render_report(run), encoding="utf-8")
    if options.get("json"):
        print(json.dumps({"ok": True, "command": "ideas monitor-stories", "run": run}, indent=2))
        return
    inputs, usage = run["inputs"], run.get("usage") or {}
    print(f"ideas\tmonitor-stories\t{run['runId']}\t{run['store']}")
    print(f"items\tstatuses {','.join(run['statuses'])}\tread {inputs['inWindow']}\tpending not read {inputs.get('notAccepted', 0)}\tnot monitored {inputs['notMonitored']}\tjudged not relevant {inputs['judgedNotRelevant']}\talready drafted {inputs['alreadyDrafted']}\tsame source {inputs.get('sameSource', 0)}\tpromoted {inputs['promoted']}\texcluded host {inputs.get('excludedHost', 0)}\thandled by automation {inputs.get('handledByAutomation', 0)}\tcandidates {inputs['candidates']}")
    fresh = run["freshness"]
    print("freshness\t" + (f"tau {fresh['tauDays']} days\texamples {fresh['examples']}" if fresh["tauDays"] else f"none\texamples {fresh['examples']}"))
    print(f"drafts\tattempted {run['attempted']}\tfailed the citation check {len(run['invalid'])}\tskipped {len(run['skipped'])}\tduplicates {len(run['duplicates'])}\t{'would file' if dry_run else 'filed'} {len(run['drafts'])}")
    print(f"standard\t{run['minimumStandard']}\tnothing to add {run['nothingToAdd']}\talready rejected {run['alreadyRejected']}\tconnections used {run['connectionsUsed']}\tcuration flag {run['curationFlag']['status']}")
    print(f"llm\t{run['model']}\tcalls {usage.get('calls', 0)}\tin {usage.get('inputTokens', 0)}\tout {usage.get('outputTokens', 0)}\tcost ${usage.get('costUsd', 0)}")
    review = run["review"]
    print(f"review\t{review['status']}\trequested {str(review['requested']).lower()}" + (f"\t{review['error']}" if review.get("error") else ""))
    if "packs" in run:
        print(f"packs\toffered {len(run['packs'])}\tskipped for no new evidence {run['packsSkippedNoNewEvidence']}")
        if dry_run:
            for pack in run["packs"]:
                print(f"pack\t{pack['signal']}\t{pack['anchor']}\tcorrected p {pack['correctedPValue']:.3g}\t{pack['acceptedReferences']} accepted References\tdates: {pack['dateBasis']}\t" + (f"{pack['ideas']} ideas would be filed" if pack["attempted"] else "not reached"))
    for draft in run["drafts"]:
        if draft.get("origin") == "context-pack":
            print(f"draft\t{draft['ideaId']}\tcontext-pack\t{draft['title']}\t{draft['packId']}\tcites {len(draft['citedReferences'])} References" + (f"\t{draft['itemLineageId']}" if draft.get("itemLineageId") else ""))
            continue
        print(f"draft\t{draft['ideaId']}\t{draft['section']}\t{draft['title']}\t{draft['monitorId']}\t{draft['citedItems'][0]['url']}" + (f"\t{draft['itemLineageId']}" if draft.get("itemLineageId") else ""))
        if dry_run:
            print(draft["body"].rstrip() + "\n")
    for failed in run["invalid"]:
        print(f"failed\t{failed['title'] or '(untitled)'}\t{failed['reason']}")
        for problem in (failed.get("citationCheck") or {}).get("problems", []):
            print(f"  problem\t{problem['where']}\t{problem['reason']}" + (f"\t{problem['text']}" if problem["text"] else ""))
    for skipped in run["skipped"]:
        print(f"skipped\t{skipped['title']}\t{skipped['reason']}")
    for duplicate in run["duplicates"]:
        print(f"duplicate\t{duplicate['title']}\t{duplicate['reason']}")
    if run.get("stoppedForCost"):
        print(f"stopped\t{run['stoppedForCost']}")


def migrate_proposals_command(flags: list[str]) -> None:
    """``ideas convert-old-proposals [--write] [--json]``: open story draft Proposals to Items at the idea stage. A dry run unless ``--write``."""
    from ..proposals_commands import list_proposals
    from .migrate import migrate

    options = parse_options(flags)
    client, _ = create_authoring_client()
    result = migrate(client, list_proposals(client), write=bool(options.get("write")))
    if options.get("json"):
        print(json.dumps({"ok": True, "command": "ideas migrate-proposals", **result}, indent=2))
        return
    print(f"ideas\tmigrate-proposals\t{'written' if result['write'] else 'dry run (nothing was written; pass --write)'}\t" + ", ".join(f"{key} {count}" for key, count in sorted(result["counts"].items())))
    for entry in result["entries"]:
        print("\t".join(str(part) for part in (entry["action"], entry["proposalId"], entry.get("reason") or entry.get("itemLineageId") or "", entry["title"])))


def labels_command(flags: list[str]) -> None:
    """``ideas export-decisions [--out FILE]``: the editors' decisions on generated ideas as JSON Lines for a Cyclotron's import (read-only)."""
    from ..priming_export import encode_lines, summary_of
    from .labels import export_rows

    options = parse_options(flags)
    client, _ = create_authoring_client()
    rows = export_rows(client)
    out = normalize_string(options.get("out"))
    if out:
        Path(out).expanduser().write_text(encode_lines(rows), encoding="utf-8")
    else:
        sys.stdout.write(encode_lines(rows))
    print(f"ideas\tlabels\t{len(rows)}\t{out or 'stdout'}", file=sys.stderr)
    for key, count in sorted(summary_of(rows).items()):
        print(f"  {key}\t{count}", file=sys.stderr)


def select_command(flags: list[str]) -> None:
    from ..story_selection import select_command as run

    run(flags)


COMMANDS = {"select": select_command, "digest": digest_command, "synthesize": synthesize_command, "trends": trends_command, "monitor-stories": monitor_stories_command, "migrate-proposals": migrate_proposals_command, "labels": labels_command}


def ideas_command(command: str, flags: list[str]) -> None:
    handler = COMMANDS.get(command)
    if handler is None:
        print(USAGE, file=sys.stderr)
        raise ValueError(f"Unsupported papyrus ideas command: {command}")
    handler(flags)
