"""``image_story_save`` in the image function: the refusals it makes before and after the uploads are checked, and what it writes (PPY-beea64). The command-line path and
the transaction are in features_backend/stories/story-version-images.feature."""
from __future__ import annotations

import json

import pytest

from .generation_fakes import FakePlacer
from .handlers import Caller, ImageOperationError
from .picture_checks import Inspected
from .profile_fakes import FakeBackend
from .story_save import StorySaveService
from .uploads import Slot, Stored

ME = Caller(kind="person", subject="Edie Editor", through="cli")


class Uploads:
    """The completed uploads: each id names a picture of a given size. ``deleted`` lists what the service gave back."""

    def __init__(self, shapes: dict[str, tuple[int, int]]):
        self.shapes, self.completed, self.deleted = shapes, [], []

    def _complete(self, target, upload, field):
        width, height = self.shapes[upload]
        slot = Slot(upload.rjust(64, "0")[-64:], "image/png", 1000, f"{upload}.png")
        self.completed.append(upload)
        return Stored(f"newsroom/{upload}", slot, Inspected("image/png", width, height)), b"\x89PNG" + upload.encode()

    def _delete(self, path, slot):
        self.deleted.append(path)


class Versions:
    def __init__(self):
        self.saved = []

    def save(self, *, lineage, expected_current_version_id, front_matter_yaml, body_markus, actor, reason, added_rows, stage=None, measurements=None):
        self.saved.append({"body": body_markus, "front": front_matter_yaml, "actor": actor, "stage": stage, "rows": added_rows(f"{lineage}-v2"), "measurements": measurements})
        return {"versionId": f"{lineage}-v2", "versionNumber": 2, "stage": stage}


def service(shapes):
    backend = FakeBackend("ours")
    story = backend.add_story("story-1")
    story.update(metadata=json.dumps({"frontMatterYaml": "title: Budget\n"}), language="en")
    uploads, placer, versions = Uploads(shapes), FakePlacer(), Versions()
    return StorySaveService(backend, uploads, placer, versions, now=lambda: "2026-12-11T18:00:00Z"), uploads, placer, versions, story


def arguments(story, body, pictures, **extra):
    return {"target": {"kind": "story", "lineageId": "story-1"}, "expectedCurrentVersionId": story["id"], "body": body, "reason": "Add the chart", "pictures": pictures, **extra}


def test_upload_ids_become_the_stored_paths_and_each_picture_gets_its_row():
    save, uploads, placer, versions, story = service({"picture-upload-chart": (800, 400), "picture-upload-chartdark": (800, 400)})
    body = '::image{src="picture-upload-chart" srcDark="picture-upload-chartdark" alt="A chart" credit="Data: the council"}\n'
    pictures = [{"upload": "picture-upload-chart", "darkUpload": "picture-upload-chartdark", "figure": {"embeddedText": False, "textLabels": 0}}]
    answer = save.save(arguments(story, body, pictures, stage="copywriting"), ME).result
    saved = versions.saved[0]
    assert saved["body"] == '::image{src="assets/4f099da1/picture-upload-chart.png" srcDark="assets/4f099da1/picture-upload-chartdark.png" alt="A chart" credit="Data: the council"}\n'
    assert saved["actor"] == "Edie Editor via cli" and saved["stage"] == "copywriting" and saved["front"] == "title: Budget\n" and saved["measurements"]
    assert sorted(placer.objects) == ["media/assets/4f099da1/picture-upload-chart.png", "media/assets/4f099da1/picture-upload-chartdark.png"]
    light, dark = (json.loads(row["metadata"]) for row in saved["rows"])
    assert (light["pictureRole"], dark["pictureRole"]) == ("light", "dark") and light["figure"] == {"embeddedText": False, "textLabels": 0} and "figure" not in dark
    assert (light["origin"], light["addedBy"], light["through"], light["originalFilename"], light["credit"]) == ("upload", "Edie Editor", "cli", "picture-upload-chart.png", "Data: the council")
    assert answer["pictures"] == [{"filename": "picture-upload-chart.png", "role": "light", "srcPath": "assets/4f099da1/picture-upload-chart.png", "outcome": "stored"},
                                  {"filename": "picture-upload-chartdark.png", "role": "dark", "srcPath": "assets/4f099da1/picture-upload-chartdark.png", "outcome": "stored"}]


def test_an_upload_the_text_does_not_name_is_refused_before_anything_is_completed():
    save, uploads, placer, versions, story = service({"chart": (800, 400)})
    with pytest.raises(ImageOperationError) as refused:
        save.save(arguments(story, "No picture here.\n", [{"upload": "chart"}]), ME)
    assert refused.value.code == "invalid_input" and "not named" in refused.value.message
    assert uploads.completed == [] and placer.objects == {} and versions.saved == []


def test_a_stale_version_is_refused_before_anything_is_completed():
    save, uploads, placer, versions, story = service({"chart": (800, 400)})
    with pytest.raises(ImageOperationError) as refused:
        save.save({**arguments(story, "chart\n", [{"upload": "chart"}]), "expectedCurrentVersionId": "story-1-v0"}, ME)
    assert refused.value.code == "stale_version" and uploads.completed == [] and versions.saved == []


def test_a_dark_twin_of_another_shape_refuses_the_whole_save_and_gives_back_what_was_completed():
    save, uploads, placer, versions, story = service({"chart": (800, 400), "other": (800, 400), "otherdark": (800, 600)})
    body = "chart\n\nother otherdark\n"
    with pytest.raises(ImageOperationError) as refused:
        save.save(arguments(story, body, [{"upload": "chart"}, {"upload": "other", "darkUpload": "otherdark"}]), ME)
    assert refused.value.code == "invalid_input" and refused.value.details["path"] == "pictures[1].darkUpload"
    assert sorted(uploads.deleted) == ["newsroom/chart", "newsroom/other", "newsroom/otherdark"]
    assert placer.objects == {} and versions.saved == []


def test_the_same_content_keeps_its_path_and_other_content_is_numbered():
    save, uploads, placer, versions, story = service({"chart": (800, 400)})
    placer.objects["media/assets/4f099da1/chart.png"] = (b"other", "image/png", "f" * 64)
    answer = save.save(arguments(story, "chart\n", [{"upload": "chart"}]), ME).result
    assert answer["pictures"][0]["srcPath"] == "assets/4f099da1/chart-2.png" and placer.objects["media/assets/4f099da1/chart.png"][2] == "f" * 64
    again, *_ = service({"chart": (800, 400)})
    again.placer = placer
    assert again.save(arguments(story, "chart\n", [{"upload": "chart"}]), ME).result["pictures"][0]["outcome"] == "kept"


def test_an_agent_saves_as_ai():
    save, *_, versions, story = service({"chart": (800, 400)})
    save.save(arguments(story, "chart\n", [{"upload": "chart"}]), Caller(kind="agent", subject="Edie Editor", through="cli"))
    assert versions.saved[0]["actor"] == "AI"

