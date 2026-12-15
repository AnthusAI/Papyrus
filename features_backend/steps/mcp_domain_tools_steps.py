from features_backend.fixtures.tool_session import connection_arguments
from behave import given, when, then
from papyrus_content.command_registry import BY_PATH
from features_backend.fixtures.tool_session import call_tool
from papyrus_content.command_runner import Principal, StaffReads


def envelope(context, *argv, body=None):
    """Run one papyrus command line as the staff identity: the right tool for the command, and the whole answer. A failure from the site is raised as it is."""
    verb = next(BY_PATH[tuple(argv[:size])] for size in (3, 2) if tuple(argv[:size]) in BY_PATH)
    tool = "papyrus_write" if verb.access == "write" else "papyrus"
    return call_tool(context.principal, tool, {"argv": list(argv), **({"body": body} if body else {})}, staff=context.staff)


def papyrus(context, *argv, body=None):
    """The ``result`` of a command that ran; an answer that is a refusal in the envelope fails the step."""
    answer = envelope(context, *argv, body=body)
    assert answer["ok"] is True, answer
    return answer["result"]


class Site:
    def graphql(self, query, variables):
        if "StoryVersions" in query:
            return {"listItemsByLineageAndVersion": {"items": [{"id": "story-v2", "lineageId": variables["lineageId"], "versionNumber": 2, "versionState": "current"}], "nextToken": None}}
        if "StoryEvidence" in query:
            return {"listSemanticRelationsBySubjectState": {"items": [{"id": "relation", "predicate": "uses_evidence", "objectKind": "reference", "objectLineageId": "ref"}], "nextToken": None}}
        return {}

    def get_record(self, model, id):
        return None

    def list_by_index(self, index, key, **kwargs):
        if index == "itemsByLineageAndVersion":
            return [{"id": "story-v2", "lineageId": key, "versionNumber": 2, "versionState": "current"}]
        if index == "semanticRelationsBySubjectState":
            return [{"id": "relation", "predicate": "uses_evidence", "objectKind": "reference", "objectLineageId": "ref"}]
        return []


@given('an editor connected to a site with a Story and evidence')
def editor(context):
    context.principal = Principal("staff", "editor")
    context.staff = StaffReads(Site())


@given('a reader connected to a site with a verified site subject')
def reader(context):
    context.principal = Principal("reader", "reader", site_subject="site-subject")
    context.staff = StaffReads(Site())


@when('the editor asks for the Story and its evidence')
def read_story(context):
    context.story = papyrus(context, 'stories', 'show', 'story')
    context.evidence = papyrus(context, "stories", "evidence", "list", 'story')


@then('the tools return the current Story version and the evidence lineage')
def story_result(context):
    assert context.story["story"]["id"] == "story-v2"
    assert context.evidence["evidence"][0]["referenceLineageId"] == "ref"


@when('the editor decides a Reference without a conditional-write adapter')
def stale(context):
    context.staff.available_commands = frozenset()
    context.answer = envelope(context, 'references', 'approve', 'ref', '--version-id', 'ref-v1', '--revision', 'old')


@then('the decision is refused without changing the Reference')
def refused(context):
    assert context.answer["ok"] is False and context.answer["error"]["code"] == "unavailable", context.answer


@when('the reader asks for the Story')
def forbidden(context):
    try:
        call_tool(context.principal, "papyrus", {"argv": ["stories", "show", "story"]}, staff=context.staff)
    except PermissionError as error:
        context.error = error


@then('the staff tool is refused')
def forbidden_result(context):
    assert context.error


@when('the reader submits a link')
def submit(context):
    def handler(event):
        context.event = event
        return {"statusCode": 200}
    call_tool(context.principal, "reader_submit", {"url": "https://example.org/", "title": "Example"}, staff=context.staff, reader=handler)


@then("the site's reader policy receives the verified site subject")
def subject(context):
    assert context.event["siteSubject"] == "site-subject"
    assert context.event["isStaff"] is False
    assert context.event["action"] == "submit"


@given('an editor connected to a site with a current Reference')
def reference_site(context):
    class ReferenceSite(Site):
        tenant_id = None
        def graphql(self, query, variables):
            if "AgentReferenceStars" in query:
                self.rating = variables
                return {"agentSetReferenceStars": {"ok": True, "referenceId": variables["referenceId"], "stars": variables["stars"], "status": "accepted"}}
            if "AgentReviewReference" in query:
                self.decision = variables
                return {"agentReviewReferenceCuration": {"ok": True, "action": variables["action"], "referenceId": variables["referenceId"], "status": "accepted"}}
            return {"listReferencesByLineageAndVersion": {"items": [
                {"id": "ref-v1", "lineageId": "ref", "versionState": "superseded", "updatedAt": "old"},
                {"id": "ref-v2", "lineageId": "ref", "versionState": "current", "updatedAt": "revision"}], "nextToken": None}}
    context.principal = Principal("staff", "editor")
    context.staff = StaffReads(ReferenceSite())


