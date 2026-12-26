"""One translation run against a site: collect, run the stages, save, report back (``papyrus.story.localize``, PPY-843a7c, PPY-ca4f1e).

The procedure's tool (``papyrus_newsroom.tactus_tools.papyrus_localize_story``) is this function, so a run started from the cloud runner and one
started from the CLI are the same run. Every failure raises: the run fails with its reason, nothing is published, and the next start continues
from the stored stages.
"""
from __future__ import annotations

from typing import Any, Callable

from . import desired_state
from .engine import Localizer, finish
from .models import LocalizeModels, ResponsesModels, Spend
from ..tweet_translation import post_translator_for
from .record import NothingToDo, collect, report_back, save, stage_store_for


def procedure_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return f"papyrus-newsroom {version('papyrus-newsroom')}"
    except PackageNotFoundError:
        return "papyrus-newsroom (source checkout)"


def _hand_back_to_dispatcher(client, wanted: dict[str, Any], *, run_key: str, reason: str, automation_id: str | None) -> None:
    """Put the request back to ``wanted`` under an automation, since the dispatcher starts only a request that names one: the run's own, else the one the request
    already names, else the site's translate-on-publish automation (a person's in-process run has none of the first two). With none of them there is nobody to start
    the next wake, so the request says that and ends ``waiting``, never ``wanted`` for a dispatcher that will skip it."""
    from .auto import site_automation

    continuing = automation_id or wanted.get("automationId") or site_automation(client)
    if continuing:
        desired_state.requeue(client, wanted, run_key=run_key, reason=reason, automation_id=continuing)
    else:
        desired_state.record_outcome(client, wanted, state="waiting", run_key=run_key,
                                     reason=f"{reason} No automation continues it: run `papyrus stories localizations create` again, or name one with `languages.auto`.")


def localize_story(client, *, story: str, language: str, ceiling_usd: float | None = None, source_version: int | None = None, automation_id: str | None = None,
                   procedure_key: str | None = None, deadline: float | None = None, clock: Callable[[], float] | None = None,
                   models: Callable[[Spend], LocalizeModels] | None = None) -> dict[str, Any]:
    """Translate the published version of ``story`` into ``language`` and save it as an unpublished version of its localization.

    The run starts only from the desired-state record (``desired_state``): with none, or with one naming a newer source than ``source_version``
    (the version the run was started for, default the published one), it stops before any model call. Its outcome is recorded on the record.

    Returns the procedure's output: ``{story, language, version, reason, outcome, published, rounds, costUsd, sourceCharacters, findings, runKey,
    imagesWithText}``. ``outcome`` is ``saved`` (the translation the agent declared done; ``reason`` is its summary), ``waiting`` (the run's budget was
    reached: nothing is saved and the next start resumes from the stored turns), ``unchanged`` or ``stopped``. There is no held or failed outcome, and no
    review request is raised. When ``deadline`` (the moment the runner stops this process, from the runner's own configuration) comes near, the run stops itself
    with every turn stored, puts its request back to ``wanted`` (``desired_state.requeue``) and ends ``waiting``: the dispatcher starts the next wake, which continues from
    the stored turns. No run ends failed or timed out for a long translation. ``rounds`` is the number of turns of the agent. ``imagesWithText`` counts the source's figures or cover that hold words and
    have no language variant yet: advice for an editor, who may localize them (docs/figures.md); it never stops the run."""
    spend = Spend()
    model = (models or (lambda s: ResponsesModels(s)))(spend)
    try:
        request = collect(client, story=story, language=language, judge=model.judge, procedure_version=procedure_version(), ceiling_usd=ceiling_usd,
                          automation_id=automation_id, procedure_key=procedure_key)
    except NothingToDo as reason:
        return {"story": story, "language": language, "version": "", "reason": str(reason), "outcome": "stopped", "published": False,
                "rounds": 0, "costUsd": 0.0, "sourceCharacters": 0, "findings": {}, "runKey": "", "imagesWithText": 0}
    wanted = desired_state.current(client, request.source.lineage_id, request.language)
    stale = desired_state.stale_reason(wanted, {"versionNumber": source_version or request.source.version_number})
    if stale:
        return {"story": request.localization_lineage, "language": request.language, "version": "", "reason": stale,
                "outcome": "stopped", "published": False, "rounds": 0, "costUsd": 0.0, "sourceCharacters": 0, "findings": {},
                "runKey": request.run_key, "imagesWithText": 0}
    try:
        return _translate_and_record(client, request, wanted, spend, model, automation_id=automation_id, deadline=deadline, clock=clock)
    except Exception as error:
        desired_state.record_outcome(client, wanted, state="failed", run_key=request.run_key, reason=f"{type(error).__name__}: {error}")
        raise


