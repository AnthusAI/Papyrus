"""A recorded round of pictures handed to the site's background runner, and made there (PPY-8ea845).

The hosted tools function holds no provider key and stops at 25 seconds, and a picture takes longer, so ``images generate`` over the connector does everything that can refuse
(``Generation.generate``), records the round with its pictures ``running``, and puts one wake on the site's own wake queue (``agent_wakes``, the same queue and sender every other
start of the runner uses). The wake names the round and carries the NAME of the SSM parameter that holds the publication's key (never the key). The runner (``procedure_runner.run_wake``)
sees ``imageRound`` in the request, reads the key with its own role and calls ``Generation.make_round``: the same code the command line runs, so the making, the cost on the picture, the
spend note the budget counts and the failure states are one implementation.

* The wake key is ``procedure:image-round|manual|<round id>``: a round has one wake, a wake delivered twice (the queue's window, or a redelivery) finds the round already made or settled
  and makes nothing, and the queue's group (the round id) keeps two deliveries of one wake from running together.
* A runner that dies leaves its message on the queue; the second delivery (the queue's limit, ``WAKE_MAXIMUM_RECEIVES``) fails the picture whose making began and makes the rest.
* A wake that is never picked up is settled by whoever reads the round (``Generation.settle_stale``).
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable, Mapping

from .. import agent_wakes, wake_keys
from .candidate_store import ItemCandidateStore
from .generation import Generation
from .handlers import ImageOperationError
from .providers import OpenAIProvider
from .round_budget import RoundBudget
from ..spend_ledger import SpendError

IMAGE_ROUND = "imageRound"
PROCEDURE_KEY = "image-round"   # names the wake's owner and its queue group; no procedure of this key is registered or run
ENABLED = "PAPYRUS_IMAGE_ROUNDS_ENABLED"
#: What the function that sends the wake must know of its site: the brand id that names the queue, the site's API, and the name of the parameter holding the key.
REQUIRED_ENVIRONMENT = (("PAPYRUS_AGENT_PUBLICATION_ID", "publicationId"), ("PAPYRUS_GRAPHQL_ENDPOINT", "appsyncEndpoint"))
#: The names of the SSM parameters that hold each provider's key, by provider name: a JSON object in the sending function's environment (names, never keys). A provider with no entry has no key on this site.
KEY_PARAMETERS = "PAPYRUS_IMAGE_KEY_PARAMETERS"
#: The providers the runner can make pictures with, by the provider name in a site's approved models. Gemini is added here with its adapter (PPY-c7a616); nothing else changes.
PROVIDERS: dict[str, Callable[..., Any]] = {"openai": lambda api_key, post=None: OpenAIProvider(api_key=api_key, **({"post": post} if post else {}))}


def key_parameters(environ: Mapping[str, str]) -> dict[str, str]:
    try:
        found = json.loads(environ.get(KEY_PARAMETERS) or "{}")
    except ValueError:
        return {}
    return {name: value for name, value in found.items() if isinstance(name, str) and isinstance(value, str) and value.strip()} if isinstance(found, dict) else {}
#: A round is recorded before its wake is sent, but the catalog's indexes are read eventually consistent: the runner looks again for a moment before it calls the wake lost.
FIND_ATTEMPTS, FIND_PAUSE_SECONDS = 5, 2.0
SSM_PARAMETER = re.compile(r"^/[A-Za-z0-9_./-]{1,1000}$")


def wiring_problem(environ: Mapping[str, str]) -> str | None:
    """Why this function cannot hand rounds to the runner, or None when it can: the switch is on and the site's names are all set."""
    if environ.get(ENABLED) != "true":
        return "image rounds are not switched on for this site"
    missing = [name for name, _ in REQUIRED_ENVIRONMENT if not (environ.get(name) or "").strip()] + ([] if key_parameters(environ) else [KEY_PARAMETERS])
    return f"image rounds need {', '.join(missing)}" if missing else None


