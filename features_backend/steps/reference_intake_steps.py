import copy
import json
from behave import given, when, then
from procedures.newsroom.tests.test_reference_intake import IntakeClient, submit, payload, IDENTITY, address_only
from papyrus_content.reference_intake import IntakeError
from papyrus_content.story_reporting import link_reference_to_story, story_references
from procedures.newsroom.tests.test_story_reporting import LINEAGE


@given('an isolated publication intake backend')
def isolated(context):
    context.intake_client = IntakeClient()
    context.intake_before = copy.deepcopy(context.intake_client.tables)


def _backend_env(context):
    return getattr(context, 'intake_env', None)


@given('the backend carries a tenant and declares that it serves a single publication')
def single_publication(context):
    context.intake_env = {'PAPYRUS_TENANT_ID': 'tenant-a', 'PAPYRUS_SINGLE_PUBLICATION_BACKEND': 'true'}


@given('the backend carries a tenant and does not declare that it serves a single publication')
def undeclared(context):
    context.intake_env = {'PAPYRUS_TENANT_ID': 'tenant-a', 'PAPYRUS_SINGLE_PUBLICATION_BACKEND': ''}


@given('the backend carries a tenant and declares "{value}" for the single publication setting')
def declared_value(context, value):
    context.intake_env = {'PAPYRUS_TENANT_ID': 'tenant-a', 'PAPYRUS_SINGLE_PUBLICATION_BACKEND': value}


@when('its editor registers a reporting source')
def register(context):
    context.intake_result = submit(context.intake_client, env=_backend_env(context))


@then('the source is pending with attributable provenance')
def pending(context):
    ref = context.intake_client.tables['Reference'][context.intake_result['references'][0]['id']]
    assert ref['curationStatus'] == 'pending'
    assert ref['versionCreatedBy'] == 'user:editor-sub'
    provenance = json.loads(next(iter(context.intake_client.uploads.values())))
    assert provenance['actorSub'] == 'editor-sub'
    assert provenance['rationale'] == 'Primary reporting source'


@then('its returned record can be linked as consulted without changing the story')
def linked(context):
    c = context.intake_client
    link_reference_to_story(c, LINEAGE, context.intake_result['references'][0]['id'], role='consulted', actor='ChatGPT')
    assert story_references(c, LINEAGE)[0]['role'] == 'consulted'
    assert c.tables['Item'] == context.intake_before['Item']
    assert not c.tables.get('Message')
    assert not c.tables.get('PublishedItem')


@when('its editor repeats intake using a canonical equivalent URL')
def repeat(context):
    c = context.intake_client
    context.first_intake = submit(c)
    context.first_state = copy.deepcopy(c.tables)
    context.intake_result = submit(c, payload('HTTPS://EXAMPLE.TEST:443/report#different'))


@then('the same immutable source and provenance are returned')
def repeated(context):
    first, = context.first_intake['references']
    again, = context.intake_result['references']
    assert first['created'] is True and again['created'] is False and again['matchedBy'] == ['sourceUri']
    assert {k: v for k, v in again.items() if k not in ('created', 'matchedBy')} == {k: v for k, v in first.items() if k != 'created'}
    assert context.intake_client.tables == context.first_state
    assert len(context.intake_client.uploads) == 1


@when('intake is requested with a valid editor session')
def valid_editor(context):
    _attempt(context, payload(), copy.deepcopy(IDENTITY))


@when('intake is requested with an editor session whose token has the "{claim}" claim')
def tenant_token(context, claim):
    identity = copy.deepcopy(IDENTITY)
    identity['claims'][claim] = 'tenant-a'
    _attempt(context, payload(), identity)


@then('the refusal names the setting that declares a single publication')
def names_setting(context):
    assert 'PAPYRUS_SINGLE_PUBLICATION_BACKEND=true' in context.intake_refusal


def _attempt(context, data, identity):
    try:
        submit(context.intake_client, data, identity, env=_backend_env(context))
    except IntakeError as error:
        context.intake_rejected = True
        context.intake_refusal = str(error)
    else:
        raise AssertionError('Unauthorized intake succeeded')


