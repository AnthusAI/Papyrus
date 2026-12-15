"""`stories procedure show` on a tenant's backend reads the stored checklist, as on a dedicated one (it once returned nothing and showed the records' guess)."""

from papyrus_content import story_checklist as checklist
from papyrus_content.command_runner import StaffReads
from papyrus_content.story_reporting import create_story
from procedures.newsroom.tests.fake_client import FakeAuthoringClient


def test_a_tenant_client_gets_the_stored_checklist():
    client = FakeAuthoringClient()
    client.tenant_id = "machines-on-machines"
    item = create_story(client, title="A Story", section_key=None, actor="AI")
    lineage = item["lineageId"]
    checklist.set_step(client, lineage, "research", "skipped", actor={"kind": "person", "label": "Ryan"}, reason="Written from a brief.")
    stored = {row["stepKey"]: row["state"] for row in StaffReads(client=client)._story_checklist(lineage)}
    assert stored["research"] == "skipped" and stored["review_social"] == "open"
