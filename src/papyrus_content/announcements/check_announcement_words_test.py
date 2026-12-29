from __future__ import annotations

import pytest

from papyrus_content import editorial_checks
from papyrus_content.editorial_checks import Services, handle

from .copy_edit_gate import CopyEdit

FLAGGED_WORDS = "It never lies."


class StoreWithRules:
    def __init__(self, scopes):
        self.scopes = scopes
        self._tenant_id = "alpha"

    def list_policies(self):
        return [{"scope": scope, "enabled": True} for scope in self.scopes]


def services_over(scopes, monkeypatch):
    def check(arguments, services, prepared=None):
        return {"findings": [{"status": "violation", "message": "Do not close on a saying.", "excerpt": ""}]} if FLAGGED_WORDS in arguments["body"] else {"findings": []}

    monkeypatch.setattr(editorial_checks, "check_editorial", check)
    monkeypatch.setattr(CopyEdit, "_pack_and_context", lambda self, section, language: ({}, {"language": "en"}, {}))
    return Services(store=StoreWithRules(scopes))


def test_words_that_break_a_rule_come_back_as_problems_and_nothing_is_sent(monkeypatch):
    result = handle("checkAnnouncementWords", {"body": FLAGGED_WORDS}, services_over(["announcements"], monkeypatch))
    assert result["clean"] is False and result["problems"] == ["Do not close on a saying."] and result["rulesApplied"] == 1 and result["posts"] == 1


def test_clean_words_come_back_clean_and_each_post_of_a_thread_is_counted(monkeypatch):
    result = handle("checkAnnouncementWords", {"body": "One claim.\n\n---\n\nThe next claim."}, services_over(["announcements"], monkeypatch))
    assert result == {"posts": 2, "rulesApplied": 1, "problems": [], "clean": True}


def test_a_site_with_no_announcement_rules_says_to_add_them(monkeypatch):
    with pytest.raises(ValueError, match="no announcement rules were found for alpha"):
        handle("checkAnnouncementWords", {"body": "Words."}, services_over(["publication"], monkeypatch))