@when('intake is requested with {violation}')
def rejected(context, violation):
    identity = copy.deepcopy(IDENTITY)
    data = payload()
    if violation == 'no identity': identity = {}
    if violation == 'a reader role': identity['claims']['cognito:groups'] = ['reader']
    if violation == 'another issuer': identity['claims']['iss'] = 'https://other/pool'
    if violation == 'another publication': data['publicationEndpoint'] = 'https://other/graphql'
    if violation == 'another corpus': data['corpusId'] = 'foreign-corpus'
    if violation == 'a caller selected tenant': data['tenantId'] = 'foreign'
    _attempt(context, data, identity)


@then('no intake data is written')
def untouched(context):
    assert context.intake_rejected
    assert context.intake_client.tables == context.intake_before
    assert not context.intake_client.uploads


class _CatalogClient:
    """Stands in for the signed-in AppSync client: one scripted answer per request, no network."""

    endpoint = "https://api.example.test/graphql"

    def __init__(self, timeout_on=None):
        self.calls = []
        self.timeout_on = timeout_on
        self.recorded = {}   # source id -> status, as the server's table would hold it
        self.reports_created = True   # False plays a backend that predates the `created` field

    def graphql(self, query, variables):
        data = json.loads(variables["input"])
        self.calls.append(data)
        if len(self.calls) == self.timeout_on:
            raise TimeoutError("The read operation timed out")
        # The server derives the id from the source URL, so a repeat returns the same record.
        references = []
        for item in data["items"]:
            name = "ref-" + item["source_uri"].rsplit("/", 1)[1]
            existing = name in self.recorded
            reference = {"id": name, "curationStatus": self.recorded.setdefault(name, "pending")}   # an existing one keeps its status
            if self.reports_created:
                reference["created"] = not existing
            references.append(reference)
        return {"intakePendingReferences": json.dumps({"ok": True, "references": references})}


@given('a catalog file of {count:d} sources and a signed-in editor session')
def catalog_file(context, count):
    import tempfile
    from pathlib import Path

    directory = Path(tempfile.mkdtemp(prefix="papyrus-catalog-"))
    context.catalog_path = directory / "catalog.json"
    context.catalog_path.write_text(json.dumps({"items": [
        {"source_uri": f"https://example.test/paper-{number}", "title": f"Paper {number}", "ingestion_rationale": "Relevant."}
        for number in range(1, count + 1)
    ]}))
    context.catalog_client = _CatalogClient()
    context.catalog_runs = []


@given('the catalog source "{name}" is already recorded and accepted')
def already_accepted(context, name):
    context.catalog_client.recorded[f"ref-{name}"] = "accepted"


@given('the backend does not report whether a request created a Reference')
def backend_without_created(context):
    context.catalog_client.reports_created = False


@given('the second request times out')
def second_times_out(context):
    context.catalog_client.timeout_on = 2


def _run_catalog(context):
    import contextlib
    import io
    from unittest.mock import patch

    from papyrus_content.cli import references_register_catalog

    steering = {"corpora": [{"key": "one", "name": "One", "role": "source"}]}
    out, failure = io.StringIO(), None
    flags = ["--config", "ignored", "--corpus-key", "one", "--catalog", str(context.catalog_path), "--status", "pending"]
    with patch.dict("os.environ", {"PAPYRUS_GRAPHQL_AUTH": "user"}), \
            patch("papyrus_content.cli.create_authoring_client", return_value=(context.catalog_client, {})), \
            patch("papyrus_content.reference_intake_cli.require_steering_config", return_value=steering), \
            contextlib.redirect_stdout(out):
        try:
            references_register_catalog(flags)
        except Exception as error:  # noqa: BLE001
            failure = error
    context.catalog_runs.append((out.getvalue().splitlines(), failure))


@when('the editor runs references create-from-catalog')
def run_catalog(context):
    _run_catalog(context)


@when('the editor runs references create-from-catalog twice')
def run_catalog_twice(context):
    _run_catalog(context)
    _run_catalog(context)