@given('an editor connected to a shared site with a current Reference')
def shared_reference_site(context):
    reference_site(context)
    context.staff.client.tenant_id = "account"


def declared_reference_site(context, stamped=None):
    reference_site(context)
    original = context.staff.client.graphql
    def graphql(query, variables):
        result = original(query, variables)
        for row in (result.get("listReferencesByLineageAndVersion") or {}).get("items", []):
            row["tenantId"] = stamped
        return result
    context.staff.client.graphql = graphql
    context.staff.client.tenant_id = "account"
    context.staff.single_publication = True


@given('an editor connected to a tenant-scoped site that declares one publication with a current Reference')
def declared_site(context):
    declared_reference_site(context)


@given('an editor connected to a tenant-scoped site that declares one publication with a Reference stamped for another tenant')
def declared_other_tenant_site(context):
    declared_reference_site(context, stamped="another-account")


def tenant_handler(context, declared):
    import os
    context.handler = private_handler()
    context.saved_environment = {key: os.environ.get(key) for key in ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_TENANT_ID", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_SEARCH_DOCUMENT_BUCKET")}
    saved = dict(context.saved_environment)
    context.add_cleanup(lambda: [os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value) for key, value in saved.items()])
    os.environ.update({"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", "PAPYRUS_TENANT_ID": "account", "PAPYRUS_MCP_REFERENCE_SINGLE_TENANT": "true", "PAPYRUS_SEARCH_DOCUMENT_BUCKET": "search-bucket"})
    if declared:
        os.environ["PAPYRUS_SINGLE_PUBLICATION_BACKEND"] = "true"
    else:
        os.environ.pop("PAPYRUS_SINGLE_PUBLICATION_BACKEND", None)


@given('a staff identity connected to the private site-tools service of a tenant-scoped site that declares one publication')
def tenant_declared_handler(context):
    tenant_handler(context, True)


@given('a staff identity connected to the private site-tools service of a tenant-scoped site without the declaration')
def tenant_undeclared_handler(context):
    tenant_handler(context, False)


@when("the editor lists the site's tools")
def list_staff_tools(context):
    import os
    principal = {"kind": "staff", "subject": "editor", "idToken": "token"}
    seen, original = [], context.handler.list_tools
    context.handler.list_tools = lambda who, staff=None, reader=None: seen.append(staff) or original(who, staff=staff, reader=reader)
    context.result = context.handler.handler({"operation": "list", "principal": principal}, None)
    context.available = set(seen[0].available_commands)
    context.help = {}
    for group in ("references", "assignments", "reviews", "knowledge", "stories"):   # the help the agent reads lists only the commands the site runs
        answer = context.handler.handler({"operation": "call", "principal": principal, "name": "papyrus", "arguments": connection_arguments({"command": f"{group} --help"})}, None)
        context.help[group] = answer["structuredContent"]
    context.guides = context.handler.handler({"operation": "call", "principal": principal, "name": "papyrus", "arguments": {"command": "guide --list"}}, None)["structuredContent"]
    for key, value in context.saved_environment.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@then('the Reference, assignment, review, evidence, Concept, knowledge and Story link commands are offered and the help of each group lists them')
def declared_tools_offered(context):
    assert {tool["name"] for tool in context.result["tools"]} == {"papyrus", "papyrus_write"}
    offered = {"references show", "references search", "references approve", "references reject", "references set-rating", "assignments list", "assignments show",
               "reviews list", "reviews show", "reviews answer", "stories evidence list", "knowledge concepts show", "knowledge concepts search",
               "knowledge proposals list", "stories concepts link", "stories references link"}
    assert offered <= context.available, offered - context.available
    for group in ("references", "assignments", "reviews", "knowledge"):
        assert context.help[group]["ok"] is True, context.help[group]
    assert "concepts link" in context.help["stories"]["result"]["text"] and "approve" in context.help["references"]["result"]["text"]


@then('no Reference command is offered')
def no_reference_tool(context):
    assert not {words for words in context.available if words.startswith("references ")}
    assert context.help["references"]["ok"] is False


