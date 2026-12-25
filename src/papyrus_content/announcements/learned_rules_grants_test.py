"""The learned rules page reads and writes only what the two functions' roles are granted (PPY-e705a8).

The grants are listed in ``amplify/functions/agent-policy/site-document-grants.json`` and both functions' wiring reads that file, so this test and the deployed roles cannot differ. A missing
grant has stopped a function at start before (LinkedIn, the newsletter lists); here the stand-in for the bucket refuses every key the role is not granted, as AWS does."""
from __future__ import annotations

import fnmatch
import io
import json
from pathlib import Path

import pytest

from papyrus_content.agent_policy import AgentPolicyStore
from papyrus_content.agent_policy.function import handle
from papyrus_content.agent_policy.function_test import ENVIRONMENT, Bucket, Catalogue
from papyrus_content.site_store import SiteStore

from . import learned_door
from .learned_door_test import ADMIN, IDENTITY, Client, clock, drafter_reads, the_page_for_one_site, writing_guidelines  # noqa: F401  (the fixture applies to this module too)
from .learned_rules import KIND

ROOT = Path(__file__).parents[3]
GRANTS = json.loads((ROOT / "amplify/functions/agent-policy/site-document-grants.json").read_text())


class AccessDenied(Exception):
    pass


class BucketOfARole(Bucket):
    """The site's bucket as one role sees it: a read of a key the role holds no read on, or a write it holds no write on, is refused."""

    def __init__(self, readable, writable):
        super().__init__()
        self.readable, self.writable, self.refused = readable, writable, []

    def _allowed(self, key, patterns):
        return any(fnmatch.fnmatch(key, pattern) for pattern in patterns)

    def put_object(self, Bucket, Key, Body, ContentType):
        if not self._allowed(Key, self.writable):
            self.refused.append(("put", Key))
            raise AccessDenied(f"put {Key}")
        super().put_object(Bucket, Key, Body, ContentType)

    def get_object(self, Bucket, Key):
        if not self._allowed(Key, self.readable):
            self.refused.append(("get", Key))
            raise AccessDenied(f"get {Key}")
        return super().get_object(Bucket, Key)


def the_two_roles():
    shared_objects, catalogue = {}, Catalogue()
    policy_function_patterns = GRANTS["agentPolicyFunctionObjectKeyPatterns"]
    policy_bucket = BucketOfARole(policy_function_patterns, policy_function_patterns)
    image_service_patterns = [f"tenants/alpha/site/{kind}/*" for kind in GRANTS["imageServiceReadOnlySiteDocumentKinds"]]
    image_service_bucket = BucketOfARole(image_service_patterns, [])
    for bucket in (policy_bucket, image_service_bucket):
        bucket.objects = shared_objects
    return AgentPolicyStore(SiteStore(policy_bucket, "bucket", catalogue)), SiteStore(image_service_bucket, "bucket", catalogue), policy_bucket, image_service_bucket


def test_the_rules_document_is_one_of_the_documents_both_roles_are_granted():
    assert f"tenants/*/site/{KIND}/*" in GRANTS["agentPolicyFunctionObjectKeyPatterns"]
    assert KIND in GRANTS["imageServiceReadOnlySiteDocumentKinds"]


def test_listing_accepting_and_retiring_a_rule_touch_only_what_the_roles_are_granted():
    policy, image_service_store, policy_bucket, image_service_bucket = the_two_roles()

    def send(request):
        return handle({"identity": IDENTITY, "arguments": {"input": json.dumps(request)}}, policy, ENVIRONMENT, "alpha")

    writing = writing_guidelines()
    door = learned_door.handlers(Client(), files=None, environment={}, identity=IDENTITY, site_store=image_service_store, send=send, guidelines=writing, deliveries=object(), account_id="mom")
    rules = learned_door.RemoteLearnedRulesStore(image_service_store, send, now=clock())
    from . import learned_rule_handlers
    identifier = learned_rule_handlers.learned_rules_propose(Client(), {"channel": "x", "kind": "story_published", "guidance": "Open with what changed.", "reason": "Two people agree", "evidence": ["delivery-1"]}, ADMIN, rules).result["rules"][0]["id"]
    door["announcements_learned_rules_accept"]({"rule": identifier, "reason": "Matches"}, ADMIN)
    assert [rule["state"] for rule in door["announcements_learned_rules_show"]({}, ADMIN).result["rules"]] == ["accepted"]
    door["announcements_learned_rules_retire"]({"rule": identifier, "reason": "No longer wanted"}, ADMIN)
    assert drafter_reads(writing) == []
    assert policy_bucket.refused == [] and image_service_bucket.refused == []


def test_the_image_service_role_cannot_write_the_rules_so_a_change_made_here_would_fail_loudly():
    _, image_service_store, _, image_service_bucket = the_two_roles()
    from .learned_rules import LearnedRulesStore

    with pytest.raises(AccessDenied):
        LearnedRulesStore(image_service_store, now=clock()).propose("alpha", "ryan", channel="x", kind="story_published", guidance="Open with what changed.", severity="guidance", reason="r", evidence=["d"])
    assert image_service_bucket.refused and image_service_bucket.refused[0][0] == "put"


def test_a_key_outside_the_granted_kinds_is_refused_so_the_test_can_fail():
    policy, _, policy_bucket, _ = the_two_roles()
    with pytest.raises(AccessDenied):
        policy_bucket.put_object("bucket", "tenants/alpha/site/elsewhere/1.json", b"{}", "application/json")


def test_both_functions_wiring_reads_the_same_grants_file():
    for wiring in ("amplify/functions/agent-policy/wire.ts", "amplify/functions/image-service/wire.ts"):
        assert "site-document-grants.json" in (ROOT / wiring).read_text(), wiring
    assert "imageServiceAppsyncFieldsForLearnedRules" in (ROOT / "amplify/functions/image-service/wire.ts").read_text()
