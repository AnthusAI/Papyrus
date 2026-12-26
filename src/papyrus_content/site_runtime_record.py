"""Where a site is, as its own deploy says: one SSM parameter for each site, `/papyrus/sites/<site>/runtime` (docs/procedure-runner.md, "The site's own record").

The shared procedure runner serves every site in the account. It takes the site from the queue that delivered a wake (agent_wakes.py) and the site's endpoint,
tenant, bucket and key parameter names from this record. A wake that still carries any of them must agree with the record.

The record arrives in two releases, told apart by `SITE_RECORD_REQUIRED`. In the first, a site whose deploy has not written its record yet runs on what the wake
carries, with a warning in the runner's log. In the second, such a site runs nothing. A record that is malformed or cannot be read refuses the wake in both.

The site's deploy writes the record (`papyrus procedures sync-schedules`), with a role that may write this one parameter. The runner only reads it.
The record holds names and addresses, never a key.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Iterable, Mapping

from .agent_wakes import WakeSiteRejected, site_id
from .policy_location import S3_BUCKET
from .tenancy import TenantError, validate_tenant_id

RECORD_VERSION = 1
APPSYNC_ENDPOINT = re.compile(r"https://[a-z0-9]+\.appsync-api\.[a-z0-9-]+\.amazonaws\.com/graphql")
SSM_PARAMETER = re.compile(r"/[A-Za-z0-9_./-]{1,1000}")
SITE_FIELDS = ("appsyncEndpoint", "tenantId", "policyOwner", "siteBucket", "openaiKeyParameter")
REQUIRED_FIELDS = ("appsyncEndpoint", "siteBucket")
PROVIDER_KEYS = "providerKeyParameters"        # image rounds: the name of each picture provider's key parameter, by provider
MESSAGE_PROVIDER_KEY = "providerKeyParameter"  # the one of them an image round wake may still carry
BACKEND_OUTPUT = "agentRuntime"                # amplify/agents/runtime-output.ts: what the backend adds to amplify_outputs.json for this record
SECONDS_A_RECORD_IS_KEPT = 60
MISSING_RECORD_WARNING = "site_record_missing"
SITE_RECORD_REQUIRED = False                   # release 2 of the rollout (docs/procedure-runner.md, "The two releases") makes this True, once every site has its record


class SiteRecordError(ValueError):
    """The site's record cannot be written, or a stored one is not a record. The message says why."""


def parameter_name(site: object) -> str:
    return f"/papyrus/sites/{site_id(site)}/runtime"


def checked_record(site: str, record: Any) -> dict[str, Any]:
    """The record when it is a well-formed record of this site, with every field present (None for a tenant or key the site has not). Raises `SiteRecordError`."""
    if not isinstance(record, dict) or record.get("version") != RECORD_VERSION or record.get("site") != site_id(site):
        raise SiteRecordError(f"it is not a version {RECORD_VERSION} record of the site {site_id(site)!r}")
    unknown = set(record) - {"version", "site", PROVIDER_KEYS, *SITE_FIELDS}
    if unknown:
        raise SiteRecordError(f"it holds {', '.join(sorted(unknown))}, which a record does not have")
    fields = {name: record.get(name) for name in SITE_FIELDS}
    provider_keys = record.get(PROVIDER_KEYS, {})
    missing = [name for name in REQUIRED_FIELDS if not fields[name]]
    if missing:
        raise SiteRecordError(f"it does not name {', '.join(missing)}")
    if not matches(APPSYNC_ENDPOINT, fields["appsyncEndpoint"]):
        raise SiteRecordError("appsyncEndpoint is not an AppSync GraphQL URL")
    if not matches(S3_BUCKET, fields["siteBucket"]):
        raise SiteRecordError("siteBucket is not an S3 bucket name")
    if fields["openaiKeyParameter"] is not None and not matches(SSM_PARAMETER, fields["openaiKeyParameter"]):
        raise SiteRecordError("openaiKeyParameter is not an SSM parameter name")
    if not isinstance(provider_keys, dict) or not all(matches(SSM_PARAMETER, name) for name in provider_keys.values()):
        raise SiteRecordError(f"{PROVIDER_KEYS} does not name an SSM parameter for each provider")
    if fields["policyOwner"] is not None and (fields["tenantId"] is not None or fields["policyOwner"] != site_id(site)):
        raise SiteRecordError("policyOwner is only for a site with no tenant, and is the site itself")
    if fields["tenantId"] is not None:
        try:
            valid_tenant = isinstance(fields["tenantId"], str) and validate_tenant_id(fields["tenantId"]) == fields["tenantId"]
        except (TenantError, ValueError):
            valid_tenant = False
        if not valid_tenant:
            raise SiteRecordError("tenantId is not a publication tenant id")
    return {"version": RECORD_VERSION, "site": site_id(site), **fields, PROVIDER_KEYS: dict(provider_keys)}