def wake_request(round_record: dict, environ: Mapping[str, str]) -> dict[str, Any]:
    """The runner's request for one round: its wake key, where the site is, and the name of its key's parameter."""
    problem = wiring_problem(environ)
    if problem:
        raise ValueError(problem)
    round_id, by, provider = round_record["roundId"], round_record.get("createdBy") or "someone", round_record["provider"]
    parameter = key_parameters(environ).get(provider)
    if not parameter:
        raise ValueError(f"this site has no key for the {provider} provider")
    request: dict[str, Any] = {"wakeKey": wake_keys.manual_key(wake_keys.owner(None, PROCEDURE_KEY), round_id), "actorLabel": "Papyrus image rounds", IMAGE_ROUND: {"roundId": round_id, "provider": provider},
                               "providerKeyParameter": parameter,
                               "trigger": {"kind": "image-round", "title": f"Pictures for round {round_id}"[:200], "summary": f"Make the pictures of image round {round_id}, which {by} asked for"[:500],
                                           "paid": True}}
    for name, field in REQUIRED_ENVIRONMENT:
        request[field] = environ[name].strip()
    for name, field in (("PAPYRUS_TENANT_ID", "tenantId"), ("PAPYRUS_SITE_BUCKET", "siteBucket")):
        if (environ.get(name) or "").strip():
            request[field] = environ[name].strip()
    return request


class WakeRoundQueue:
    """``Generation.rounds`` for the hosted tools: one wake on the site's wake queue for each round."""

    def __init__(self, environ: Mapping[str, str], send: Callable[[dict], None] | None = None):
        problem = wiring_problem(environ)
        if problem:
            raise ValueError(problem)
        self.environ, self._send = environ, send

    def provides(self, provider: str) -> bool:
        """Whether this site has a key for the provider, and the runner can make pictures with it."""
        return provider in key_parameters(self.environ) and provider in PROVIDERS

    def send(self, round_record: dict) -> None:
        (self._send or agent_wakes.wake_sender())(wake_request(round_record, self.environ))


def queue_from_environment(environ: Mapping[str, str] | None = None, send: Callable[[dict], None] | None = None) -> WakeRoundQueue:
    return WakeRoundQueue(os.environ if environ is None else environ, send)


class RoundNotMade(Exception):
    """The wake is not one this runner can run, or its round cannot be found. The message stays on the queue for its second delivery."""


def validate(request: dict) -> dict:
    from ..procedure_runner import APPSYNC_ENDPOINT
    from ..tenancy import TenantError, validate_tenant_id

    round_id = (request.get(IMAGE_ROUND) or {}).get("roundId")
    if not isinstance(round_id, str) or not round_id:
        raise RoundNotMade("an image round wake names its round")
    if not APPSYNC_ENDPOINT.match(str(request.get("appsyncEndpoint") or "")):
        raise RoundNotMade("appsyncEndpoint must be an AppSync GraphQL URL")
    parameter, provider = str(request.get("providerKeyParameter") or ""), str((request.get(IMAGE_ROUND) or {}).get("provider") or "")
    if provider not in PROVIDERS:
        raise RoundNotMade(f"the runner cannot make pictures with the {provider or 'unnamed'} provider")
    if not SSM_PARAMETER.match(parameter):
        raise RoundNotMade("an image round wake carries the SSM parameter that holds its provider's key (providerKeyParameter)")
    tenant = request.get("tenantId")
    if tenant is not None:
        try:
            tenant = validate_tenant_id(tenant) if isinstance(tenant, str) else None
        except TenantError:
            tenant = None
        if tenant is None:
            raise RoundNotMade("tenantId must be a valid publication tenant id")
    return {"roundId": round_id, "appsyncEndpoint": request["appsyncEndpoint"], "provider": provider, "keyParameter": parameter, "tenantId": tenant}


