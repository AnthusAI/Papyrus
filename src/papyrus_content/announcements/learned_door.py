"""What the newsroom's learned rules page asks of the announcements doors (PPY-e705a8).

The page lists what the drafter learned and lets an admin accept, reject or retire a rule, or turn an example off. Both the list and the changes are an admin's. The browser holds
no Python, so the image service function runs the same handlers the command line runs, over its own client:

* the rules document is read from the site's bucket (a read-only grant on ``tenants/<tenant>/site/learned_rules/``) and never written here: each change is a request to the site's
  agent-policy function, the only writer, which is invoked directly with the identity the door was called with, so it checks the same admin and records the same person;
* accepting and retiring also save a writing-guidelines version, which this function can do (it holds the guideline documents); a retry after a failure between the two writes
  finds the version already saved and finishes the change (``learned_rule_handlers._decision``);
* health and the examples are read from the stored Deliveries with this function's own client.
"""
from __future__ import annotations

import json
from typing import Any, Callable, Mapping

from papyrus_content.images.handlers import Caller, Handler, ImageOperationError, Outcome

from . import learned_rule_handlers
from .learned_rules import RemoteLearnedRulesStore
from .records import now_iso

READ_OPERATIONS = ("announcements_learned_rules_show", "announcements_learned_list")
WRITE_OPERATIONS = ("announcements_learned_rules_accept", "announcements_learned_rules_reject", "announcements_learned_rules_retire", "announcements_example_stop")
POLICY_FUNCTION_ENVIRONMENT = "PAPYRUS_AGENT_POLICY_FUNCTION"
SITE_BUCKET_ENVIRONMENT = "PAPYRUS_SITE_BUCKET"


def invoke_policy_function(environment: Mapping[str, str], identity: Mapping[str, Any]) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """The sender of a change to the learned rules: a direct invocation of the site's agent-policy function carrying the identity this door was called with."""
    def send(request: dict[str, Any]) -> dict[str, Any]:
        import boto3

        name = str(environment.get(POLICY_FUNCTION_ENVIRONMENT) or "").strip()
        if not name:
            return {"ok": False, "error": "service_unavailable", "message": f"{POLICY_FUNCTION_ENVIRONMENT} names no function, so the learned rules cannot be changed from here."}
        event = {"arguments": {"input": json.dumps(request)}, "identity": dict(identity)}
        answer = boto3.client("lambda").invoke(FunctionName=name, InvocationType="RequestResponse", Payload=json.dumps(event).encode("utf-8"))
        if answer.get("FunctionError"):
            return {"ok": False, "error": "service_unavailable", "message": "The site's agent-policy function failed. Nothing was changed."}
        return json.loads(answer["Payload"].read())

    return send


def site_store_in_bucket(client: Any, environment: Mapping[str, str]) -> Any:
    import boto3

    from papyrus_content.agent_policy.catalogue import SiteCatalogueTable
    from papyrus_content.site_store import SiteStore

    bucket = str(environment.get(SITE_BUCKET_ENVIRONMENT) or "").strip()
    if not bucket:
        raise ImageOperationError("service_unavailable", f"{SITE_BUCKET_ENVIRONMENT} names no bucket, so the learned rules cannot be read from here.")
    return SiteStore(boto3.client("s3"), bucket, SiteCatalogueTable(client))


def only_an_admin(handler: Handler) -> Handler:
    def checked(arguments: dict, caller: Caller) -> Outcome:
        if not caller.is_admin:
            raise ImageOperationError("not_authorized", "Only an admin sees or changes what the drafter learned. Nothing was changed.")
        return handler(arguments, caller)

    return checked


def handlers(client: Any, *, files: Any, environment: Mapping[str, str], identity: Mapping[str, Any], site_store: Any = None, send: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
             deliveries: Any = None, account_id: str | None = None, guidelines: Any = None) -> dict[str, Handler]:
    """The door's handlers for the page. ``site_store``, ``send``, ``deliveries`` and ``guidelines`` are what a spec supplies in place of the bucket, the function, the Deliveries
    and the guideline documents; each is built from ``client``, ``files`` and ``environment`` when left out."""
    from papyrus_content.guidelines.store import GuidelineStore

    def store(built: Any) -> RemoteLearnedRulesStore:
        return RemoteLearnedRulesStore(site_store or site_store_in_bucket(built, environment), send or invoke_policy_function(environment, identity), now=now_iso)

    def run(function: Callable[..., Outcome], **options: Any) -> Handler:
        def handler(arguments: dict, caller: Caller) -> Outcome:
            return function(client, arguments, caller, store(client), **options)

        return only_an_admin(handler)

    def decision(name: str) -> Handler:
        return run(learned_rule_handlers.LEARNED_RULE_HANDLERS[name], guidelines=guidelines or GuidelineStore(client, files))

    return {
        "announcements_learned_rules_show": run(learned_rule_handlers.learned_rules_show),
        "announcements_learned_list": run(learned_rule_handlers.learned_list, deliveries=deliveries, account_id=account_id),
        "announcements_example_stop": run(learned_rule_handlers.example_stop, deliveries=deliveries),
        **{name: decision(name) for name in ("announcements_learned_rules_accept", "announcements_learned_rules_reject", "announcements_learned_rules_retire")},
    }