@then('the command sent {count:d} requests of one source each, in catalog order')
def one_each(context, count):
    calls = context.catalog_client.calls
    assert len(calls) == count, len(calls)
    assert [len(call["items"]) for call in calls] == [1] * count
    assert [call["items"][0]["source_uri"] for call in calls] == [f"https://example.test/paper-{n}" for n in range(1, count + 1)]


@then('it printed one created line per source, numbered "1/{total:d}" to "{last}"')
def numbered(context, total, last):
    lines = [line.split("\t") for line in context.catalog_runs[-1][0]]
    recorded = [line for line in lines if line[2] == "created"]
    assert all(line[6] == "pending" for line in recorded), recorded
    assert [line[3] for line in recorded] == [f"{n}/{total}" for n in range(1, total + 1)], recorded
    assert last == f"{total}/{total}"


@then('it ended with a summary of {created:d} created, {existed:d} already existed and {missing:d} not confirmed')
def summary(context, created, existed, missing):
    lines = context.catalog_runs[-1][0]
    expected = f"references\tcreate-from-catalog\tsummary\tcreated={created}\talready-existed={existed}\tnot-confirmed={missing}"
    assert lines[-1] == expected, lines[-1]


@then('it printed an already-existed line for "{position}" showing the status {status} and that pending was not applied')
def already_existed_line(context, position, status):
    lines = [line.split("\t") for line in context.catalog_runs[-1][0]]
    existed = [line for line in lines if line[2] == "already-existed"]
    assert len(existed) == 1 and existed[0][3] == position, existed
    assert existed[0][6] == f"status={status} (existing; requested pending not applied)", existed
    assert not [line for line in lines if line[2] == "created" and line[3].startswith(position)], lines


@then('the Reference "{name}" is still {status} on the server')
def still_status(context, name, status):
    assert context.catalog_client.recorded[f"ref-{name}"] == status


@then('it printed that the outcome of "{position}" is unknown because the backend predates this CLI')
def outcome_unknown(context, position):
    lines = [line.split("\t") for line in context.catalog_runs[-1][0]]
    unknown = [line for line in lines if line[2] == "outcome-unknown"]
    assert len(unknown) == 1 and unknown[0][3] == position and "predates this CLI" in unknown[0][6], unknown
    assert not [line for line in lines if line[2] in ("created", "already-existed")], lines


@then('the summary counts 1 outcome as unknown')
def unknown_summary(context):
    assert "outcome-unknown=1" in context.catalog_runs[-1][0][-1].split("\t"), context.catalog_runs[-1][0]


@then('it printed a failed line for "{position}" naming the source')
def failed_line(context, position):
    lines = [line.split("\t") for line in context.catalog_runs[-1][0]]
    failed = [line for line in lines if line[2] == "failed"]
    assert len(failed) == 1 and failed[0][3] == position and failed[0][4] == "https://example.test/paper-2", failed
    assert "timed out" in failed[0][5]


@then('the command failed telling the editor to run the same command again')
def failed_run_again(context):
    failure = context.catalog_runs[-1][1]
    assert isinstance(failure, ValueError) and "Run the same command again" in str(failure), failure


@then('both runs reported the same Reference ids, the second as already existing')
def same_ids(context):
    first, second = ([line.split("\t")[5] for line in lines if line.split("\t")[2] in ("created", "already-existed")] for lines, _ in context.catalog_runs)
    assert [line.split("\t")[2] for line in context.catalog_runs[1][0] if "paper-" in line] == ["already-existed"] * 3
    assert first == second == ["ref-paper-1", "ref-paper-2", "ref-paper-3"], (first, second)



@given('an isolated publication intake backend with one canonical corpus')
def with_canonical_corpus(context):
    isolated(context)
    context.intake_client.tables['KnowledgeCorpus'] = {
        'knowledge-corpus-pub': {'id': 'knowledge-corpus-pub', 'role': 'canonical', 'name': 'Publication'}}
    context.intake_before = copy.deepcopy(context.intake_client.tables)


@when('its editor registers an address with nothing else')
def register_address_only(context):
    try:
        context.intake_result = submit(context.intake_client, address_only())
        context.intake_refused = False
    except IntakeError:
        context.intake_refused = True


