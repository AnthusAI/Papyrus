"""The gated write door runs in the content-actions function and reads the live agent policy from the site bucket, so that function's role must be allowed to read the policy's objects.

A read the door makes that its role cannot make fails every agent run's first write with AccessDenied, after the checks before it have passed (the failure of Dec 25 on the first
Machines on Machines retry). The role's rights are read from amplify/site-backend.ts."""
from __future__ import annotations

import re
from fnmatch import fnmatchcase
from pathlib import Path

from papyrus_content import site_store
from papyrus_content.agent_policy.store import KIND as AGENT_POLICY_KIND

SITE_BACKEND = Path(__file__).resolve().parents[3] / "amplify" / "site-backend.ts"
BUCKET_OBJECT_PATTERN = re.compile(r"actions:\s*\[\s*\"s3:GetObject\"\s*\],\s*resources:\s*\[\s*`\$\{storageBucket\.bucketArn\}/([^`]+)`\s*\]")


def object_patterns_the_content_actions_role_may_read() -> list[str]:
    source = SITE_BACKEND.read_text(encoding="utf-8")
    return [match.group(1) for match in BUCKET_OBJECT_PATTERN.finditer(source) if "contentActionsLambda.addToRolePolicy" in source[max(0, match.start() - 120):match.start()]]


def test_the_content_actions_role_may_read_the_object_the_door_reads_the_agent_policy_from():
    key = site_store.version_key("machines-on-machines", AGENT_POLICY_KIND, 12)
    patterns = object_patterns_the_content_actions_role_may_read()
    assert any(fnmatchcase(key, pattern) for pattern in patterns), f"{key} is read by the gated write door but no s3:GetObject statement of the content-actions role covers it: {patterns}"


def test_the_grant_for_the_agent_policy_reads_only_the_policy_objects():
    patterns = object_patterns_the_content_actions_role_may_read()
    assert "tenants/*/site/agents/*" in patterns
    other_documents = site_store.version_key("machines-on-machines", "lists", 3)
    assert not any(fnmatchcase(other_documents, pattern) for pattern in patterns if pattern.startswith("tenants/"))