def matches(pattern: re.Pattern, value: Any) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def parsed_record(site: str, text: Any) -> dict[str, Any]:
    try:
        document = json.loads(text)
    except (TypeError, ValueError) as invalid:
        raise SiteRecordError("it is not JSON") from invalid
    return checked_record(site, document)


def stored_text(parameters: Any, site: str) -> str | None:
    """What the site's parameter holds, or None when there is none. Any other failure to read it raises."""
    try:
        return parameters.get_parameter(Name=parameter_name(site))["Parameter"]["Value"]
    except Exception as error:
        code = ((getattr(error, "response", None) or {}).get("Error") or {}).get("Code")
        if code == "ParameterNotFound" or type(error).__name__ == "ParameterNotFound":
            return None
        raise


# --- the runner's side --------------------------------------------------------------------------------------------


def read_from_parameter_store(site: str) -> str | None:
    import boto3  # provided by the Lambda image

    return stored_text(boto3.client("ssm"), site)


class SiteRecordUnavailable(ValueError):
    """The sender cannot take the site's own values: the site has no record, or it cannot be read here. The message says what to do."""


class SiteRecords:
    """The records of the sites this container has served, each kept for a minute. A record that is missing, malformed or unreadable is never kept
    and never replaced by an older one."""

    def __init__(self, read: Callable[[str], str | None] = read_from_parameter_store, now: Callable[[], float] = time.time):
        self._read, self._now, self._kept = read, now, {}

    def fresh(self, site: str, *, required: bool = False) -> dict[str, Any] | None:
        """The site's record as stored now, or None when it has none and none is required yet. ``required`` is for a wake that never runs without one: a job's."""
        self._kept.pop(site, None)
        try:
            text = self._read(site)
        except Exception as unreadable:
            raise WakeSiteRejected(f"the record of the site {site!r} ({parameter_name(site)}) could not be read ({type(unreadable).__name__}); nothing was run", site) from unreadable
        if text is None:
            if not (SITE_RECORD_REQUIRED or required):
                return None
            raise WakeSiteRejected(f"the site {site!r} has no record at {parameter_name(site)}; its deploy writes it (papyrus procedures sync-schedules); nothing was run", site)
        try:
            record = parsed_record(site, text)
        except SiteRecordError as malformed:
            raise WakeSiteRejected(f"the record of the site {site!r} ({parameter_name(site)}) is refused: {malformed}; nothing was run", site) from malformed
        self._kept[site] = (self._now(), record)
        return record

    def request_at_its_site(self, request: dict, site: str, *, required: bool = False) -> dict:
        """The request with its site's endpoint, tenant, bucket and key parameter from the record of the site the queue names. A request that disagrees with a
        kept record is compared once more with the stored one, because a deploy may have changed it since. While no record is required, the request of a site
        without one is returned as it came, and the runner's log says so."""
        kept = self._kept.get(site)
        if kept and self._now() - kept[0] < SECONDS_A_RECORD_IS_KEPT and not disagreements(request, kept[1]):
            return placed(request, kept[1])
        record = self.fresh(site, required=required)
        if record is None:
            warn_of_a_missing_record(site)
            return request
        wrong = disagreements(request, record)
        if wrong:
            raise WakeSiteRejected(f"the message's {', '.join(wrong)} is not what the record of the site {site!r} says; nothing was run", site)
        return placed(request, record)

    def own_values_for(self, publication: dict[str, Any]) -> dict[str, Any]:
        """A router publication with the site's own endpoint, tenant, bucket and key parameter, for a sender that starts a wake from inside the site. The runner refuses a
        wake whose values differ from the site's record, and a router publication can lag behind its site, so a wake built from one would never start. A site whose record
        is missing or cannot be read here sends nothing: ``SiteRecordUnavailable`` says why, so the request fails there, with its reason, and not silently in the runner."""
        site = site_id(publication["publicationId"])
        try:
            record = self.fresh(site)
        except Exception as unreadable:
            raise SiteRecordUnavailable(f"The record of the site {site!r} ({parameter_name(site)}) cannot be read from here ({unreadable}), so no run was started.") from unreadable
        if record is None:
            raise SiteRecordUnavailable(f"The site {site!r} has no record at {parameter_name(site)}; its deploy writes it (papyrus procedures sync-schedules), so no run was started.")
        own = {name: record[name] for name in SITE_FIELDS if record.get(name)}
        return {**{name: value for name, value in publication.items() if name not in SITE_FIELDS}, **own}