@then('the address is a pending Reference in the publication\'s own corpus')
def address_is_pending(context):
    ref = context.intake_client.tables['Reference'][context.intake_result['references'][0]['id']]
    assert ref['curationStatus'] == 'pending'
    assert ref['corpusId'] == 'knowledge-corpus-pub'
    context.address_reference = ref


@then('its title is the address and its rationale says an editor added it from the Newsroom')
def address_title(context):
    assert context.address_reference['title'] == 'https://example.test/well-architected-agent'
    provenance = json.loads(next(iter(context.intake_client.uploads.values())))
    assert provenance['rationale'] == 'Added by an editor from the Newsroom.'


@then('adding the same address again returns the same Reference')
def address_again(context):
    again = submit(context.intake_client, address_only())
    assert again['references'][0]['id'] == context.intake_result['references'][0]['id']
    assert len(context.intake_client.tables['Reference']) == 1


@then('the registration is refused and nothing is written')
def address_refused(context):
    assert context.intake_refused
    assert not context.intake_client.tables['Reference']
    assert not context.intake_client.uploads


@given('a source page that would take a minute to read')
def slow_page(context):
    context.page_reads = []


@when("its editor registers a reporting source through the site's intake action")
def through_action(context):
    import importlib.util
    from unittest.mock import patch
    from pathlib import Path
    from procedures.newsroom.tests.test_reference_intake import ENV

    spec = importlib.util.spec_from_file_location("intake_slow_page", Path(__file__).resolve().parents[2] / "amplify/functions/content-actions/handler.py")
    handler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(handler)
    client = context.intake_client

    def read(*args, **kwargs):
        context.page_reads.append(args)
        raise AssertionError("the source page was read inside the request")

    with patch.dict("os.environ", ENV), patch.object(handler, "create_authoring_client", return_value=(client, {})), \
            patch("papyrus_content.reference_intake.upload_attachment_body", client.upload), patch("papyrus_content.reference_images.explore", side_effect=read), \
            patch("papyrus_content.monitoring_view.default_email_store_factory", return_value=lambda: None):
        context.intake_answer = handler.handler({"fieldName": "intakePendingReferences", "arguments": {"input": json.dumps(payload())}, "identity": IDENTITY}, None)


@then('the Reference is recorded at once with no page read in the request')
def recorded_without_read(context):
    assert context.intake_answer["ok"] and context.intake_answer["references"][0]["created"] is True
    assert len(context.intake_client.tables["Reference"]) == 1 and context.page_reads == []


@then('no preview is written in the request')
def no_preview(context):
    assert not context.intake_client.tables.get("ReferenceAttachment")


# --- an approval travels with the address (PPY-6e7950) -------------------------------------------------------------------------------------------------------

SECTIONS = 'newsroomSectionsByEnabledStatus'


@given('an isolated publication intake backend with the section "{title}"')
def with_section(context, title):
    isolated(context)
    _record_writes(context)
    client = context.intake_client
    client.tables['NewsroomSection'] = {'mom#security': {'id': 'mom#security', 'title': title, 'enabled': True, 'sortOrder': 1}}
    original = client.list_by_index
    client.list_by_index = lambda index, value, **options: (
        copy.deepcopy(list(client.tables['NewsroomSection'].values())) if (index, value) == (SECTIONS, 'enabled') else
        [] if index == SECTIONS else original(index, value))
    context.intake_before = copy.deepcopy(client.tables)


def _record_writes(context):
    client = context.intake_client
    context.reference_writes = []
    create, upsert = client.create_record, getattr(client, 'upsert', None)
    client.create_record = lambda model, record: (context.reference_writes.append(('create', model)), create(model, record))[1]
    client.update_record = lambda model, record, *a, **k: context.reference_writes.append(('update', model))
    client.upsert = lambda model, record, *a, **k: (context.reference_writes.append(('upsert', model)), upsert(model, record, *a, **k))[1]


def _approved_payload(approval):
    data = payload()
    data['items'][0]['approval'] = approval
    return data