@then('no assignment, review, evidence, site-wide knowledge or Story link command is offered, and the help and guides stop naming them')
def no_unkeyed_tools(context):
    # A signed-in editor works Concepts on any site (the site's own function, no AWS): only those knowledge commands are offered, never the site-wide ones.
    editor_concepts = {f"knowledge concepts {verb}" for verb in ("create", "describe", "accept-description", "set-page", "publish-page", "merge", "change-kind")}
    assert not {words for words in context.available if words.startswith(("assignments ", "reviews "))}
    assert {words for words in context.available if words.startswith("knowledge ")} <= editor_concepts
    assert not context.available & {"stories evidence list", "stories concepts link", "stories references link"}
    assert context.help["assignments"]["ok"] is False and context.help["reviews"]["ok"] is False
    assert "concepts link" not in context.help["stories"]["result"]["text"]
    topics = {topic["name"] for topic in context.guides["result"]["topics"]}
    assert not topics & {"answer-reviews", "curate-knowledge"} and "getting-started" in topics, topics


@when('the editor opens the Reference by its lineage')
def open_reference(context):
    try:
        context.result = papyrus(context, 'references', 'show', 'ref')
    except PermissionError as error:
        context.error = error


@then('the Reference card identifies the current version and revision')
def reference_card(context):
    assert context.result["reference"]["id"] == "ref-v2"
    assert context.result["reference"]["updatedAt"] == "revision"


@then('the Reference read is refused')
def reference_refused(context):
    assert context.error


@when('the agent accepts the Reference shown on the card')
def accept_reference(context):
    try:
        context.result = papyrus(context, 'references', 'approve', 'ref', '--version-id', 'ref-v2', '--revision', 'revision')
    except PermissionError as error:
        context.error = error


@then('the site receives the current version and revision for an agent decision')
def decision_result(context):
    assert context.result["decision"]["ok"]
    assert context.staff.client.decision["referenceId"] == "ref-v2"
    assert context.staff.client.decision["expectedRevision"] == "revision"


@when('the agent rates the Reference shown on the card with four stars')
def rate_reference(context):
    try:
        context.result = papyrus(context, 'references', 'set-rating', 'ref', '--version-id', 'ref-v2', '--revision', 'revision', '--stars', '4')
    except PermissionError as error:
        context.error = error


@then('the site receives the current version, revision and four stars for an agent rating')
def rating_result(context):
    assert context.result["rating"]["ok"]
    sent = context.staff.client.rating
    assert (sent["referenceId"], sent["expectedRevision"], sent["stars"]) == ("ref-v2", "revision", 4)


@when('the agent rates an outdated Reference card')
def stale_rating(context):
    try:
        papyrus(context, 'references', 'set-rating', 'ref', '--version-id', 'ref-v1', '--revision', 'old', '--stars', '4')
    except ValueError as error:
        context.error = error


@then('the Reference rating is refused')
def rating_refused(context):
    assert context.error
    assert not hasattr(context.staff.client, "rating")


@when('the agent accepts an outdated Reference card')
def stale_reference(context):
    try:
        papyrus(context, 'references', 'approve', 'ref', '--version-id', 'ref-v1', '--revision', 'old')
    except ValueError as error:
        context.error = error


@then('the Reference decision is refused')
def decision_refused(context):
    assert context.error
    assert not hasattr(context.staff.client, "decision")


