"""``papyrus topics model`` (PPY-5e07e7): the dry run that says exactly what an analysis would read. Mixed into ``command_runner.StaffReads`` so the hosted tools and the
command line run the same handler. The fit itself arrives with PPY-db5dfc; until then a call without ``--dry-run`` says so.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Callable, Mapping


def _today(time_zone: str | None):
    from zoneinfo import ZoneInfo

    try:
        zone = ZoneInfo(time_zone) if time_zone else timezone.utc
    except Exception:   # noqa: BLE001 - an unknown zone name falls to UTC, the zone `papyrus today` also uses
        zone = timezone.utc
    return datetime.now(zone).date()


def default_vector_reader() -> Callable[[list[str]], Mapping[str, Mapping[str, Any]]]:
    """The vector index's metadata read: the site's index from ``env.vector_index_arn`` (the hosted function's environment, the outputs file, or the site file)."""
    from papyrus_knowledge_query import vector_index
    from . import env

    arn = env.vector_index_arn()
    if not arn:
        from .command_runner import Unavailable

        raise Unavailable("This site's vector index is not known here; sign in to the site with papyrus login.")
    return lambda keys: vector_index._get_vector_metadata(arn, keys)


def default_vector_data_reader() -> Callable[[list[str]], Any]:
    """The vector index's data read (key, float32 data and metadata) for the site's index, the one ``topics fit`` uses."""
    from papyrus_knowledge_query import vector_index
    from . import env

    arn = env.vector_index_arn()
    if not arn:
        from .command_runner import Unavailable

        raise Unavailable("This site's vector index is not known here; sign in to the site with papyrus login.")
    return lambda keys: vector_index._get_vectors(arn, keys)


class StaffTopics:
    #: A stand-in for the vector metadata read (tests); None reads the site's index.
    vector_metadata_reader: Callable[[list[str]], Mapping[str, Mapping[str, Any]]] | None = None
    #: A stand-in for the vector data read (tests); None reads the site's index.
    vector_data_reader: Callable[[list[str]], Any] | None = None

    def topics_model(self, principal, *, section=None, period=None, fromDay=None, toDay=None, sample=None, seed=None, dryRun=False) -> dict:
        from . import topic_dry_run, topic_sample
        from .command_runner import InvalidArgument, NotFound
        from .editorial_context import find_section
        from .story_reference_list import list_time_zone

        self._require_staff(principal)
        self._reference_scope()
        size = topic_sample.DEFAULT_SAMPLE if sample is None else sample
        if not isinstance(size, int) or isinstance(size, bool) or size < 1:
            raise InvalidArgument("Invalid argument: sample. Give a whole number of at least 1.", field="sample")
        today = _today(list_time_zone(self.client, "today", hosted=self.groups is not None))
        try:
            first, last, label = topic_sample.resolve_period(period, fromDay, toDay, today)
            topic_dry_run.topic_scope.range_of(first, last)
        except ValueError as error:
            raise InvalidArgument(str(error), field="period") from None
        section_id = None
        if section:
            found = find_section(self.client, section)
            if not found:
                raise NotFound(f"No Section is named {' '.join(str(section).split())[:80]!r}.")
            section_id = str(found["id"])
        from .editorial_context import hosted_publication

        publication = hosted_publication(self.client)
        answer, saved = topic_dry_run.dry_run(
            self.client, site=publication["key"], corpus_id=publication["corpusId"], section_id=section_id, first=first, last=last, period=label, sample=size, seed=seed,
            read_vectors=self.vector_metadata_reader or default_vector_reader())
        if dryRun:
            return answer
        from . import topic_runs

        started = topic_runs.request_run(
            self._topic_store(principal), site=publication["key"], scope=answer["scope"], section_id=section_id, first=first, last=last, period=label, requested_sample=size,
            seed=answer["seed"], sample=saved, ready_in_scope=answer["ready"], asked_by=getattr(principal, "subject", "") or "")
        run = started["run"]
        return {"runId": run["runId"], "status": run["status"], "stored": started["stored"], "scope": answer["scope"], "period": answer["period"], "sampled": answer["sampled"], "counts": answer["counts"], "placedBy": answer["placedBy"]["sampled"], "datePlacement": answer["datePlacement"],
                "note": ("This request was asked before; its stored run is returned and nothing is fitted again." if started["stored"] else
                         "The run is recorded and waits for its fit. Until the shared job stack exists (PPY-4e2423) an operator runs it by hand: papyrus topics fit --run " + run["runId"] + ". Read it with topics list --run " + run["runId"] + ".")}

    # --- runs: topics model (without --dry-run), list, show, members (PPY-db5dfc) -----------------------------------------------------------------------------------

    def _topic_store(self, principal):
        from .command_runner import Unavailable
        from .search_document.store import reader_for_cli
        from .tenancy import is_shared_stack
        from .topic_runs import Store

        if self.search_store is not None or self.search_document_not_wired:
            self._require_staff(principal)
        if is_shared_stack():
            raise Unavailable("Topic analyses are stored for a dedicated site, not yet for a shared stack's tenants.")
        reader = self.search_store
        if reader is None:
            if self.search_document_not_wired:
                raise Unavailable("This site's storage bucket is not wired for topic analyses yet.")
            reader = reader_for_cli()
        from .user_auth_mode import user_auth_requested

        if self.search_store is None and user_auth_requested():   # a signed-in session reads with its own role but may not write topics/: the write goes through the data API's topicsWrite door (PPY-39cc01)
            from .topic_write_door import DoorStore

            return DoorStore(reader.s3, reader.bucket, self.client)
        return Store(reader.s3, reader.bucket)

    def _topic_scope(self, section, period, fromDay, toDay):
        """``(section_id, first, last, label)`` for the flags, refusing what is not a scope."""
        from . import topic_sample
        from .command_runner import InvalidArgument, NotFound
        from .editorial_context import find_section
        from .story_reference_list import list_time_zone

        today = _today(list_time_zone(self.client, "today", hosted=self.groups is not None))
        try:
            first, last, label = topic_sample.resolve_period(period, fromDay, toDay, today)
        except ValueError as error:
            raise InvalidArgument(str(error), field="period") from None
        section_id = None
        if section:
            found = find_section(self.client, section)
            if not found:
                raise NotFound(f"No Section is named {' '.join(str(section).split())[:80]!r}.")
            section_id = str(found["id"])
        return section_id, first, last, label

    def _topic_analysis(self, principal, *, run, section, period, fromDay, toDay, sample, seed):
        """``(run record, analysis)`` for ``--run`` or the latest finished run for exactly the scope flags; ``(None, None)`` with a reason when there is none."""
        from . import topic_runs, topic_sample
        from .command_runner import NotFound
        from .editorial_context import hosted_publication

        store = self._topic_store(principal)
        if run:
            record = topic_runs.read_run(store, run)
            if record is None:
                raise NotFound(f"Run {' '.join(str(run).split())[:80]!r} was not found.")
        else:
            section_id, first, last, _label = self._topic_scope(section, period, fromDay, toDay)
            publication = hosted_publication(self.client)
            scope = "the whole publication" if section_id is None else f"Section {section_id}"
            size = topic_sample.DEFAULT_SAMPLE if sample is None else sample
            chosen = seed or topic_sample.default_seed(publication["key"], section_id or "*", first, last)
            digest = topic_runs.params_digest(site=publication["key"], scope=scope, first=first, last=last, sample=size, seed=chosen)
            run_id = topic_runs.latest_run_id(store, digest)
            record = topic_runs.read_run(store, run_id) if run_id else None
            if record is None:
                return None, None
        if record["status"] != topic_runs.FINISHED:
            return record, None
        return record, topic_runs.read_analysis(store, record["runId"])

    def topics_context(self, principal, *, run=None, section=None, period=None, fromDay=None, toDay=None, sample=None, seed=None) -> dict:
        """Place the pending References into a finished analysis's clusters and store the context (PPY-2a8d9a): which cluster each falls in or that it is outside every cluster, and each cluster's
        accepted References, pending References and published Stories with their stars. Read by index and by key; computed once per run and only extended afterward."""
        from . import topic_context
        from .command_runner import NotFound
        from .editorial_context import hosted_publication

        record, analysis = self._topic_analysis(principal, run=run, section=section, period=period, fromDay=fromDay, toDay=toDay, sample=sample, seed=seed)
        if record is None:
            raise NotFound("No finished analysis for those parameters; start one with papyrus topics model.")
        if analysis is None:
            return {"run": record["runId"], "status": record["status"], "note": f"The run is {record['status']}; place pending References once it is finished."}
        publication = hosted_publication(self.client)
        document = topic_context.context_run(self._topic_store(principal), record["runId"], client=self.client, corpus_id=publication["corpusId"],
                                             read_vectors=self.vector_data_reader or default_vector_data_reader())
        if document["outcome"] != "ok":
            return {"run": record["runId"], **document}
        return {"run": record["runId"], "analysisCreatedAt": document["analysisCreatedAt"], "placedAt": document["createdAt"], "pendingPlaced": document["pendingPlaced"],
                "pendingRead": document["pendingRead"], "pendingWithoutVector": document["pendingWithoutVector"], "outsideEveryCluster": document["outsideEveryCluster"],
                "clusters": [{"topicId": topic["topicId"], "label": topic["label"], "accepted": topic["accepted"], "pending": topic["pending"],
                              "stories": topic["stories"]} for topic in document["topics"]],
                "note": "Pending References are placed into the clusters of the accepted References' analysis (inside the nearest cluster they reach, else outside every cluster). Only new pending References were read."}

    def topics_list(self, principal, *, run=None, section=None, period=None, fromDay=None, toDay=None, sample=None, seed=None, uncovered=False) -> dict:
        from . import topic_analysis

        record, analysis = self._topic_analysis(principal, run=run, section=section, period=period, fromDay=fromDay, toDay=toDay, sample=sample, seed=seed)
        if record is None:
            return {"run": None, "topics": [], "note": "No finished analysis for those parameters. Start one with: papyrus topics model with the same scope flags."}
        if analysis is None:
            return {"run": record["runId"], "status": record["status"], "topics": [], "note": f"The run is {record['status']}; read it again when it is finished.", **({"reason": record["reason"]} if record.get("reason") else {})}
        if not uncovered:
            return {"run": record["runId"], "status": record["status"], **topic_analysis.list_topics(analysis)}
        from . import topic_stories

        joined = topic_stories.join_topics(self.client, analysis["topics"])
        listed = topic_analysis.list_topics(analysis, covered={topic_id: bool(row["stories"]) for topic_id, row in joined.items()}, uncovered=True)
        return {"run": record["runId"], "status": record["status"], **listed,
                "note": "Topics whose sampled References have no linked Story (any stage, a spiked one included). The link is a Story citing, consulting or built on the Reference; a topic can still be covered by a Story nobody linked."}

    def topics_show(self, principal, *, id, run=None, section=None, period=None, fromDay=None, toDay=None, sample=None, seed=None) -> dict:
        from . import topic_analysis
        from .command_runner import InvalidArgument, NotFound

        record, analysis = self._topic_analysis(principal, run=run, section=section, period=period, fromDay=fromDay, toDay=toDay, sample=sample, seed=seed)
        if analysis is None:
            raise NotFound("No finished analysis for those parameters; start one with papyrus topics model.")
        try:
            topic = topic_analysis.find_topic(analysis, int(id))
        except (KeyError, ValueError):
            raise NotFound(f"Topic {' '.join(str(id).split())[:40]!r} is not in run {record['runId']}.") from None
        from . import topic_stories

        joined = topic_stories.join_topics(self.client, [topic])[int(topic["topicId"])]
        return {"run": record["runId"], "counts": analysis["counts"], "datePlacement": analysis["datePlacement"],
                "topic": {**{key: value for key, value in topic.items() if key != "members"}, "stories": joined["stories"], "covered": bool(joined["stories"]), "newEvidence": joined["newEvidence"]}}

    def topics_members(self, principal, *, id, run=None, section=None, period=None, fromDay=None, toDay=None, sample=None, seed=None, limit=50, nextToken=None) -> dict:
        from . import topic_analysis
        from .command_runner import InvalidArgument, NotFound

        record, analysis = self._topic_analysis(principal, run=run, section=section, period=period, fromDay=fromDay, toDay=toDay, sample=sample, seed=seed)
        if analysis is None:
            raise NotFound("No finished analysis for those parameters; start one with papyrus topics model.")
        try:
            topic = topic_analysis.find_topic(analysis, int(id))
            offset = int(nextToken) if nextToken is not None else 0
        except (KeyError, ValueError):
            raise NotFound(f"Topic {' '.join(str(id).split())[:40]!r} is not in run {record['runId']}.") from None
        return {"run": record["runId"], **topic_analysis.members_page(topic, limit=limit or 50, offset=offset)}
