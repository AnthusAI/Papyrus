"""Generating, reading and discarding pictures: image_generate, image_round_get, image_discard and image_capabilities. Applying one to a Story is ``apply.py``.

``generation_handlers`` binds the handlers to a client (for the guidelines), a candidate store and the providers a site may use. Spending needs the publication's settings to approve it and a provider that was handed in on purpose: the default
handler table does not contain these handlers, so nothing spends by accident. The tests and specs hand in a fake provider.

A round is made in one of two places, by one piece of code (``make_round``). On the command line the person's own machine holds the provider key, so ``generate`` plans the round, records its pictures
as ``running`` and makes them before it answers. On the hosted tools (the tools function holds no provider key and stops at 25 seconds) ``generate`` does every refusal and records the same round, then
hands its id to ``rounds`` (the site's wake queue, ``round_wake.py``) and answers at once; the site's background runner, which holds the publication's key and has the time, calls ``make_round``.
Whichever place makes it, no round stays ``running``: a failure, a refusal at making time, a deadline or a delivery that found its predecessor dead ends each picture ``failed`` with a reason, and
reading a round settles one the runner never finished (``settle_stale``). A picture whose making began is never made again, so nothing is paid for twice.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

from .candidates import CLOSED, TERMINAL, CandidateStore
from .generation_settings import GenerationSettings, read_settings
from .handlers import Caller, Handler, ImageOperationError, Outcome
from .image_prices import actual_cost
from papyrus_content.picture_limits import MAX_PICTURE_BYTES

from .profile_handlers import _publication
from .prompt_preview import preview_prompt
from .providers import PROVIDER_TIMEOUT_SECONDS, ImageProvider, ProviderFailure, ProviderRequest

FILE_FOLDER = "newsroom/image-candidates"
#: How long a round may stay ``running`` before reading it settles it: the wake queue delivers a wake at most twice, each hidden for the runner's whole run (``WAKE_VISIBILITY_TIMEOUT_SECONDS``, 960
#: s in amplify/agents/wake-queue.ts; ``round_wake_test.py`` fails when the two disagree), so a round the second delivery has not settled after twice that was never going to be made.
ROUND_STALE_AFTER_SECONDS = 2 * 960
#: What a runner keeps back from its own deadline after the last picture: the same recording margin as ``procedure_runner.SECONDS_KEPT_FOR_RECORDING``.
SECONDS_KEPT_FOR_RECORDING = 60
SIGNATURES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def summary(candidate: dict, store: CandidateStore | None = None) -> dict:
    keys = ("id", "position", "status", "imageType", "origin", "lane", "reviewStatus", "retryOf", "error")
    row = {key: candidate[key] for key in keys if candidate.get(key) is not None}
    row["reviewStatus"] = candidate.get("reviewStatus", "unreviewed")
    return row


def free_checks(data: bytes, expected_media_type: str) -> list[dict]:
    found = next((kind for signature, kind in SIGNATURES.items() if data.startswith(signature)), None)
    return [{"name": "format", "passed": found is not None and found == expected_media_type},
            {"name": "size", "passed": 0 < len(data) <= MAX_PICTURE_BYTES}]


class RoundQueue(Protocol):
    """Where a hosted request hands a recorded round to the site's background runner (``round_wake.WakeRoundQueue``). ``send`` raises when the round could not be handed over."""

    def provides(self, provider: str) -> bool: ...

    def send(self, round_record: dict) -> None: ...


def _seconds_since(stamp: str | None, now: str) -> float:
    try:
        then = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return (datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) - then).total_seconds()
    except (TypeError, ValueError):
        return 0.0