def with_the_sites_own_values(publication: dict[str, Any]) -> dict[str, Any]:
    return RECORDS.own_values_for(publication)


def warn_of_a_missing_record(site: str) -> None:
    print(json.dumps({"level": "WARNING", "warning": MISSING_RECORD_WARNING, "site": site, "parameter": parameter_name(site),
                      "message": f"WARNING: the site {site!r} has no record at {parameter_name(site)}, so this wake runs with the endpoint, tenant, bucket and key parameter "
                                 "of its message. The site's deploy writes the record (papyrus procedures sync-schedules); a later release refuses a site without one."}))


def expected_fields(request: dict, record: dict) -> dict[str, Any]:
    fields = {name: record[name] for name in SITE_FIELDS}
    image_round = request.get("imageRound")
    if isinstance(image_round, dict) or MESSAGE_PROVIDER_KEY in request:
        provider = image_round.get("provider") if isinstance(image_round, dict) else None
        fields[MESSAGE_PROVIDER_KEY] = record[PROVIDER_KEYS].get(provider) if isinstance(provider, str) else None
    return fields


def disagreements(request: dict, record: dict) -> list[str]:
    return [name for name, expected in expected_fields(request, record).items() if request.get(name) is not None and request[name] != expected]


def placed(request: dict, record: dict) -> dict:
    expected = expected_fields(request, record)
    return {**{name: value for name, value in request.items() if name not in expected}, **{name: value for name, value in expected.items() if value is not None}}

    def own_values_for(self, publication: dict[str, Any]) -> dict[str, Any]:
        """A router publication with the site's own endpoint, tenant, bucket and key parameter, for a sender that starts a wake from inside the site. The runner refuses a
        wake whose values differ from the site's record, and a router publication can lag behind its site, so a wake built from one would never start. A site whose record
        is missing or cannot be read here sends nothing: ``SiteRecordUnavailable`` says why, so the request fails there, with its reason, and not silently in the runner."""
        site = site_id(publication["publicationId"])
        try:
            record = self.fresh(site)
        except Exception as unreadable:
            raise SiteRecordUnavailable(f"The record of the site {site!r} ({parameter_name(site)}) cannot be read from here ({unreadable}), so no run was started.") from unreadable
        if record is None:
            raise SiteRecordUnavailable(f"The site {site!r} has no record at {parameter_name(site)}; its deploy writes it (papyrus procedures sync-schedules), so no run was started.")
        own = {name: record[name] for name in SITE_FIELDS if record.get(name)}
        return {**{name: value for name, value in publication.items() if name not in SITE_FIELDS}, **own}


RECORDS = SiteRecords()


# --- the deploy's side --------------------------------------------------------------------------------------------


def backend_output(outputs: Any) -> dict[str, Any] | None:
    custom = outputs.get("custom") if isinstance(outputs, dict) else None
    found = custom.get(BACKEND_OUTPUT) if isinstance(custom, dict) else None
    return found if isinstance(found, dict) else None