def private_handler():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"
    spec = importlib.util.spec_from_file_location("papyrus_mcp_handler", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@given('a reader connected to the private site-tools service')
def private_reader(context):
    context.handler = private_handler()


@given('a reader connected to the private site-tools service without a reader plugin')
def private_reader_no_plugin(context):
    import os
    private_reader(context)
    context.old_reader_function = os.environ.pop("PAPYRUS_READER_STEERING_FUNCTION", None)


@when('the reader includes an administrative role in a tool request')
def forge_role(context):
    context.result = context.handler.handler({"operation": "call", "principal": {"kind": "reader", "siteSubject": "ss1_" + "a" * 43},
        "name": "reader_submit", "arguments": connection_arguments({"url": "https://example.org", "title": "Example", "role": "admin"})}, None)


@then('the service refuses the forged role')
def forged_role_refused(context):
    assert context.result["isError"]


@when("the reader lists the site's tools")
def list_reader_tools(context):
    context.result = context.handler.handler({"operation": "list", "principal": {"kind": "reader", "siteSubject": "ss1_" + "a" * 43}}, None)
    if context.old_reader_function is not None:
        import os
        os.environ["PAPYRUS_READER_STEERING_FUNCTION"] = context.old_reader_function


@then('the reader sees no reader tools')
def no_reader_tools(context):
    assert context.result == {"tools": []}


@given("an editor connected to a shared site with an Assignment for another publication")
def foreign_assignment(context):
    class SharedSite(Site):
        tenant_id = "account-one"
        def get_record(self, model, id):
            return {"id": id, "itemLineageId": "foreign"} if model == "Assignment" else None
        def list_by_index(self, index, key, **kwargs):
            return [{"id": "foreign-v1", "lineageId": key, "versionNumber": 1, "versionState": "current", "tenantId": "account-two"}]
    context.principal = Principal("staff", "editor")
    context.staff = StaffReads(SharedSite())


@given("an editor connected to a tenant-scoped site that declares one publication with an Assignment for its own Story")
def own_assignment(context):
    class DeclaredSite(Site):
        tenant_id = "account-one"
        def get_record(self, model, id):
            return {"id": id, "itemLineageId": "story", "title": "Report", "status": "open"} if model == "Assignment" else None
        def graphql(self, query, variables):
            return {"listItemsByLineageAndVersion": {"items": [{"id": "story-v1", "lineageId": variables["lineageId"], "versionNumber": 1, "versionState": "current", "tenantId": "account-one"}], "nextToken": None}}
    context.principal = Principal("staff", "editor")
    context.staff = StaffReads(DeclaredSite(), single_publication=True)


@when('the editor opens that Assignment')
def open_foreign_assignment(context):
    try:
        context.result = papyrus(context, 'assignments', 'show', 'assignment')
    except (ValueError, PermissionError) as error:
        context.error = error


@then("the Assignment is shown")
def assignment_shown(context):
    assert not getattr(context, "error", None), context.error
    assert context.result["assignment"]["id"] == "assignment"


@then('the Assignment read is refused')
def assignment_refused(context):
    assert context.error


class StoryTable(Site):
    """The version-state index as the site serves it: current rows, newest change first."""
    tenant_id = None

    def __init__(self, rows=(), versions=(), relations=(), references=(), nodes=()):
        self.rows, self.versions, self.relations, self.references, self.nodes = list(rows), list(versions), list(relations), list(references), list(nodes)

    def iterate_newest_first(self, index_name, key_value, *, page_size=50, sort_before=None):
        rows = sorted(self.rows, key=lambda row: row["updatedAt"], reverse=True)
        yield from [row for row in rows if sort_before is None or row["updatedAt"] < sort_before]

    def graphql(self, query, variables):
        if "StoryVersions" in query:
            return {"listItemsByLineageAndVersion": {"items": [v for v in self.versions if v["lineageId"] == variables["lineageId"]], "nextToken": None}}
        if "StoryLinks" in query:
            return {"listSemanticRelationsBySubjectState": {"items": self.relations, "nextToken": None}}
        if "CurrentReference" in query:
            return {"listReferencesByLineageAndVersion": {"items": self.references, "nextToken": None}}
        if "Concepts" in query:
            return {"listSemanticNodes": {"items": self.nodes, "nextToken": None}}
        raise AssertionError(query)

    def list_by_index(self, index, key):
        if index != "semanticNodesByLineage":   # a Concept is read by its lineage index, never by listing the concept table
            return super().list_by_index(index, key)
        return [node for node in self.nodes if node["lineageId"] == key]


def story_row(n, **fields):
    return {"id": f"s{n}-v1", "lineageId": f"s{n}", "versionNumber": 1, "versionState": "current", "type": "article", "stage": "published", "status": "published",
            "title": f"Story {n}", "bodyMarkus": "Plain body.", "updatedAt": f"2026-12-01T00:{99 - n:02d}:00.000Z", **fields}


def connect(context, site):
    context.principal = Principal("staff", "editor")
    context.staff = StaffReads(site)


def connect_document(context, rows=(), references=(), tenant=""):
    """The search document those rows would produce, read through the real reader; the Stories and References are written by the stream consumer."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from ranked_discovery_support import SearchSite

    site = SearchSite(tenant=tenant)
    for row in rows:
        site.stream("Item", None, {**row, "headStageKey": row["stage"]})
    for row in references:
        site.stream("Reference", None, {**row, "feedStateKey": "feed#pending"})
    site.built()
    context.search_site = site
    context.principal = Principal("staff", "editor")
    context.staff = site.staff()


@given('an editor connected to a site with a searchable Story')
def searchable_story(context):
    connect_document(context, [story_row(1, title="Example"), story_row(2, title="Example two"), story_row(3, title="Example three")])


@when('the editor searches for the Story with a page size of two')
def search_story(context):
    context.result = papyrus(context, 'stories', 'search', 'Example', '--limit', '2')


@then('the result contains the Story and a continuation token')
def search_result(context):
    assert [row["lineageId"] for row in context.result["stories"]] == ["s1", "s2"]
    assert context.result["nextToken"]


@given('an editor connected to a site with an open review')
def open_review(context):
    class ReviewSite(Site):
        tenant_id = None
        row = {"id": "review", "subject": '{"type":"story","id":"story"}', "mode": "hard_gate", "reason": "Check",
               "raisedBy": "procedure", "raisedAt": "2026-01-01T00:00:00Z", "state": "open", "updatedAt": "revision", "history": "[]"}
        def get_record(self, model, id):
            return dict(self.row) if model == "ReviewRequest" and id == "review" else None
        def graphql(self, query, variables):
            assert variables["condition"] == {"state": {"eq": "open"}, "updatedAt": {"eq": "revision"}}
            self.row.update(variables["input"])
            return {"updateReviewRequest": {"id": "review"}}
    context.principal = Principal("staff", "editor", is_agent=True)
    context.staff = StaffReads(ReviewSite())


@when('the agent answers the current review with feedback')
def answer_current_review(context):
    try:
        context.result = papyrus(context, 'reviews', 'answer', 'review', '--revision', 'revision', '--decision', 'feedback', '--feedback', 'Revise the lead.')
    except ValueError as error:
        context.error = error


@then('the saved answer names the agent and returns the updated revision')
def review_answer_result(context):
    assert context.result["review"]["answer"]["by"] == "agent:editor"
    assert context.result["review"]["updatedAt"] != "revision"


@when('the agent answers an outdated review')
def answer_old_review(context):
    try:
        papyrus(context, 'reviews', 'answer', 'review', '--revision', 'old', '--decision', 'approve')
    except ValueError as error:
        context.error = error


@then('the review answer is refused as stale')
def stale_review_result(context):
    assert "stale_revision" in str(context.error)
    assert context.staff.client.row["state"] == "open"


@given('an editor connected to a site with a publish approval request')
def publish_review(context):
    open_review(context)
    context.staff.client.row["raisedBy"] = "publish-gate"


@when('the agent tries to approve the publish request')
def approve_publish_review(context):
    try:
        papyrus(context, 'reviews', 'answer', 'review', '--revision', 'revision', '--decision', 'approve')
    except PermissionError as error:
        context.error = error


@then('the request is answered')
def publish_review_answered(context):
    assert not getattr(context, "error", None), context.error
    assert context.staff.client.row["state"] != "open"


@given("another answer wins before the agent's update")
def concurrent_review(context):
    from papyrus_content.operator_errors import GraphQLRequestError
    def conflict(query, variables):
        raise GraphQLRequestError("ConditionalCheckFailedException")
    context.staff.client.graphql = conflict


@given('an editor connected to a site with a rateable Story')
def rateable_story(context):
    class StarSite(Site):
        row = {"id": "story-v2", "lineageId": "story", "versionState": "current", "versionNumber": 2,
               "updatedAt": "2026-11-01T10:00:00Z", "starRevision": None, "starRating": None, "type": "article"}
        def graphql(self, query, variables):
            if "AgentStoryStars" in query:
                assert variables["expectedStarRevision"] is None
                self.row.update(starRating=variables["stars"], starRevision="new")
                return {"agentSetItemStars": {"ok": True}}
            return {"listItemsByLineageAndVersion": {"items": [dict(self.row)], "nextToken": None}}
    context.principal = Principal("staff", "editor")
    context.staff = StaffReads(StarSite())


@when('the agent gives that Story four stars')
def rate_story(context):
    card = context.staff.story_get(context.principal, lineageId="story")["story"]
    context.result = papyrus(context, 'stories', 'set-rating', 'story', '--version-id', card['id'], '--revision', card['revision'], '--stars', '4')
    context.previous_revision = card["revision"]


@then('the Story card shows four stars and a new revision')
def rated_story(context):
    assert context.result["story"]["starRating"] == 4
    assert context.result["story"]["revision"] != context.previous_revision


@when('the agent rates the Story from an outdated card')
def rate_old_story(context):
    try:
        papyrus(context, 'stories', 'set-rating', 'story', '--version-id', 'story-v1', '--revision', '["2026-11-01T10:00:00Z",null]', '--stars', '4')
    except ValueError as error:
        context.error = error


@then('the Story rating is refused as stale')
def stale_story_rating(context):
    assert "stale_revision" in str(context.error)
    assert context.staff.client.row["starRating"] is None


@when('the reader tries to rate a Story')
def reader_rates_story(context):
    try:
        papyrus(context, 'stories', 'set-rating', 'story', '--version-id', 'story-v1', '--revision', '["2026-11-01T10:00:00Z",null]', '--stars', '4')
    except PermissionError as error:
        context.error = error


@given('an editor connected to a site with the agent draft operation')
def draft_site(context):
    class DraftSite(Site):
        def graphql(self, query, variables):
            import json
            assert json.loads(variables["input"])["expectedCurrentVersionId"] == "story-v1"
            return {"agentSaveStoryDraft": {"ok": True, "item": {"id": "story-v2"}, "editorialCheck": {"notChecked": "Check unavailable"}}}
    context.principal = Principal("staff", "editor", is_agent=True)
    context.staff = StaffReads(DraftSite())


@when('the agent saves a new draft and its check is unavailable')
def save_draft_unchecked(context):
    context.result = papyrus(context, 'stories', 'save-revision', 'story', '--version-id', 'story-v1', '--reason', 'Revision', body='New draft.')


@then('the tool reports both the saved draft and the check status')
def saved_draft_and_check(context):
    assert context.result["ok"] is True
    assert context.result["item"]["id"] == "story-v2"
    assert context.result["editorialCheck"]["notChecked"] == "Check unavailable"


@when('the editor asks for the next Story procedure steps')
def next_story_steps(context):
    context.result = papyrus(context, "stories", "procedure", "show", 'story')


@then('the direction and research steps are reported as unknown')
def unknown_story_steps(context):
    steps = {row["key"]: row["state"] for row in context.result["procedure"]["steps"]}
    assert steps["direction"] == "unknown"
    assert steps["research"] == "unknown"


@given('an editor connected to a site with a publish request operation')
def publish_request_site(context):
    class PublishSite(Site):
        def graphql(self, query, variables):
            import json
            from features_backend.fixtures.tool_session import AGENT
            assert json.loads(variables["input"]) == {"lineageId": "story", "expectedCurrentVersionId": "story-v1", "provenance": AGENT}
            return {"agentRequestStoryPublish": {"status": "pending", "requestId": "review", "versionId": "story-v1"}}
    context.principal = Principal("staff", "editor", is_agent=True)
    context.staff = StaffReads(PublishSite())


@when('the agent requests publication for the current Story')
def request_story_publish(context):
    context.result = papyrus(context, 'stories', 'request-publish', 'story', '--version-id', 'story-v1')


@then('the tool reports a pending human approval request')
def pending_publish_request(context):
    assert context.result == {"status": "pending", "requestId": "review", "versionId": "story-v1"}


@given('an editor connected to a site whose only match is in the oldest of many Stories')
def oldest_match(context):
    rows = [story_row(n) for n in range(1, 121)]
    rows[-1]["title"] = "An AGENT story"
    connect_document(context, rows)


@when('the editor searches for a word in any letter case')
def search_any_case(context):
    context.result = papyrus(context, 'stories', 'search', 'agent', '--limit', '5')


@then('the result holds the match and no continuation token')
def match_without_token(context):
    assert [row["lineageId"] for row in context.result["stories"]] == ["s120"]
    assert context.result["nextToken"] is None


@given('an editor connected to a site with a published, a spiked and a retired Story that match')
def inactive_stories(context):
    connect_document(context, [story_row(1), story_row(2, stage="spiked"), story_row(3, stage="retired")])


@when('the editor searches for the Stories')
def search_stories(context):
    context.result = papyrus(context, 'stories', 'search', 'story')


@then('only the published Story is listed')
def only_published(context):
    assert [row["lineageId"] for row in context.result["stories"]] == ["s1"]


@when('the editor searches for the Stories including archived ones')
def search_inactive(context):
    context.result = papyrus(context, 'stories', 'search', 'story', '--include-archived')


@then('all three Stories are listed')
def all_three(context):
    assert sorted(row["lineageId"] for row in context.result["stories"]) == ["s1", "s2", "s3"]


FRONT_MATTER = "dek: The dek\nblurb: The blurb\nauthors:\n  - Ana Ortiz\n"


@given('an editor connected to a site with a published Story that has front matter and a linked Reference and Concept')
def story_with_links(context):
    row = {"id": "x-v3", "lineageId": "x", "versionNumber": 3, "versionState": "current", "type": "article", "stage": "published", "section": "gaming", "slug": "roblox",
           "publishedAt": "2026-12-02T10:00:00.000Z", "bodyMarkus": "Body.", "updatedAt": "2026-12-03T00:00:00.000Z", "metadata": '{"frontMatterYaml": "%s"}' % FRONT_MATTER.replace("\n", "\\n")}
    connect(context, StoryTable(versions=[row], references=[{"id": "r1", "lineageId": "ref", "versionState": "current", "title": "The paper", "updatedAt": "t"}],
                                nodes=[{"lineageId": "con", "displayName": "Roblox", "nodeKind": "organization"}],
                                relations=[{"id": "1", "predicate": "uses_evidence", "objectKind": "reference", "objectLineageId": "ref", "metadata": "{}"},
                                           {"id": "2", "predicate": "tagged_with", "objectKind": "semanticNode", "objectLineageId": "con", "metadata": "{}"}]))


@when('the editor opens the Story')
def open_story(context):
    context.result = papyrus(context, 'stories', 'show', 'x')["story"]


@then('the card shows the slug, address, dek, blurb, authors, publication time, front matter, Reference and Concept')
def editorial_card(context):
    card = context.result
    assert (card["slug"], card["urlPath"], card["dek"], card["blurb"]) == ("roblox", "/gaming/roblox", "The dek", "The blurb")
    assert card["authors"] == ["Ana Ortiz"] and card["publishedAt"] == "2026-12-02T10:00:00.000Z" and "dek:" in card["frontMatter"]
    assert card["links"]["references"][0]["title"] == "The paper" and card["links"]["concepts"][0]["name"] == "Roblox"


def two_versions():
    return [{"id": "x-v1", "lineageId": "x", "versionNumber": 1, "versionState": "superseded", "bodyMarkus": "First text.", "changeReason": "first", "updatedAt": "2026-12-01T00:00:00.000Z"},
            {"id": "x-v2", "lineageId": "x", "versionNumber": 2, "versionState": "current", "bodyMarkus": "Second text.", "changeReason": "second", "updatedAt": "2026-12-02T00:00:00.000Z",
             "stage": "copywriting", "type": "article", "starRating": 3, "starRatedBy": "ana"}]


@given('an editor connected to a site with a Story saved in two versions')
def two_version_story(context):
    connect(context, StoryTable(versions=two_versions()))


@when("the editor lists the Story's versions")
def list_versions(context):
    context.result = papyrus(context, "stories", "versions", "list", 'x')["versions"]


@then('no version carries its text')
def versions_without_text(context):
    assert [row["versionNumber"] for row in context.result] == [2, 1]
    assert not any({"bodyMarkus", "metadata"} & set(row) for row in context.result)
    assert context.result[1]["changeReason"] == "first"


@when('the editor reads the first version')
def read_first_version(context):
    context.result = papyrus(context, 'stories', 'show', 'x', '--version', '1')["story"]


@then("that version's text is returned")
def first_version_text(context):
    assert context.result["bodyMarkus"] == "First text."


@given('an editor connected to a site with a published Story that has a star rating')
def rated_published_story(context):
    row = {**two_versions()[1], "lineageId": "story", "stage": "copywriting", "bodyMarkus": "Draft text."}
    connect(context, StoryTable(versions=[row]))


@then('the answer names no command line or local file outside its hints')
def no_commands(context):
    import json
    text = json.dumps(context.result)   # the commands to run are hints, grammar lines the tools themselves accept, beside the result
    for unrunnable in ("papyrus ", ".agents/", "docs/", "SKILL.md"):
        assert unrunnable not in text


@then('the answer is short and shows the Story as rated')
def short_and_rated(context):
    import json
    assert len(json.dumps(context.result)) < 5000   # the procedure itself stays brief (each template step adds about 200 characters); the commands are hints beside it
    assert {row["key"]: row["state"] for row in context.result["procedure"]["steps"]}["rated"] == "done"


@when('the editor asks for a Story that does not exist')
def ask_missing_story(context):
    from papyrus_content.command_runner import ToolError
    try:
        papyrus(context, 'stories', 'show', 'does-not-exist-123')
    except ToolError as error:
        context.refusal = error


@then('the refusal is not_found and names the Story')
def refusal_not_found(context):
    assert context.refusal.code == "not_found" and "'does-not-exist-123' was not found" in context.refusal.message


@when('the editor searches with a page size of five hundred')
def search_too_many(context):
    context.answer = envelope(context, 'stories', 'search', 'x', '--limit', '500')


@then('the refusal is invalid_argument and names the limit field')
def refusal_invalid(context):
    error = context.answer["error"]
    assert context.answer["ok"] is False and error["code"] == "invalid_argument" and "limit" in error["message"], context.answer


@when('the site-tools service is asked for a Story that does not exist')
def service_missing_story(context):
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location("mcp_tools_handler", os.path.join("amplify", "functions", "mcp-tools", "handler.py"))
    handler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(handler)
    handler.StaffReads = lambda *args, **kwargs: context.staff
    handler.UserPoolClient = lambda *args, **kwargs: object()
    previous = os.environ.get("PAPYRUS_GRAPHQL_ENDPOINT")
    context.add_cleanup(lambda: os.environ.pop("PAPYRUS_GRAPHQL_ENDPOINT", None) if previous is None else os.environ.__setitem__("PAPYRUS_GRAPHQL_ENDPOINT", previous))
    os.environ["PAPYRUS_GRAPHQL_ENDPOINT"] = "https://example.org/graphql"
    context.answer = handler.handler({"operation": "call", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"},
                                      "name": "papyrus", "arguments": connection_arguments({"argv": ["stories", "show", "does-not-exist-123"]})}, None)


@then('the service answers not_found without any internal detail')
def service_not_found(context):
    error = context.answer["structuredContent"]["error"]
    assert context.answer["isError"] and error["code"] == "not_found" and error["usage"].startswith("papyrus stories show")
    assert "arn:" not in error["message"] and "Traceback" not in error["message"]


# PPY-cda09c, PPY-54a87e, PPY-f02343

@when('the editor searches for a phrase no Story contains')
def search_nothing(context):
    context.result = papyrus(context, 'stories', 'search', 'zzz-no-such-phrase')


@then('the result holds no Stories and no continuation token')
def nothing_found(context):
    assert context.result["stories"] == [] and context.result["nextToken"] is None and context.result["total"] == 0


@given('an editor connected to a site of many Stories whose oldest two match')
def many_stories(context):
    rows = [story_row(n) for n in range(1, 61)]
    rows[-1]["title"] = "An AGENT story"
    rows[-2]["title"] = "Another AGENT story"
    connect_document(context, rows)


@when('the editor searches for a phrase that only the oldest Stories contain with a page size of one until it is done')
def search_oldest(context):
    context.found, token = [], None
    while True:
        result = papyrus(context, 'stories', 'search', 'agent', '--limit', '1', *(['--next-token', token] if token else []))
        assert result["stories"], "a page was empty while a token was offered"
        context.found += [row["lineageId"] for row in result["stories"]]
        token = result["nextToken"]
        if not token:
            break


@then('the oldest Stories are found')
def oldest_found(context):
    assert sorted(context.found) == ["s59", "s60"]


@given('an editor connected to a site with an original Story and a Spanish and a Chinese translation of it')
def translated_site(context):
    connect_document(context, [story_row(1, title="Translated story", language="en"),
                                story_row(2, title="Historia traducida story", language="es-419", sourceLineageId="s1"),
                                story_row(3, title="Translated story zh", language="zh-Hans", sourceLineageId="s1")])


@then('only the original is listed')
def only_original(context):
    assert [row["lineageId"] for row in context.result["stories"]] == ["s1"]


@when('the editor searches for the Story in the language "{language}"')
def search_in_language(context, language):
    context.result = papyrus(context, 'stories', 'search', 'story', '--language', language)


@then('only the Spanish translation is listed and its summary names the language')
def only_spanish(context):
    assert [(row["lineageId"], row["language"]) for row in context.result["stories"]] == [("s2", "es-419")]


@when('the editor searches for the Story')
def search_the_story(context):
    context.result = papyrus(context, 'stories', 'search', 'story')


def reference_row(n, **fields):
    return {"id": f"r{n}-v1", "lineageId": f"r{n}", "versionNumber": 1, "versionState": "current", "title": f"Reference {n}", "sourceUri": f"https://example.org/{n}",
            "curationStatus": "pending", "starRating": 2, "updatedAt": f"2026-12-01T00:{n:02d}:00.000Z", "predictedAcceptProbability": 0.8,
            "predictionDecidedAt": "2026-12-01T00:00:00.000Z", "tenantId": "account", **fields}


@when('the editor searches References for the title in another letter case')
def search_references(context):
    connect_document(context, references=[reference_row(7, title="Zebra Migration"), reference_row(8, title="Zebra elsewhere", tenantId="another-account")], tenant="account")
    context.staff.single_publication = True
    context.staff.client.tenant_id = "account"
    context.result = papyrus(context, 'references', 'search', 'ZEBRA')


@then('the Reference hit carries its version, revision, rating, curation status, source address and prediction')
def reference_hit(context):
    hit = context.result["references"][0]
    assert (hit["lineageId"], hit["id"], hit["updatedAt"]) == ("r7", "r7-v1", "2026-12-01T00:07:00.000Z")
    assert (hit["starRating"], hit["status"], hit["sourceUri"], hit["prediction"]) == (2, "pending", "https://example.org/7", 0.8)


@then('a Reference stamped for another publication is not in the results')
def other_tenant_reference_absent(context):
    assert [hit["lineageId"] for hit in context.result["references"]] == ["r7"]


@given('an editor connected to a tenant-scoped site that declares one publication with three matching References')
def three_references(context):
    connect_document(context, references=[reference_row(n, title=f"Match {n}") for n in (1, 2, 3)], tenant="account")
    context.staff.single_publication = True
    context.staff.client.tenant_id = "account"


@when('the editor searches References with a page size of two')
def search_references_paged(context):
    context.result = papyrus(context, 'references', 'search', 'match', '--limit', '2')


@then('the result holds two References and a continuation token')
def reference_page(context):
    assert len(context.result["references"]) == 2 and context.result["nextToken"] and context.result["total"] == 3
