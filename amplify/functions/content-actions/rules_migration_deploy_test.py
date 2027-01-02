"""A failed move of the announcement rules is said in words, names the site, and does not take the post-deploy render down (src/papyrus_content/announcements/rules_migration.py)."""
from __future__ import annotations

import importlib.util
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HANDLER = Path(__file__).with_name("handler.py")


def load():
    specification = importlib.util.spec_from_file_location("content_actions_handler_rules_test", HANDLER)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class BrokenClient:
    def graphql(self, query, variables):
        return {"getAnnouncementSettings": {"id": "settings", "settings": "this is not json"}}


class Store:
    def __init__(self):
        self.objects = {}

    def get(self, key):
        return self.objects.get(key)

    def put(self, key, body):
        self.objects[key] = body


def test_the_render_goes_on_and_the_line_names_the_site_and_the_reason(monkeypatch):
    monkeypatch.setenv("SITE_ID", "mom")
    handler = load()
    store, report = Store(), mock.Mock(ok=True)
    report.render.unpurged = []
    report.to_dict.return_value = {}
    context = mock.Mock(writer=store)
    out = io.StringIO()
    with redirect_stdout(out), mock.patch.object(handler, "ensure_publication_from_environment"), mock.patch.object(handler, "ensure_item_languages", return_value={}), \
            mock.patch.object(handler, "ensure_item_decks", return_value={}), mock.patch.object(handler, "ensure_localize_flags_closed", return_value={}), \
            mock.patch.object(handler, "ensure_default_editorial_policies"), mock.patch.object(handler, "projection_context", return_value=context), \
            mock.patch.object(handler, "drift_metric_line", return_value=""), mock.patch.object(handler, "schedule_item_pages"), \
            mock.patch.object(handler, "ensure_retired_settings_removed", return_value={}), mock.patch.object(handler, "ensure_retired_list_fields_removed", return_value={}), \
            mock.patch.object(handler, "current_tenant_context", return_value=mock.Mock(tenant_id="mom")), mock.patch.object(handler, "publish_jobs_from_environment"), \
            mock.patch.object(handler, "deploy_render_shell", return_value=report) as render:
        handler.run_deploy_render_task(BrokenClient())
    lines = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith("{")]
    failure = next(line for line in lines if "announcementRulesError" in line)
    assert failure["site"] == "mom" and "mom" in failure["announcementRulesError"] and "not JSON" in failure["announcementRulesError"]
    assert render.called and store.objects == {}