def record_of_deploy(site: str, facts: Mapping[str, Any], *, output: Mapping[str, Any] | None = None, publications: Iterable[Mapping[str, Any]] = ()) -> tuple[dict[str, Any], list[str]]:
    """The record this deploy writes, and a warning for each router publication of the site whose wakes the runner would refuse.

    What the deploy names wins (`facts`, then the backend's own output). A tenant or a model key it does not name is the one the site's router publications name.
    A backend or a router publication that is another site's stops the step, so running it with the wrong --brand cannot aim one site's queue at another."""
    output = output or {}
    if output.get("site") is not None and site_id(output["site"]) != site_id(site):
        raise SiteRecordError(f"The backend here is the site {output['site']!r}, not {site_id(site)!r}, so the record of {site_id(site)!r} was not written.")
    named = [publication for publication in publications if publication]
    elsewhere = [publication for publication in named if publication.get("appsyncEndpoint") and publication["appsyncEndpoint"] != facts.get("appsyncEndpoint")]
    if elsewhere:
        raise SiteRecordError(f"The router publication of {site_id(site)!r} delivers to another endpoint than the backend here, so the site's record was not written.")

    def first(name: str, *values: Any) -> Any:
        return next((value for value in (*values, *(publication.get(name) for publication in named)) if value), None)

    record = {"version": RECORD_VERSION, "site": site_id(site), "appsyncEndpoint": facts.get("appsyncEndpoint"), "siteBucket": facts.get("siteBucket"),
              "tenantId": first("tenantId", facts.get("tenantId")),
              "policyOwner": None,
              "openaiKeyParameter": first("openaiKeyParameter", output.get("openaiKeyParameter"), facts.get("openaiKeyParameter")),
              PROVIDER_KEYS: dict(output.get(PROVIDER_KEYS) or facts.get(PROVIDER_KEYS) or {})}
    record["policyOwner"] = None if record["tenantId"] else site_id(site)
    try:
        record = checked_record(site, record)
    except SiteRecordError as problem:
        raise SiteRecordError(f"The record of the site {site_id(site)!r} cannot be written: {problem}.") from problem
    differing = sorted({name for publication in named for name in disagreements(dict(publication), record) if name in SITE_FIELDS})
    warnings = [f"A router publication of this site names another {name} than the site's record, so the runner refuses its wakes: "
                "change it with papyrus monitors update <monitor> --routing." for name in differing]
    return record, warnings


def write_record(parameters: Any, record: dict[str, Any], *, apply: bool, knows_the_backend: bool) -> dict[str, Any]:
    """Make the stored record this one: an equal one is not written again. Without the backend's own output (`knows_the_backend` False), a write that would take
    a tenant or key away is refused, because the command may only not know it."""
    site = record["site"]
    text = stored_text(parameters, site)
    try:
        stored = None if text is None else parsed_record(site, text)
    except SiteRecordError:
        stored = {}
    result = {"parameter": parameter_name(site), "action": "created" if stored is None else "updated", "changed": []}
    if stored == record:
        return {**result, "action": "unchanged"}
    if stored:
        result["changed"] = [name for name in record if stored[name] != record[name]]
        erased = [name for name in result["changed"] if stored[name] and not record[name]]
        if erased and not knows_the_backend:
            raise SiteRecordError(f"Nothing was written: this would take {', '.join(erased)} out of the record of the site {site!r}. Run it where the deploy's amplify_outputs.json is (the site's build does).")
    if apply:
        parameters.put_parameter(Name=parameter_name(site), Value=json.dumps(record, sort_keys=True), Type="String", Overwrite=True,
                                 Description="Where this site is, for the shared procedure runner. Written by the site's deploy.")
    return result


# --- an operator command's side -----------------------------------------------------------------------------------


def records_of_every_site(parameters: Any) -> list[dict[str, Any]]:
    """Every well-formed record under /papyrus/sites/ in this account; one that is not well formed is not a record of any site and is left out."""
    found: list[dict[str, Any]] = []
    token = None
    while True:
        page = parameters.get_parameters_by_path(Path="/papyrus/sites/", Recursive=True, **({"NextToken": token} if token else {}))
        for entry in page.get("Parameters", []):
            name = entry.get("Name", "")
            site = name[len("/papyrus/sites/"):-len("/runtime")] if name.startswith("/papyrus/sites/") and name.endswith("/runtime") else None
            if site:
                try:
                    found.append(parsed_record(site, entry.get("Value")))
                except SiteRecordError:
                    continue
        token = page.get("NextToken")
        if not token:
            return found


def owner_in_the_record_of_the_endpoint(endpoint: str | None, *, read_record: Callable[[str], dict[str, Any] | None] | None = None) -> str | None:
    """The ``policyOwner`` of the site whose record names this endpoint, or None when no record does or the record names none (the site has a tenant)."""
    if not endpoint:
        return None
    if read_record is None:
        import boto3

        found = [record for record in records_of_every_site(boto3.client("ssm")) if record["appsyncEndpoint"] == endpoint]
    else:
        record = read_record(endpoint)
        found = [record] if record else []
    return found[0]["policyOwner"] if len(found) == 1 else None
