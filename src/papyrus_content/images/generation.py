"""Generating, reading and discarding pictures: image_generate, image_round_get, image_discard and image_capabilities. Applying one to a Story is ``apply.py``.

``generation_handlers`` binds the handlers to a client (for the guidelines), a candidate store and the providers a site may use. Spending needs the publication's settings to approve it and a provider that was handed in on purpose: the default
handler table does not contain these handlers, so nothing spends by accident. The tests and specs hand in a fake provider.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from .candidates import CLOSED, TERMINAL, CandidateStore
from .generation_settings import GenerationSettings, read_settings
from .handlers import Caller, Handler, ImageOperationError, Outcome
from .image_prices import actual_cost
from papyrus_content.picture_limits import MAX_PICTURE_BYTES

from .profile_handlers import _publication
from .prompt_preview import preview_prompt
from .providers import ImageProvider, ProviderFailure, ProviderRequest

FILE_FOLDER = "newsroom/image-candidates"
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


class Generation:
    def __init__(self, client: Any, store: CandidateStore, providers: dict[str, ImageProvider], *, files=None, now: Callable[[], str] = _now, new_id: Callable[[str], str] = _id):
        self.client, self.store, self.providers = client, store, providers
        self.files, self.now, self.new_id = files, now, new_id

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
        if caller.request_id:
            earlier = self.store.round_for_request(caller.request_id, caller.subject)
            if earlier is not None:
                return Outcome(self._round_result(earlier), publication)
        settings = self.settings()
        entry = self._model_entry(settings, arguments.get("model"))
        provider = self.providers.get(entry["provider"])
        if provider is None:
            raise ImageOperationError("generation_not_configured", f"No {entry['provider']} provider is available in this place.", details={"reason": "provider_unavailable"})
        preview = preview_prompt(self.client, arguments, caller, self.files)
        plans = preview.result["plans"]
        speed = "standard"
        round_id = self.new_id("round")
        target = arguments.get("target")
        round_record = {"roundId": round_id, "target": target, "sectionId": arguments.get("sectionId"), "use": arguments["use"], "imageType": plans[0]["imageType"],
                        "imageTypeChosenBy": plans[0]["imageTypeChosenBy"], "brief": arguments["brief"], "createdBy": caller.subject, "createdByKind": caller.kind,
                        **({"delegatedBy": caller.delegated_by} if caller.delegated_by else {}), "requestId": caller.request_id, "createdAt": self.now(),
                        "model": entry["name"], "lane": speed, "private": not target}
        self.store.save_round(round_record)
        spent = 0.0
        for plan in plans:
            candidate = {"id": self.new_id("candidate"), "roundId": round_id, "position": plan["position"], "status": "running", "imageType": plan["imageType"], "origin": "generated",
                         "lane": speed, "reviewStatus": "unreviewed", "createdAt": self.now(), "prompt": plan["text"], "resolutionHash": plan["resolutionHash"],
                         "profile": plan["profile"], "model": entry["name"], "provider": entry["provider"], "costUsd": 0.0,
                         }
            problem = self._ceiling_problem(settings, spent)
            if problem:
                candidate.update(status="failed", error={"code": "spend_ceiling_exceeded", "message": problem, "retryable": False})
                self.store.save_candidate(candidate)
                continue
            sizes = plan["settings"]
            request = ProviderRequest(plan["text"], entry["name"], int(sizes.get("width") or 1024), int(sizes.get("height") or 1024), entry.get("quality"), speed)
            try:
                image = provider.generate(request)
            except ProviderFailure as failure:
                candidate.update(status="failed", error={"code": failure.code, "message": failure.message, "retryable": failure.retryable})
                self.store.save_candidate(candidate)
                continue
            path = f"{FILE_FOLDER}/{round_id}/{candidate['id']}.{image.media_type.split('/')[-1]}"
            self.store.put_file(path, image.data)
            cost = actual_cost(entry["name"], image.input_tokens, image.output_tokens, speed)
            spent = round(spent + (cost or 0), 6)
            candidate.update(status="ready", filePath=path, mediaType=image.media_type, width=image.width, height=image.height, costUsd=cost or 0.0,
                             costKnown=cost is not None, usage={"inputTokens": image.input_tokens, "outputTokens": image.output_tokens}, providerRef=image.provider_ref,
                             checks=free_checks(image.data, image.media_type))
            self.store.save_candidate(candidate)
        return Outcome(self._round_result(round_record, preview.result["estimate"]), publication, preview.warnings)

    def _round_result(self, round_record: dict, estimate: dict | None = None) -> dict:
        candidates = self.store.candidates_of(round_record["roundId"])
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
        candidates = self.store.candidates_of(round_record["roundId"])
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