def _register_approved(context, approval):
    context.intake_rejected = False
    try:
        context.intake_result = submit(context.intake_client, _approved_payload(approval))
    except IntakeError as error:
        context.intake_rejected = True
        context.intake_refusal = str(error)


@when('its editor registers a reporting source approved with {stars:d} stars in the section "{section}"')
def approved_stars_section(context, stars, section):
    _register_approved(context, {'stars': stars, 'section': section})


@when('its editor registers a reporting source approved with nothing else')
def approved_nothing(context):
    _register_approved(context, {})


@when('its editor registers a reporting source approved in the section "{section}"')
def approved_section(context, section):
    _register_approved(context, {'section': section})


@when('its editor registers a reporting source approved with {stars:d} stars')
def approved_stars(context, stars):
    _register_approved(context, {'stars': stars})


def _created_reference(context):
    return context.intake_client.tables['Reference'][context.intake_result['references'][0]['id']]


@then('the Reference was created accepted, rated {stars:d} stars and filed in the section "{title}"')
def accepted_rated_filed(context, stars, title):
    ref = _created_reference(context)
    section = context.intake_client.tables['NewsroomSection'][ref['curationSectionId']]
    assert (ref['curationStatus'], ref['starRating'], section['title']) == ('accepted', stars, title), ref
    assert ref['curationStatusKey'].endswith('#accepted') and ref['starFeedKey'].endswith(f'#stars#{stars}'), ref
    assert ref['curationSectionUpdatedBy'] == ref['curationStatusUpdatedBy'] and ref['curationSectionActorKind'] == 'agent', ref
    assert ref['feedStateKey'] and ref['reviewedFeedKey'], ref
    assert ref['curationStatusReason'] == 'Primary reporting source'


@then("its vote is recorded as an agent's, so it never trains the Cyclotron")
def agent_vote(context):
    ref = _created_reference(context)
    assert ref['curationActorKind'] == 'agent' and ref['starRatedBy'] == 'agent:editor-sub', ref
    assert ref['curationStatusUpdatedBy'] == 'user:editor-sub via references create', ref


@then('the Reference was written once and never updated')
def written_once(context):
    client = context.intake_client
    assert len(client.tables['Reference']) == 1 and context.intake_result['references'][0]['created'] is True
    assert context.intake_result['references'][0]['curationStatus'] == 'accepted'
    assert [write for write in context.reference_writes if write[1] == 'Reference'] == [('create', 'Reference')], context.reference_writes


@then('the Reference was created accepted with no rating and no section')
def accepted_bare(context):
    ref = _created_reference(context)
    assert ref['curationStatus'] == 'accepted' and not ref.get('starRating') and not ref.get('curationSectionId'), ref


@then('its provenance says the Reference began accepted')
def began_accepted(context):
    provenance = json.loads(next(iter(context.intake_client.uploads.values())))
    assert provenance['initialStatus'] == 'accepted' and provenance['rationale'] == 'Primary reporting source', provenance


@then('the registration is refused saying there is no section "{name}"')
def refused_section(context, name):
    assert context.intake_rejected and f"no section '{name}'" in context.intake_refusal, getattr(context, 'intake_refusal', None)


@then('the registration is refused saying stars are a whole number from 1 to 5')
def refused_stars(context):
    assert context.intake_rejected and 'whole number from 1 to 5' in context.intake_refusal, getattr(context, 'intake_refusal', None)


@given('its editor already registered the reporting source without an approval')
def registered_plain(context):
    context.first_intake = submit(context.intake_client)
    context.intake_before = copy.deepcopy(context.intake_client.tables)


@when('its editor registers the same source approved with {stars:d} stars in the section "{section}"')
def approved_again(context, stars, section):
    _register_approved(context, {'stars': stars, 'section': section})


@then('the source was not created again and is still pending, unrated and unfiled')
def not_changed(context):
    row, = context.intake_result['references']
    assert row['created'] is False and row['curationStatus'] == 'pending', row
    assert context.intake_client.tables['Reference'] == context.intake_before['Reference']
    ref = _created_reference(context)
    assert not ref.get('starRating') and not ref.get('curationSectionId'), ref
