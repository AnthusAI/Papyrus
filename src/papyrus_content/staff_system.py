"""The ``papyrus system`` read commands (PPY-7f1d9e), mixed into ``command_runner.StaffReads``.

They read the site's infrastructure: build jobs (Amplify), the AI spend ledger (the shared monitoring table), corpus catalog files (S3) and the deployed
configuration. They are for the site's admin group: over the hosted tools ``call_unified_tool`` refuses anyone else and the help never lists them, and each
handler checks again. The tools function gets only the narrow read grants ``amplify/mcp-tools/system-read-access.ts`` names, on every site with MCP.
A command whose source is not configured on the site is removed from its available commands (``configured_system_commands``).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from .command_registry import verb_words

SYSTEM_READ_COMMANDS = verb_words("system deployments show", "system costs show", "system costs impact", "system corpora show", "system config show")
CMS_APP_ENV, CMS_BRANCH_ENV, STAGING_BRANCH_ENV = "PAPYRUS_CMS_AMPLIFY_APP_ID", "PAPYRUS_CMS_BRANCH", "PAPYRUS_STAGING_BRANCH"
READER_APP_ENV = "PAPYRUS_READER_AMPLIFY_APP_ID"
TENANT_ENV, MONITORING_PARAMETER_ENV, SITE_BUCKET_ENV, SITE_CONFIG_ENV = "PAPYRUS_TENANT_ID", "PAPYRUS_MONITORING_TABLE_PARAMETER", "PAPYRUS_SITE_BUCKET", "PAPYRUS_SITE_CONFIG"
CATALOG_READ_LIMIT_BYTES = 5 * 1024 * 1024
COMMIT_MESSAGE_LENGTH = 120


def configured_system_commands(environment: Mapping[str, str]) -> frozenset[str]:
    """The system commands whose source the site configured: config and corpora always, deployments with an Amplify app, costs with a tenant and a ledger table."""
    present = {key for key, value in environment.items() if str(value).strip()}
    tools = {"system config show", "system corpora show"}
    if CMS_APP_ENV in present or READER_APP_ENV in present:
        tools.add("system deployments show")
    if TENANT_ENV in present:
        tools.add("system costs impact")
    if TENANT_ENV in present and MONITORING_PARAMETER_ENV in present:
        tools.add("system costs show")
    return frozenset(tools)


@dataclass
class SystemSources:
    """The AWS clients the system reads use, each made on first use so a command touches only what it reads. Tests hand in fakes."""
    amplify: Callable[[], Any]
    table: Callable[[], Any]
    s3: Callable[[], Any]
    environment: Mapping[str, str]

    @classmethod
    def from_environment(cls, environment: Mapping[str, str] | None = None, *, amplify=None, table=None, s3=None) -> "SystemSources":
        environment = os.environ if environment is None else environment

        def make_amplify():
            from .rebuild_trigger import _create_amplify_client

            return _create_amplify_client()

        def make_table():
            from .announcements.spend import ledger_from_environment

            return ledger_from_environment(environment).table

        def make_s3():
            import boto3

            return boto3.client("s3")

        return cls(amplify or make_amplify, table or make_table, s3 or make_s3, environment)


def _time(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value else None)


class StaffSystemReads:
    site_admin = False
    system_sources: SystemSources | None = None

    def _sources(self) -> SystemSources:
        if self.system_sources is None:
            self.system_sources = SystemSources.from_environment()
        return self.system_sources

    def _require_site_admin(self, principal) -> None:
        from .command_runner import ToolForbidden

        if not (getattr(principal, "is_operator", False) or self.site_admin):
            self._require_a_sign_in_on_the_command_line()
            raise ToolForbidden("papyrus system is for the site's admin group (admin). Ask an admin.")

    def _require_a_sign_in_on_the_command_line(self) -> None:
        """A command-line run with no sign-in is told to log in (the refusal every moved command gives), not that it is not an admin: nobody has said who it is yet."""
        endpoint = getattr(getattr(self, "client", None), "endpoint", None)
        if getattr(self, "through", None) == "cli" and endpoint:
            from .cli_user_auth import AuthError, selected_headers
            from .operator_errors import OperatorError

            try:
                selected_headers(endpoint)
            except OperatorError as error:
                raise AuthError(str(error)) from None

    def system_deployments_status(self, principal, *, limit: int = 5) -> dict:
        from .command_runner import InvalidArgument
        from .rebuild_trigger import DEFAULT_READER_BRANCH, READER_APP_ID_ENV, READER_BRANCH_ENV

        self._require_site_admin(principal)
        sources = self._sources()
        environment = sources.environment
        cms_app, cms_branch = (environment.get(CMS_APP_ENV) or "").strip(), (environment.get(CMS_BRANCH_ENV) or "").strip()
        targets: list[tuple[str, str, str]] = []
        if cms_app and cms_branch:
            targets.append(("cms", cms_app, cms_branch))
        reader_app, reader_branch = (environment.get(READER_APP_ID_ENV) or "").strip(), (environment.get(READER_BRANCH_ENV) or "").strip() or DEFAULT_READER_BRANCH
        if reader_app:
            targets.append(("reader", reader_app, reader_branch))
        staging = (environment.get(STAGING_BRANCH_ENV) or "").strip()
        if cms_app and staging:
            targets.append(("staging", cms_app, staging))
        if not targets:
            raise InvalidArgument(f"No build is configured on this site: set {CMS_APP_ENV} with {CMS_BRANCH_ENV}, or {READER_APP_ENV}.")
        client = sources.amplify()
        result = []
        for name, app_id, branch in targets:
            summaries = client.list_jobs(appId=app_id, branchName=branch, maxResults=limit).get("jobSummaries") or []
            result.append({"target": name, "appId": app_id, "branch": branch,
                           "jobs": [{"jobId": job.get("jobId"), "status": job.get("status"), "jobType": job.get("jobType"), "commitId": job.get("commitId"),
                                     "commitMessage": (job.get("commitMessage") or "")[:COMMIT_MESSAGE_LENGTH], "startTime": _time(job.get("startTime")),
                                     "endTime": _time(job.get("endTime"))} for job in summaries]})
        return {"targets": result}

    def _tenant(self) -> str | None:
        return (getattr(self.client, "tenant_id", None) or (self._sources().environment.get(TENANT_ENV) or "").strip()) or None

    def system_costs_summary(self, principal, *, period: str | None = None, responsibility: str | None = None, now: datetime | None = None) -> dict:
        from . import spend_ledger
        from .command_runner import InvalidArgument

        self._require_site_admin(principal)
        tenant = self._tenant()
        if not tenant:
            raise InvalidArgument("The cost ledger needs the site's tenant: set PAPYRUS_TENANT_ID on the tools function.")
        scope = f"ai:{responsibility}" if responsibility else "ai"
        table = self._sources().table()
        now = now or datetime.now(timezone.utc)   # ``now`` is the test's clock; no caller passes it
        cycles = []
        for name in ([period] if period else list(spend_ledger.PERIODS)):
            start = spend_ledger.cycle_start(name, now)
            held = spend_ledger.spent_in(table, tenant_id=tenant, scope=scope, start=start)
            cycles.append({"period": name, "cycleStart": start.isoformat(), "usd": str(held.usd), "calls": held.calls, "unpricedCalls": held.unpricedCalls, "partial": held.partial})
        return {"tenant": tenant, "scope": scope, "cycles": cycles, "halted": spend_ledger.halt_reason(table, tenant),
                "note": "The ledger counts only the cycle of the site's budget period. The other cycles read zero because nothing is added to them, not because nothing was spent."}

    def system_costs_impact(self, principal, *, now: datetime | None = None) -> dict:
        from .agent_definitions.cli import _policy_store_for_site
        from .agent_policy.usage_impact import usage_impact

        self._require_site_admin(principal)
        now = now or datetime.now(timezone.utc)
        return usage_impact(self.client, lambda client: _policy_store_for_site(client).read(client.tenant_id), now=now)

    def system_corpora_status(self, principal, *, corpusKey: str | None = None) -> dict:
        from .catalog import catalog_items
        from .corpora import parse_s3_uri
        from .steering import VALID_CORPUS_ROLES
        from .command_runner import NotFound
        from .tenant_knowledge_keys import corpus_key_of, own_corpora

        self._require_site_admin(principal)
        # One index read for each corpus role (a small partition), never the whole table.
        found = [row for role in sorted(VALID_CORPUS_ROLES) for row in self.client.list_by_index("knowledgeCorporaByRoleAndName", role)]
        rows = own_corpora(found, getattr(self.client, "tenant_id", None))
        wanted = [row for row in rows if not corpusKey or corpus_key_of(str(row.get("id") or "")) == corpusKey]
        if corpusKey and not wanted:
            raise NotFound(f"This site has no corpus {corpusKey}.", field="corpusKey")
        sources = self._sources()
        bucket = (sources.environment.get(SITE_BUCKET_ENV) or "").strip()
        corpora = []
        for row in wanted:
            key = corpus_key_of(str(row.get("id") or ""))
            prefix = f"s3://{bucket}/corpora/{key}/" if bucket else None
            entry: dict[str, Any] = {"key": key, "id": row.get("id"), "role": row.get("role"), "itemCount": row.get("itemCount"), "s3Prefix": prefix, "issues": []}
            entry["catalog"] = self._catalog(sources, parse_s3_uri(prefix), catalog_items, entry["issues"], row.get("itemCount"))
            corpora.append(entry)
        return {"corpora": corpora}

    def _catalog(self, sources: SystemSources, location: dict | None, catalog_items, issues: list[str], registered: Any) -> dict:
        if not location:
            issues.append("catalog_not_readable")
            return {"exists": False, "uri": None, "bytes": 0, "lastModified": None}
        key = f"{location['key'].rstrip('/')}/metadata/catalog.json"
        uri = f"s3://{location['bucket']}/{key}"
        s3 = sources.s3()
        try:
            head = s3.head_object(Bucket=location["bucket"], Key=key)
        except Exception as error:   # noqa: BLE001 - a missing object and a refused read are different answers
            code = str(getattr(error, "response", {}).get("Error", {}).get("Code", ""))
            issues.append("missing_s3_catalog" if code in ("404", "NoSuchKey", "NotFound") else "catalog_not_readable")
            return {"exists": False, "uri": uri, "bytes": 0, "lastModified": None}
        size = int(head.get("ContentLength") or 0)
        catalog = {"exists": True, "uri": uri, "bytes": size, "lastModified": _time(head.get("LastModified"))}
        if size > CATALOG_READ_LIMIT_BYTES:
            issues.append("catalog_not_readable")
            return {**catalog, "note": f"The catalog is larger than {CATALOG_READ_LIMIT_BYTES // (1024 * 1024)} MB, so its items were not counted."}
        try:
            catalog["items"] = len(catalog_items(json.loads(s3.get_object(Bucket=location["bucket"], Key=key)["Body"].read().decode("utf-8"))))
        except Exception:   # noqa: BLE001
            issues.append("catalog_not_readable")
            return catalog
        if registered is not None and catalog["items"] != registered:
            issues.append("s3_not_registered_in_graphql")
        return catalog

    def system_config_show(self, principal) -> dict:
        from .editorial_checks import GraphQLEditorialStore, settings_from
        from .publish_gate import publish_approval

        self._require_site_admin(principal)
        raw = (self._sources().environment.get(SITE_CONFIG_ENV) or "").strip()
        try:
            site = json.loads(raw) if raw else {"source": "unavailable"}
        except ValueError:
            site = {"source": "unavailable"}
        settings = settings_from(GraphQLEditorialStore(execute=self.client.graphql, tenant_id=getattr(self.client, "tenant_id", None)))
        languages = settings.get("languages") or {}
        return {"site": site, "editorial": {"enabled": settings.get("enabled"), "languages": {key: languages.get(key) for key in ("primary", "enabled", "public")}},
                "publishApproval": publish_approval(self.client)}