class Generation:
    def __init__(self, client: Any, store: CandidateStore, providers: dict[str, ImageProvider], *, files=None, now: Callable[[], str] = _now, new_id: Callable[[str], str] = _id,
                 rounds: RoundQueue | None = None):
        self.client, self.store, self.providers = client, store, providers
        self.files, self.now, self.new_id, self.rounds = files, now, new_id, rounds

    def settings(self) -> GenerationSettings:
        return read_settings(self.client, self.files)

    def capabilities(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        settings = self.settings()
        result = settings.public()
        result["spentTodayUsd"] = self.store.spent_on(self.now()[:10])
        return Outcome(result, publication)

    def _model_entry(self, settings: GenerationSettings, asked: str | None) -> dict:
        if not settings.configured:
            raise ImageOperationError("generation_not_configured", "This site has no image model set up. Add one under generation.models in the image guidelines.",
                                      details={"reason": "no_models"})
        if not settings.spend_approved:
            raise ImageOperationError("generation_not_configured", "Spending on image generation is not approved for this site, so nothing was made. A person approves it "
                                      "by setting generation.spendApproved in the image guidelines.", details={"reason": "spend_not_approved"})
        names = [model["name"] for model in settings.models]
        if asked and asked not in names:
            raise ImageOperationError("capability_unsupported", f"{asked} is not a model this site has approved.", details={"alternatives": names})
        return next(model for model in settings.models if not asked or model["name"] == asked)

    def _ceiling_problem(self, settings: GenerationSettings, round_spent: float) -> str | None:
        day = self.store.spent_on(self.now()[:10])
        if settings.per_day_ceiling_usd is not None and day >= settings.per_day_ceiling_usd:
            return f"The day's spending ceiling of ${settings.per_day_ceiling_usd} is reached (${day} spent)."
        if settings.per_round_ceiling_usd is not None and round_spent >= settings.per_round_ceiling_usd:
            return f"The round's spending ceiling of ${settings.per_round_ceiling_usd} is reached (${round_spent} spent)."
        return None

    def generate(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        request_id = arguments.get("requestId") or caller.request_id
        if request_id:
            earlier = self.store.round_for_request(request_id, caller.subject)
            if earlier is not None:
                return Outcome(self._round_result(earlier), publication)   # the same request again: the first round, nothing made and nothing paid
        settings = self.settings()
        entry = self._model_entry(settings, arguments.get("model"))
        if (self.providers.get(entry["provider"]) is None) if self.rounds is None else not self.rounds.provides(entry["provider"]):
            raise ImageOperationError("generation_not_configured", f"No {entry['provider']} provider is available in this place.", details={"reason": "provider_unavailable"})
        preview = preview_prompt(self.client, arguments, caller, self.files)
        plans = preview.result["plans"]
        if self.rounds is not None:   # nothing is made here, so a refusal the round would meet on its first picture is made now, before anything is recorded or queued
            problem = self._ceiling_problem(settings, 0.0)
            if problem:
                raise ImageOperationError("spend_ceiling_exceeded", problem, details={"perDayUsd": settings.per_day_ceiling_usd, "perRoundUsd": settings.per_round_ceiling_usd})
        speed = "standard"
        round_id = self.new_id("round")
        target = arguments.get("target")
        round_record = {"roundId": round_id, "target": target, "sectionId": arguments.get("sectionId"), "use": arguments["use"], "imageType": plans[0]["imageType"],
                        "imageTypeChosenBy": plans[0]["imageTypeChosenBy"], "brief": arguments["brief"], "createdBy": caller.subject, "createdByKind": caller.kind,
                        **({"delegatedBy": caller.delegated_by} if caller.delegated_by else {}), "requestId": request_id, "createdAt": self.now(),
                        "model": entry["name"], "provider": entry["provider"], "lane": speed, "private": not target}
        self.store.save_round(round_record)
        for plan in plans:
            sizes = plan["settings"]
            self.store.save_candidate({"id": self.new_id("candidate"), "roundId": round_id, "position": plan["position"], "status": "running", "imageType": plan["imageType"], "origin": "generated",
                                       "lane": speed, "reviewStatus": "unreviewed", "createdAt": self.now(), "prompt": plan["text"], "resolutionHash": plan["resolutionHash"],
                                       "profile": plan["profile"], "model": entry["name"], "provider": entry["provider"], "costUsd": 0.0,
                                       "providerRequest": {"width": int(sizes.get("width") or 1024), "height": int(sizes.get("height") or 1024), "quality": entry.get("quality"), "speed": speed}})
        if self.rounds is None:
            self.make_round(round_id)
        else:
            self._hand_over(round_record)
        return Outcome(self._round_result(round_record, preview.result["estimate"]), publication, preview.warnings)

    def _hand_over(self, round_record: dict) -> None:
        """Give a recorded round to the background runner. A round that cannot be handed over is ended as failed at once, and the person is told so."""
        try:
            self.rounds.send(round_record)
        except Exception as error:
            self._fail(round_record["roundId"], {"code": "service_unavailable", "message": "The round could not be handed to the site's background runner, so no picture was made and nothing was spent.",
                                                 "retryable": True})
            raise ImageOperationError("service_unavailable", f"The round could not be handed to the site's background runner ({type(error).__name__}). Round {round_record['roundId']} is recorded "
                                      "as failed and nothing was spent; ask again with a new request id.") from error

    def _fail(self, round_id: str, error: dict, *, only: Callable[[dict], bool] = lambda candidate: True) -> None:
        for candidate in self.store.candidates_of(round_id):
            if candidate["status"] == "running" and only(candidate):
                self.store.save_candidate({**candidate, "status": "failed", "error": error})

    def refuse_round(self, round_id: str, code: str, message: str) -> None:
        """End every picture not begun yet as failed, with the reason in words."""
        self._fail(round_id, {"code": code, "message": message, "retryable": True}, only=lambda candidate: not candidate.get("startedAt"))

    def make_round(self, round_id: str, *, seconds_available: float | None = None) -> None:
        """Make every picture of a recorded round that is still ``running``, one after another. The one place a picture is made, from the command line and from the site's background runner.

        Settings are read again here: a person may have turned spending off since the request. A picture whose making began (``startedAt``) in an earlier delivery that died is failed and not made again,
        because the provider may already have charged for it. Whatever happens, no picture of the round is left ``running``."""
        started = time.monotonic()
        round_record = self.store.get_round(round_id)
        if round_record is None:
            raise ImageOperationError("not_found", f"No round {round_id} in this publication.")
        try:
            settings = self.settings()
            spent = round(sum(row.get("costUsd") or 0 for row in self.store.candidates_of(round_id) if row["status"] != "running"), 6)
            for candidate in self.store.candidates_of(round_id):
                if candidate["status"] != "running":
                    continue
                if candidate.get("startedAt"):
                    self.store.save_candidate({**candidate, "status": "failed", "error": {"code": "runner_stopped", "retryable": True, "message":
                                               "The background runner stopped while this picture was being made. It may have been charged, so it was not made again; check the site's spend before asking again."}})
                    continue
                spent = self._make_candidate(candidate, settings, spent, None if seconds_available is None else seconds_available - (time.monotonic() - started))
        except Exception as error:
            self._fail(round_id, {"code": "generation_failed", "retryable": True, "message": f"The round stopped before this picture was finished ({type(error).__name__}). Check the site's spend before asking again."})
            raise

    def _make_candidate(self, candidate: dict, settings: GenerationSettings, spent: float, seconds_left: float | None) -> float:
        def fail(code: str, message: str, retryable: bool = False) -> float:
            self.store.save_candidate({**candidate, "status": "failed", "error": {"code": code, "message": message, "retryable": retryable}})
            return spent

        try:
            self._model_entry(settings, candidate["model"])
        except ImageOperationError as refusal:
            return fail(refusal.details.get("reason") or refusal.code, f"{refusal.message} Nothing was made.")
        provider = self.providers.get(candidate["provider"])
        if provider is None:
            return fail("provider_unavailable", f"No {candidate['provider']} provider is available where the picture is made. Nothing was made.")
        problem = self._ceiling_problem(settings, spent)
        if problem:
            return fail("spend_ceiling_exceeded", problem)
        if seconds_left is not None and seconds_left < PROVIDER_TIMEOUT_SECONDS + SECONDS_KEPT_FOR_RECORDING:
            return fail("timed_out", "The background runner ran out of time before this picture was started. Nothing was spent on it; ask again.", True)
        candidate = {**candidate, "startedAt": self.now()}
        self.store.save_candidate(candidate)   # recorded before the provider is called: a delivery that finds it again knows the call may have been charged
        wanted = candidate["providerRequest"]
        try:
            image = provider.generate(ProviderRequest(candidate["prompt"], candidate["model"], wanted["width"], wanted["height"], wanted.get("quality"), wanted["speed"]))
        except ProviderFailure as failure:
            candidate = {**candidate, "costKnown": failure.nothing_charged}
            return fail(failure.code, failure.message, failure.retryable)
        path = f"{FILE_FOLDER}/{candidate['roundId']}/{candidate['id']}.{image.media_type.split('/')[-1]}"
        self.store.put_file(path, image.data)
        reported = image.input_tokens or image.output_tokens
        cost = actual_cost(candidate["model"], image.input_tokens, image.output_tokens, wanted["speed"]) if reported else None   # no tokens reported is not a free picture
        self.store.save_candidate({**candidate, "status": "ready", "filePath": path, "mediaType": image.media_type, "width": image.width, "height": image.height, "costUsd": cost or 0.0,
                                   "costKnown": cost is not None, "usage": {"inputTokens": image.input_tokens, "outputTokens": image.output_tokens}, "providerRef": image.provider_ref,
                                   "checks": free_checks(image.data, image.media_type)})
        return round(spent + (cost or 0), 6)

    def settle_stale(self, candidates: list[dict]) -> list[dict]:
        """End as failed every picture that has been ``running`` longer than the runner and its queue can keep a round (``ROUND_STALE_AFTER_SECONDS``): the round was never picked up, or its
        runner died and its second delivery never came. Reading a round does this, so a dead round is never reported as running."""
        settled = []
        for candidate in candidates:
            if candidate["status"] == "running" and _seconds_since(candidate.get("createdAt"), self.now()) > ROUND_STALE_AFTER_SECONDS:
                began = bool(candidate.get("startedAt"))
                candidate = {**candidate, "status": "failed", "error": {"code": "timed_out", "retryable": True, "message":
                             ("The background runner started this picture and never finished it. It may have been charged, so it was not made again; check the site's spend before asking again."
                              if began else "The site's background runner never picked this picture up. Nothing was spent on it; ask again.")}}
                self.store.save_candidate(candidate)
            settled.append(candidate)
        return settled

    def _round_result(self, round_record: dict, estimate: dict | None = None) -> dict:
        candidates = self.settle_stale(self.store.candidates_of(round_record["roundId"]))
        spent = round(sum(row.get("costUsd") or 0 for row in candidates), 6)
        known = all(row.get("costKnown", True) for row in candidates if row["status"] == "ready")
        return {"roundId": round_record["roundId"], "imageType": round_record["imageType"], "imageTypeChosenBy": round_record["imageTypeChosenBy"],
                "candidates": [summary(row) for row in candidates],
                "estimate": estimate or {"priced": known, "usd": spent, "basis": "Worked out from the tokens the provider reported." if known else "Some pictures have no price on file."}}

    def round_get(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        round_record = self.store.get_round(arguments["roundId"])
        if round_record is None:
            raise ImageOperationError("not_found", f"No round {arguments['roundId']} in this publication.")
        candidates = self.settle_stale(self.store.candidates_of(round_record["roundId"]))
        result = {"roundId": round_record["roundId"], "use": round_record["use"], "imageType": round_record["imageType"], "brief": round_record["brief"],
                  "candidates": [summary(row) for row in candidates], "done": all(row["status"] in TERMINAL for row in candidates)}
        if round_record.get("target"):
            result["target"] = round_record["target"]
        return Outcome(result, publication)

    def discard(self, arguments: dict, caller: Caller) -> Outcome:
        publication = _publication(self.client)
        if arguments.get("candidateId"):
            candidate = self.store.get_candidate(arguments["candidateId"])
            if candidate is None:
                raise ImageOperationError("not_found", f"No picture {arguments['candidateId']} in this publication.")
            if candidate["status"] in CLOSED:
                raise ImageOperationError("candidate_closed", f"Picture {candidate['id']} is already {candidate['status']}.")
            chosen = [candidate]
        else:
            if self.store.get_round(arguments["roundId"]) is None:
                raise ImageOperationError("not_found", f"No round {arguments['roundId']} in this publication.")
            chosen = [row for row in self.store.candidates_of(arguments["roundId"]) if row["status"] not in CLOSED]
        for candidate in chosen:
            for path in (candidate.get("filePath"), candidate.get("darkFilePath")):
                if path:
                    self.store.delete_file(path)
            self.store.save_candidate({**candidate, "status": "rejected", "discardedBy": caller.subject, "discardedAt": self.now(), "discardReason": arguments["reason"],
                                       "filePath": None, "darkFilePath": None})
        return Outcome({"discarded": [row["id"] for row in chosen]}, publication)

    def candidate_get(self, arguments: dict, caller: Caller) -> Outcome:
        """One picture's record (without the private file path) and, while its file exists, a short-lived preview address (PPY-9ee137)."""
        publication = _publication(self.client)
        candidate = self.store.get_candidate(arguments["candidateId"])
        if candidate is None:
            raise ImageOperationError("not_found", f"No picture {arguments['candidateId']} in this publication.")
        candidate = self.settle_stale([candidate])[0]
        result: dict = {"candidate": {key: value for key, value in candidate.items() if key not in ("filePath", "darkFilePath")}}
        attachment = getattr(self.store, "picture_attachment", lambda path: None)(candidate["filePath"]) if candidate.get("filePath") else None
        if attachment:
            result["previewUrl"] = self.client.create_model_attachment_download(attachment["id"])["downloadUrl"]
        dark = getattr(self.store, "picture_attachment", lambda path: None)(candidate["darkFilePath"]) if candidate.get("darkFilePath") else None
        if dark:
            result["darkPreviewUrl"] = self.client.create_model_attachment_download(dark["id"])["downloadUrl"]
        return Outcome(result, publication)

    def select(self, arguments: dict, caller: Caller) -> Outcome:
        """Record a picture as the pick. It changes no Story and is not approval (PPY-9ee137)."""
        publication = _publication(self.client)
        if arguments.get("candidateRef"):
            raise ImageOperationError("source_not_allowed", "Stock pictures are chosen from the newsroom's picker for now; this selects generated pictures by candidateId.",
                                      details={"allowed": ["generated"]})
        candidate = self.store.get_candidate(arguments["candidateId"])
        if candidate is None:
            raise ImageOperationError("not_found", f"No picture {arguments['candidateId']} in this publication.")
        if candidate["status"] in CLOSED:
            raise ImageOperationError("candidate_closed", f"Picture {candidate['id']} is already {candidate['status']}.")
        if candidate["status"] != "ready":
            raise ImageOperationError("candidate_not_ready", f"Picture {candidate['id']} is {candidate['status']}.")
        selection = {"by": caller.subject, "byKind": "agent" if caller.kind == "agent" else "human", **({"delegatedBy": caller.delegated_by} if caller.delegated_by else {}),
                     "at": self.now(), "reason": arguments["reason"]}
        self.store.save_candidate({**candidate, "selection": selection})
        return Outcome({"candidateId": candidate["id"], "selection": selection}, publication)


def generation_handlers(client: Any, store: CandidateStore, providers: dict[str, ImageProvider], **options: Any) -> dict[str, Handler]:
    service = Generation(client, store, providers, **options)
    return {"image_capabilities": service.capabilities, "image_generate": service.generate, "image_round_get": service.round_get,
            "image_discard": service.discard, "image_candidate_get": service.candidate_get, "image_select": service.select}
