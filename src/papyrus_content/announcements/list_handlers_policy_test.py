from __future__ import annotations

from types import SimpleNamespace

import pytest

from papyrus_content.images.handlers import Caller, ImageOperationError
from papyrus_content.announcements import list_handlers, rules

CALLER = Caller(kind="agent", subject="a")


class SiteWithATenant:
    def __init__(self, tenant_id):
        self.tenant_id = tenant_id

    def list_by_index(self, index, key, **options):
        return []

    def iterate_newest_first(self, index, key, page_size=None):
        return iter(())


class RecordingPolicyStore:
    def __init__(self):
        self.tenants_read = []

    def read(self, tenant):
        self.tenants_read.append(tenant)
        return SimpleNamespace()


def settings_reader():
    return SimpleNamespace(read=lambda: {}, status=lambda: {})


def handlers_for(site, store):
    return list_handlers.signed_in_handlers(client_factory=lambda: site, policy_factory=lambda client: store, functions=settings_reader())


def test_the_missed_list_reads_the_policy_of_the_site_the_caller_signed_in_to(monkeypatch):
    monkeypatch.setattr(rules, "view", lambda *arguments: SimpleNamespace())
    monkeypatch.setattr(list_handlers, "hosted_publication", lambda client: {"key": "machines-on-machines"})
    store = RecordingPolicyStore()

    answer = handlers_for(SiteWithATenant("machines-on-machines"), store)["announcements_missed"]({}, CALLER)

    assert store.tenants_read == ["machines-on-machines"]
    assert answer.result["missed"] == []


def test_the_missed_list_says_plainly_that_a_site_with_no_tenant_has_no_policy_to_read():
    with pytest.raises(ImageOperationError, match="tenant is not known"):
        handlers_for(SiteWithATenant(None), RecordingPolicyStore())["announcements_missed"]({}, CALLER)


def test_every_announcement_question_that_reads_the_policy_is_given_the_sites_policy_store():
    assert set(list_handlers.READS_THE_SITES_POLICY) == {"announcements_explain", "announcements_missed"}
