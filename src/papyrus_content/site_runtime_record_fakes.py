"""The site records of tests: a parameter store in memory, and the runner's reader over it. No network."""
from __future__ import annotations

import json

from .site_runtime_record import PROVIDER_KEYS, RECORD_VERSION, SiteRecords, parameter_name, stored_text


class ParameterNotFound(Exception):
    response = {"Error": {"Code": "ParameterNotFound"}}


class ParameterStore:
    def __init__(self, values=None):
        self.values, self.reads, self.writes = dict(values or {}), [], []

    def get_parameter(self, Name, WithDecryption=False):  # noqa: N803
        self.reads.append(Name)
        if Name not in self.values:
            raise ParameterNotFound(Name)
        return {"Parameter": {"Value": self.values[Name]}}

    def put_parameter(self, Name, Value, Type, Overwrite, Description):  # noqa: N803
        assert Type == "String" and Overwrite is True
        self.writes.append(Name)
        self.values[Name] = Value

    def hold(self, record):
        self.values[parameter_name(record["site"])] = json.dumps(record)


def site_record(site, **fields):
    return {"version": RECORD_VERSION, "site": site, "appsyncEndpoint": "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql", "tenantId": site, "policyOwner": None, "siteBucket": f"{site}-bucket",
            "openaiKeyParameter": "/amplify/shared/app/OPENAI_API_KEY", PROVIDER_KEYS: {"openai": "/amplify/shared/app/OPENAI_API_KEY"}, **fields}


def records_of(*records, now=lambda: 0.0):
    store = ParameterStore()
    for record in records:
        store.hold(record)
    return SiteRecords(read=lambda site: stored_text(store, site), now=now)


class SitesThatAgreeWithTheirPublications:
    """Stands in for the runner's records in a test that starts a wake without caring about the site's record: every site's own values are its publication's."""

    def own_values_for(self, publication):
        return publication