def _translate_and_record(client, request, wanted: dict[str, Any], spend: Spend, model: LocalizeModels, *, automation_id: str | None,
                          deadline: float | None, clock: Callable[[], float] | None) -> dict[str, Any]:
    """The stages, the save and the report back. Any failure in any of them, the save and the report included, is the caller's to record on the request, so a
    request never stays ``started`` for a run that has ended."""
    stages = stage_store_for(client, request)
    outcome = Localizer(request, models=model, spend=spend, stages=stages, deadline=deadline, clock=clock).run()
    newer = desired_state.stale_reason(desired_state.current(client, request.source.lineage_id, request.language),
                                       {"versionNumber": request.source.version_number})
    if newer and not outcome.get("repeated"):   # the Story was republished while this run worked: the newer request has its own run, and this one saves nothing
        return {"story": request.localization_lineage, "language": request.language, "version": "", "reason": newer, "outcome": "stopped",
                "published": False, "rounds": outcome["rounds"], "costUsd": outcome["costUsd"],
                "sourceCharacters": 0, "findings": outcome["findings"], "runKey": request.run_key, "imagesWithText": 0}
    if desired_state.taken_over(wanted, desired_state.current(client, request.source.lineage_id, request.language)) and not outcome.get("repeated"):
        return {"story": request.localization_lineage, "language": request.language, "version": "", "outcome": "stopped", "published": False,
                "reason": "the request was settled by someone else (a person's import, or a newer request) while this run worked; it saves nothing and leaves the request as it is",
                "rounds": outcome["rounds"], "costUsd": outcome["costUsd"], "sourceCharacters": 0, "findings": outcome["findings"], "runKey": request.run_key, "imagesWithText": 0}
    version = ""
    if outcome.get("repeated"):
        version = outcome.get("version", "")
    elif outcome["outcome"] == "saved":
        version = save(client, request, outcome, translate_post=post_translator_for(model, spend))["id"]
        report_back(client, request, outcome["provenance"]["reportBack"])
        outcome = {**outcome, "version": version}
        finish(request, stages, outcome)
    state = "unchanged" if outcome.get("repeated") else outcome["outcome"]
    if outcome.get("requeue"):   # the time window ended the run, not a verdict: the request goes back to the dispatcher for a new wake
        _hand_back_to_dispatcher(client, wanted, run_key=request.run_key, reason=outcome["reason"], automation_id=automation_id)
    else:
        desired_state.record_outcome(client, wanted, state=state, run_key=request.run_key, reason=outcome["reason"])
    return {"story": request.localization_lineage, "language": request.language, "version": version,
            "reason": outcome["reason"], "outcome": outcome["outcome"] if not outcome.get("repeated") else "unchanged", "published": False,
            "rounds": outcome["rounds"], "costUsd": outcome["costUsd"],
            "sourceCharacters": outcome["provenance"]["blocks"]["sourceCharactersTranslated"] if "provenance" in outcome else 0,
            "findings": outcome["findings"], "runKey": request.run_key,
            "imagesWithText": sum(1 for image in request.source.images_with_text if not image["localized"]),
            "imagesWithTextDetail": list(request.source.images_with_text)}
