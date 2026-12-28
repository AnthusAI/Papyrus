"""A Story given by its web address or public id, in every command that takes a Story (PPY-1db4fe9c). The Gherkin scenarios are
features_backend/stories/story-by-address.feature."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "procedures" / "newsroom" / "tests"))
from fake_client import FakeAuthoringClient  # noqa: E402

from . import story_reference as reference  # noqa: E402
from .command_registry import REGISTRY, STAFF  # noqa: E402
from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, run_command  # noqa: E402
from .public_id_claims import claim_public_id  # noqa: E402
from .story_public_id import computed_public_id  # noqa: E402

PRINCIPAL = Principal("staff", "someone", is_agent=True)
LINEAGE = "content-item-the-sound-1a2b3c4d"
ID = computed_public_id(LINEAGE)
OTHER = "content-item-other-story-9f8e7d6c"
OTHER_ID = computed_public_id(OTHER)
HOST = "machines.example"


class Recorder(StaffReads):
    """A staff whose handlers record the arguments they are handed, so a test sees what the one reader of a Story argument passed on."""

    def __init__(self, client):
        super().__init__(client=client)
        self.calls = []
        self.site_hosts = frozenset({HOST})
        self.through = "mcp"


def _handler(name):
    def record(self, principal, *operation, **arguments):
        self.calls.append((name, operation[1] if operation else arguments))
        return {"handled": name}
    return record


for _command in REGISTRY:
    if _command.audience == STAFF:
        setattr(Recorder, _command.handler, _handler(_command.handler))


def site(tenant=None):
    client = FakeAuthoringClient()
    client.tenant_id = tenant
    items = [{"id": "v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "type": "article", "slug": "the-sound", "language": "en", "languageGroupId": LINEAGE},
             {"id": "v1-es", "lineageId": f"{LINEAGE}--es-419", "versionNumber": 1, "versionState": "current", "type": "article", "slug": "el-sonido", "language": "es-419",
              "languageGroupId": LINEAGE},
             {"id": "o1", "lineageId": OTHER, "versionNumber": 1, "versionState": "current", "type": "article", "slug": "other", "language": "en", "languageGroupId": OTHER}]
    for row in items:
        client.tables.setdefault("Item", {})[row["id"]] = row
    for lineage in (LINEAGE, f"{LINEAGE}--es-419", OTHER):
        client.tables.setdefault("PublishedItem", {})[f"published-{lineage}"] = {"id": f"published-{lineage}", "itemLineageId": lineage, "languageGroupId": lineage.split("--")[0],
                                                                              "type": "article", "slug": "x"}
    claim_public_id(client, ID, LINEAGE, lineage_id=LINEAGE)
    claim_public_id(client, OTHER_ID, OTHER, lineage_id=OTHER)
    client.calls.clear()
    return client


def run(staff, words="stories show", **arguments):
    result = run_command(PRINCIPAL, words, arguments, staff=staff)
    return result, staff.calls[-1][1]


@pytest.mark.parametrize("given, kind, public_id, slug, language, version", [
    (ID, reference.PUBLIC_ID, ID, None, None, None),
    (f"https://{HOST}/articles/{ID}/", reference.PUBLIC_ADDRESS, ID, None, None, None),
    (f"https://{HOST}/articles/{ID}/the-sound/", reference.PUBLIC_ADDRESS, ID, "the-sound", None, None),
    (f"https://{HOST}/articles/{ID}/the-sound/index.html?utm=1#top", reference.PUBLIC_ADDRESS, ID, "the-sound", None, None),
    (f"https://www.{HOST}/articles/{ID}/the-sound.md", reference.PUBLIC_ADDRESS, ID, "the-sound", None, None),
    (f"/articles/{ID}", reference.PUBLIC_ADDRESS, ID, None, None, None),
    (f"{HOST}/articles/{ID}/", reference.PUBLIC_ADDRESS, ID, None, None, None),
    (f"https://{HOST}/es/articulos/{ID}/el-sonido/", reference.PUBLIC_ADDRESS, ID, "el-sonido", None, None),
    (f"https://{HOST}/stories/{ID}", reference.CONSOLE_ADDRESS, ID, None, None, None),
    (f"https://newsroom.{HOST}/newsroom/stories/{ID}/es-419", reference.CONSOLE_ADDRESS, ID, None, "es-419", None),
    (f"https://newsroom.{HOST}/newsroom/stories/{ID}/versions/3", reference.CONSOLE_ADDRESS, ID, None, None, 3),
    (f"https://newsroom.{HOST}/newsroom/stories/{ID}/es-419/versions/2", reference.CONSOLE_ADDRESS, ID, None, "es-419", 2),
    (f"https://{HOST}/articles/the-sound/", reference.SLUG_ADDRESS, None, "the-sound", None, None),
    (f"/articles/the-sound", reference.SLUG_ADDRESS, None, "the-sound", None, None),
])
def test_every_form_of_a_story_argument_is_read(given, kind, public_id, slug, language, version):
    found = reference.parse_story_reference(given)
    assert (found.kind, found.public_id, found.slug, found.language, found.version) == (kind, public_id, slug, language, version)


@pytest.mark.parametrize("given", [LINEAGE, "the-sound", "story-1", "content-item-x--es-419", "DEADBEEF", "deadbee", "deadbeef0", "", "   ", 5, None])
def test_a_lineage_id_a_slug_or_anything_else_is_not_an_address(given):
    assert reference.parse_story_reference(given) is None


def test_an_address_with_no_path_names_no_story():
    with pytest.raises(reference.StoryReferenceError, match="names no Story"):
        reference.parse_story_reference("https://machines.example/")


def test_an_exact_lineage_id_is_passed_on_untouched_with_no_read():
    client, staff = site(), None
    staff = Recorder(client)
    result, arguments = run(staff, lineageId=LINEAGE)
    assert arguments == {"lineageId": LINEAGE} and "resolvedFrom" not in result and client.calls == []


def test_a_reference_id_is_never_read_as_a_story_address():
    client = site()
    staff = Recorder(client)
    _, arguments = run(staff, "references show", lineageId=ID)
    assert arguments == {"lineageId": ID} and client.calls == []


def test_a_public_id_opens_the_story_with_one_claim_read():
    client = site()
    staff = Recorder(client)
    result, arguments = run(staff, lineageId=ID)
    assert arguments == {"lineageId": LINEAGE}
    assert client.calls == [("get", "PublicIdClaim", ID)]
    assert result["resolvedFrom"] == [{"given": ID, "form": reference.PUBLIC_ID, "lineageId": LINEAGE, "publicId": ID}]


@pytest.mark.parametrize("path", [f"/articles/{ID}/", f"/articles/{ID}/any-slug-at-all/", f"/articles/{ID}/the-sound/index.html?x=1", f"/stories/{ID}"])
def test_a_public_or_console_address_opens_the_story_whatever_the_slug(path):
    staff = Recorder(site())
    for given in (f"https://{HOST}{path}", path, f"https://newsroom.{HOST}{path}"):
        assert run(staff, lineageId=given)[1] == {"lineageId": LINEAGE}


def test_a_language_address_opens_that_translation():
    client = site()
    staff = Recorder(client)
    result, arguments = run(staff, lineageId=f"https://{HOST}/es-419/articulos/{ID}/el-sonido/")
    assert arguments == {"lineageId": f"{LINEAGE}--es-419"} and result["resolvedFrom"][0]["language"] == "es-419"
    assert [call[:2] for call in client.calls] == [("get", "PublicIdClaim"), ("list_by_index", "itemsByLanguageGroup")]
    assert run(staff, lineageId=f"https://newsroom.{HOST}/newsroom/stories/{ID}/es-419")[1] == {"lineageId": f"{LINEAGE}--es-419"}


def test_a_language_the_story_does_not_have_is_refused_and_never_swapped_for_the_original():
    staff = Recorder(site())
    with pytest.raises(NotFound, match=r"no fr edition \(it has: en, es-419\)"):
        run(staff, lineageId=f"https://{HOST}/fr/articles/{ID}/")


def test_a_console_address_with_a_version_fills_the_version_of_a_command_that_has_one():
    staff = Recorder(site())
    assert run(staff, lineageId=f"https://newsroom.{HOST}/newsroom/stories/{ID}/versions/3")[1] == {"lineageId": LINEAGE, "version": 3}
    assert run(staff, lineageId=f"https://newsroom.{HOST}/newsroom/stories/{ID}/versions/3", version=2)[1] == {"lineageId": LINEAGE, "version": 2}
    assert run(staff, "stories update", lineageId=ID, expectedCurrentVersionId="v1", expectedRevision="[]")[1]["lineageId"] == LINEAGE


def test_a_pre_switch_slug_address_of_a_published_story_opens_it_by_the_slug_index():
    client = site()
    staff = Recorder(client)
    result, arguments = run(staff, lineageId=f"https://{HOST}/articles/the-sound/")
    assert arguments == {"lineageId": LINEAGE} and result["resolvedFrom"][0]["publicId"] == ID
    assert {call[:2] for call in client.calls} <= {("list_by_index", "itemBySlug"), ("get", "PublishedItem")}


def test_a_slug_nobody_published_says_what_was_tried():
    client = site()
    del client.tables["PublishedItem"][f"published-{OTHER}"]
    staff = Recorder(client)
    with pytest.raises(NotFound, match="No published Story has the slug 'other'.*slug index.*published row"):
        run(staff, lineageId=f"https://{HOST}/articles/other/")
    with pytest.raises(NotFound, match="No published Story has the slug 'nothing'"):
        run(staff, lineageId="/articles/nothing/")


def test_a_slug_two_published_stories_share_is_refused_naming_both_public_ids():
    client = site()
    client.tables["Item"]["o1"]["slug"] = "the-sound"
    staff = Recorder(client)
    with pytest.raises(InvalidArgument, match="ambiguous: 2 published Stories") as refused:
        run(staff, lineageId="/articles/the-sound/")
    assert ID in str(refused.value) and OTHER_ID in str(refused.value)


def test_an_unknown_public_id_says_what_was_tried_and_names_the_backfill():
    staff = Recorder(site())
    with pytest.raises(NotFound) as refused:
        run(staff, lineageId="00000000")
    text = str(refused.value)
    assert "No Story has the public id 00000000" in text and "claim of that public id" in text and "backfill-public-id-claims" in text and "Say so rather than running it" in text


def test_an_address_on_another_sites_host_is_refused_naming_that_site(monkeypatch):
    staff = Recorder(site())
    monkeypatch.setattr(reference, "other_site_hosts", lambda _staff: {"shipped.example": "shipped.example", "newsroom.shipped.example": "shipped.example"})
    with pytest.raises(InvalidArgument, match=r"address on shipped.example, which is the site shipped.example, not this one \(machines.example\)"):
        run(staff, lineageId=f"https://shipped.example/articles/{ID}/the-sound/")
    with pytest.raises(InvalidArgument, match=r"address on newsroom.shipped.example, which is the site shipped.example"):
        run(staff, lineageId=f"https://newsroom.shipped.example/newsroom/stories/{ID}")


def test_an_address_on_a_host_nobody_knows_is_refused_as_not_this_site():
    staff = Recorder(site())
    with pytest.raises(InvalidArgument, match=r"address on elsewhere.example, which is not this site \(machines.example\)"):
        run(staff, lineageId=f"https://elsewhere.example/articles/{ID}/")


def test_this_sites_own_newsroom_and_www_hosts_are_accepted():
    staff = Recorder(site())
    for host in (HOST, f"www.{HOST}", f"newsroom.{HOST}"):
        assert run(staff, lineageId=f"https://{host}/articles/{ID}/")[1] == {"lineageId": LINEAGE}


def test_a_hosted_server_names_its_own_host_from_its_environment(monkeypatch):
    staff = Recorder(site())
    staff.site_hosts = frozenset()
    monkeypatch.setenv("PAPYRUS_SITE_HOST", HOST)
    assert run(staff, lineageId=f"https://{HOST}/articles/{ID}/")[1] == {"lineageId": LINEAGE}
    with pytest.raises(InvalidArgument, match="not this site"):
        run(staff, lineageId=f"https://elsewhere.example/articles/{ID}/")


def test_a_tenant_resolves_only_its_own_claims():
    client = site(tenant="acme")
    client.tables["PublicIdClaim"].clear()
    claim_public_id(client, ID, LINEAGE, lineage_id=LINEAGE)   # stored as acme#<id>
    assert list(client.tables["PublicIdClaim"]) == [f"acme#{ID}"]
    staff = Recorder(client)
    assert run(staff, lineageId=ID)[1] == {"lineageId": LINEAGE}
    client.tables["PublicIdClaim"] = {OTHER_ID: {"id": OTHER_ID, "publicId": OTHER_ID, "languageGroupId": OTHER, "itemLineageId": OTHER}}   # a dedicated site's claim, no tenant
    with pytest.raises(NotFound):
        run(staff, lineageId=OTHER_ID)
    client.tables["PublicIdClaim"] = {f"acme#{OTHER_ID}": {"id": f"acme#{OTHER_ID}", "publicId": OTHER_ID, "languageGroupId": OTHER, "itemLineageId": OTHER, "tenantId": "rival"}}
    with pytest.raises(NotFound):
        run(staff, lineageId=OTHER_ID)


def test_the_second_story_of_a_related_link_is_read_the_same_way():
    staff = Recorder(site())
    _, arguments = run(staff, "stories related link", lineageId=ID, to=f"https://{HOST}/articles/{OTHER_ID}/other/")
    assert arguments == {"lineageId": LINEAGE, "to": OTHER}
    _, arguments = run(staff, "stories related unlink", lineageId=f"/articles/{ID}/", to=OTHER_ID)
    assert arguments == {"lineageId": LINEAGE, "to": OTHER}


def test_a_scheduled_list_time_bound_named_to_is_not_read_as_a_story():
    staff = Recorder(site())
    _, arguments = run(staff, "stories scheduled list", to=OTHER_ID)
    assert arguments == {"to": OTHER_ID}


def test_every_command_that_takes_a_story_is_covered():
    """Every staff command with a Story argument reads it through the one reader: the arguments it names are the ones listed here, and a command that takes a
    Story under a name this test does not know fails it, so a new command cannot be added without the forms."""
    from .command_registry import BY_PATH

    named = {}
    for verb in BY_PATH.values():
        if not verb.route:
            continue
        properties = verb.command.schema_for(True)["properties"]
        names = reference.story_argument_names(verb.words, properties)
        if names:
            named[verb.words] = names
    assert named["stories show"] == ["lineageId"] and named["stories related link"] == ["lineageId", "to"]
    assert named["assignments create"] == ["story"] and named["assignments list"] == ["storyLineageId"] and named["announcements preview"] == ["story"]
    assert "references show" not in named and "stories scheduled list" in named and named["stories scheduled list"] == ["storyLineageId"]
    # no other argument of any command is named like a Story without being read as one
    for verb in BY_PATH.values():
        if verb.route:
            properties = verb.command.schema_for(True)["properties"]
            looks_like_story = {name for name in properties if name.lower() in ("story", "storylineageid", "storyid")}
            assert looks_like_story <= set(reference.story_argument_names(verb.words, properties)), verb.words


def test_search_given_an_address_or_public_id_returns_that_story_and_a_stray_word_still_searches(monkeypatch):
    client = site()
    staff = StaffReads(client)
    staff.site_hosts = frozenset({HOST})
    row = {"id": "v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "type": "article", "slug": "the-sound", "title": "The sound", "stage": "published",
           "status": "published", "language": "en", "languageGroupId": LINEAGE}
    monkeypatch.setattr(StaffReads, "_story_versions", lambda self, lineage, **_: [row] if lineage == LINEAGE else [])
    for words in (ID, f"https://{HOST}/articles/{ID}/the-sound/"):
        found = staff.story_search(PRINCIPAL, query=words)
        assert [story["lineageId"] for story in found["stories"]] == [LINEAGE] and found["stories"][0]["publicId"] == ID and found["resolvedFrom"][0]["lineageId"] == LINEAGE
    with pytest.raises(NotFound):
        staff.story_search(PRINCIPAL, query=f"https://{HOST}/articles/00000000/")
    with pytest.raises(InvalidArgument, match="not this site"):
        staff.story_search(PRINCIPAL, query=f"https://elsewhere.example/articles/{ID}/")
    assert staff._story_named_by_address(PRINCIPAL, "00000000") is None   # eight hex characters no Story has: an ordinary search word
    assert staff._story_named_by_address(PRINCIPAL, "school board") is None


def _site_whose_claim_names_the_translation():
    client = site()
    client.tables["PublicIdClaim"].clear()
    claim_public_id(client, ID, LINEAGE, lineage_id=f"{LINEAGE}--es-419")
    client.calls.clear()
    return client


def test_a_public_id_whose_claim_names_a_translation_still_opens_the_original_with_one_claim_read():
    client = _site_whose_claim_names_the_translation()
    result, arguments = run(Recorder(client), lineageId=ID)
    assert arguments == {"lineageId": LINEAGE}
    assert client.calls == [("get", "PublicIdClaim", ID)]


def test_an_address_naming_one_edition_still_opens_that_edition_when_the_claim_names_a_translation():
    staff = Recorder(_site_whose_claim_names_the_translation())
    assert run(staff, lineageId=f"https://{HOST}/es-419/articulos/{ID}/el-sonido/")[1] == {"lineageId": f"{LINEAGE}--es-419"}