def make_the_round(round_id: str, provider: str, *, client: Any, api_key: Callable[[], str], seconds_available: float, make_store: Callable[[Any], Any] | None = None,
                   sleep: Callable[[float], None] = time.sleep, post=None, budget: RoundBudget | None = None) -> dict:
    """Find the round (the catalog's indexes lag a moment behind the write) and make its pictures, when the site's AI budget has room for them. Returns what became
    of each picture. ``run_wake`` always gives a ``budget``; a round is counted however its making ended, and by the second delivery when the first one died."""
    store = (make_store or ItemCandidateStore)(client)
    generation = Generation(client, store, {provider: PROVIDERS[provider](api_key, post)})
    for attempt in range(FIND_ATTEMPTS):
        if store.get_round(round_id) is not None:
            break
        if attempt + 1 == FIND_ATTEMPTS:
            raise RoundNotMade(f"image round {round_id} was not found on this site")
        sleep(FIND_PAUSE_SECONDS)
    waiting = [row for row in store.candidates_of(round_id) if row["status"] == "running" and not row.get("startedAt")]
    refusal = budget.refusal(round_id, len(waiting)) if budget is not None and waiting else None
    if refusal:
        generation.refuse_round(round_id, "spend_ceiling_exceeded", refusal)
    try:
        generation.make_round(round_id, seconds_available=seconds_available)
    finally:
        made = store.candidates_of(round_id) if budget is not None else []
        if budget is not None and (not refusal or any(row.get("startedAt") for row in made)):
            budget.count(round_id, made)
    return {"roundId": round_id, "candidates": [{"id": row["id"], "status": row["status"], **({"error": row["error"]["code"]} if row.get("error") else {})}
                                                for row in store.candidates_of(round_id)]}


def run_wake(request: dict, event: Any, context: Any) -> dict:
    """The runner's handling of one image round wake. Raising leaves the message on the queue for its second delivery; a round that was made or settled returns."""
    import boto3  # provided by the Lambda image

    from ..graphql_authoring import PapyrusGraphQLAuthoringClient
    from ..tenancy import TENANT_ID_ENVIRONMENT_VARIABLE

    checked = validate(request)
    key = boto3.client("ssm").get_parameter(Name=checked["keyParameter"], WithDecryption=True)["Parameter"]["Value"]
    os.environ.update(PAPYRUS_GRAPHQL_ENDPOINT=checked["appsyncEndpoint"], PAPYRUS_GRAPHQL_AUTH="iam")
    os.environ.pop(TENANT_ID_ENVIRONMENT_VARIABLE, None)   # a warm worker may have served another publication
    if checked["tenantId"]:
        os.environ[TENANT_ID_ENVIRONMENT_VARIABLE] = checked["tenantId"]
    remaining = context.get_remaining_time_in_millis() / 1000 if hasattr(context, "get_remaining_time_in_millis") else 840
    try:
        client, table_name = PapyrusGraphQLAuthoringClient(), os.environ.get("TRIGGER_TABLE_NAME")
        budget = RoundBudget.for_request(request, boto3.resource("dynamodb").Table(table_name) if table_name else None, client, boto3.client("s3"))
        result = make_the_round(checked["roundId"], checked["provider"], client=client, api_key=lambda: key, seconds_available=remaining, budget=budget)
    except ImageOperationError as error:   # the round's own refusals are already written on its pictures; the runner reports the type only
        print(json.dumps({"imageRound": checked["roundId"], "state": "refused", "code": error.code}))
        return {"imageRound": checked["roundId"], "runStatus": "refused", "error": error.code}
    except (RoundNotMade, SpendError):   # a round that could not be counted is counted by the second delivery, which makes nothing again
        raise
    except Exception as error:   # make_round has already ended every picture as failed; nothing is left running, and the wake is spent
        print(json.dumps({"imageRound": checked["roundId"], "state": "failed", "error": type(error).__name__}))
        return {"imageRound": checked["roundId"], "runStatus": "failed", "error": type(error).__name__}
    print(json.dumps({"imageRound": result}, default=str))
    return {**result, "runStatus": "made"}
