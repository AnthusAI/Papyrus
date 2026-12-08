from behave import given, when, then
from papyrus_content.mcp_tools import Principal, StaffReads, call_tool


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
    context.story = call_tool(context.principal, "stories_show", {"lineageId": "story"}, staff=context.staff)
    context.evidence = call_tool(context.principal, "stories_evidence", {"lineageId": "story"}, staff=context.staff)


@then('the tools return the current Story version and the evidence lineage')
def story_result(context):
    assert context.story["story"]["id"] == "story-v2"
    assert context.evidence["evidence"][0]["referenceLineageId"] == "ref"


@when('the editor decides a Reference without a conditional-write adapter')
def stale(context):
    context.staff.available_tools = frozenset()
    try:
        call_tool(context.principal, "references_decide", {"lineageId": "ref", "expectedCurrentVersionId": "ref-v1", "expectedRevision": "old", "decision": "accept"}, staff=context.staff)
    except RuntimeError as error:
        context.error = error


@then('the decision is refused without changing the Reference')
def refused(context):
    assert context.error


@when('the reader asks for the Story')
def forbidden(context):
    try:
        call_tool(context.principal, "stories_show", {"lineageId": "story"}, staff=context.staff)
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
    context.result = context.handler.handler({"operation": "list", "principal": {"kind": "staff", "subject": "editor", "idToken": "token"}}, None)
    for key, value in context.saved_environment.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@then('the Reference read, decision and rating tools are offered and no assignment, review, evidence or Concept tool is')
def reference_tools_offered(context):
    names = {tool["name"] for tool in context.result["tools"]}
    offered = {"references_show", "references_search", "references_decide", "references_set-stars"}
    assert offered <= names
    assert not {name for name in names if name.startswith(("references_", "assignments_", "reviews_"))} - offered
    assert not names & {"stories_evidence", "references_concept-get", "references_concept-search"}


@then('no Reference tool is offered')
def no_reference_tool(context):
    assert not {tool["name"] for tool in context.result["tools"] if tool["name"].startswith("references_")}


@when('the editor opens the Reference by its lineage')
def open_reference(context):
    try:
        context.result = call_tool(context.principal, "references_show", {"lineageId": "ref"}, staff=context.staff)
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
        context.result = call_tool(context.principal, "references_decide", {"lineageId": "ref", "expectedCurrentVersionId": "ref-v2", "expectedRevision": "revision", "decision": "accept"}, staff=context.staff)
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
        context.result = call_tool(context.principal, "references_set-stars", {"lineageId": "ref", "expectedCurrentVersionId": "ref-v2", "expectedRevision": "revision", "stars": 4}, staff=context.staff)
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
        call_tool(context.principal, "references_set-stars", {"lineageId": "ref", "expectedCurrentVersionId": "ref-v1", "expectedRevision": "old", "stars": 4}, staff=context.staff)
    except ValueError as error:
        context.error = error


@then('the Reference rating is refused')
def rating_refused(context):
    assert context.error
    assert not hasattr(context.staff.client, "rating")


@when('the agent accepts an outdated Reference card')
def stale_reference(context):
    try:
        call_tool(context.principal, "references_decide", {"lineageId": "ref", "expectedCurrentVersionId": "ref-v1", "expectedRevision": "old", "decision": "accept"}, staff=context.staff)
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
        "name": "reader_submit", "arguments": {"url": "https://example.org", "title": "Example", "role": "admin"}}, None)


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


@when('the editor opens that Assignment')
def open_foreign_assignment(context):
    try:
        call_tool(context.principal, "assignments_show", {"id": "assignment"}, staff=context.staff)
    except (ValueError, PermissionError) as error:
        context.error = error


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
    context.result = call_tool(context.principal, "stories_search", {"query": "Example", "limit": 2}, staff=context.staff)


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
        context.result = call_tool(context.principal, "reviews_answer", {"id": "review", "expectedRevision": "revision", "decision": "feedback", "feedback": "Revise the lead."}, staff=context.staff)
    except ValueError as error:
        context.error = error


@then('the saved answer names the agent and returns the updated revision')
def review_answer_result(context):
    assert context.result["review"]["answer"]["by"] == "agent:editor"
    assert context.result["review"]["updatedAt"] != "revision"


@when('the agent answers an outdated review')
def answer_old_review(context):
    try:
        call_tool(context.principal, "reviews_answer", {"id": "review", "expectedRevision": "old", "decision": "approve"}, staff=context.staff)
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
        call_tool(context.principal, "reviews_answer", {"id": "review", "expectedRevision": "revision", "decision": "approve"}, staff=context.staff)
    except PermissionError as error:
        context.error = error


@then('the request remains open for a person')
def publish_review_still_open(context):
    assert context.error
    assert context.staff.client.row["state"] == "open"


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
    context.result = call_tool(context.principal, "stories_set-stars", {"lineageId": "story", "expectedCurrentVersionId": card["id"], "expectedRevision": card["revision"], "stars": 4}, staff=context.staff)
    context.previous_revision = card["revision"]


@then('the Story card shows four stars and a new revision')
def rated_story(context):
    assert context.result["story"]["starRating"] == 4
    assert context.result["story"]["revision"] != context.previous_revision


@when('the agent rates the Story from an outdated card')
def rate_old_story(context):
    try:
        call_tool(context.principal, "stories_set-stars", {"lineageId": "story", "expectedCurrentVersionId": "story-v1", "expectedRevision": '["2026-11-01T10:00:00Z",null]', "stars": 4}, staff=context.staff)
    except ValueError as error:
        context.error = error


@then('the Story rating is refused as stale')
def stale_story_rating(context):
    assert "stale_revision" in str(context.error)
    assert context.staff.client.row["starRating"] is None


@when('the reader tries to rate a Story')
def reader_rates_story(context):
    try:
        call_tool(context.principal, "stories_set-stars", {"lineageId": "story", "expectedCurrentVersionId": "story-v1", "expectedRevision": '["2026-11-01T10:00:00Z",null]', "stars": 4}, staff=context.staff)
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
    context.result = call_tool(context.principal, "stories_save-draft", {"lineageId": "story", "expectedCurrentVersionId": "story-v1", "body": "New draft.", "reason": "Revision"}, staff=context.staff)


@then('the tool reports both the saved draft and the check status')
def saved_draft_and_check(context):
    assert context.result["ok"] is True
    assert context.result["item"]["id"] == "story-v2"
    assert context.result["editorialCheck"]["notChecked"] == "Check unavailable"


@when('the editor asks for the next Story procedure steps')
def next_story_steps(context):
    context.result = call_tool(context.principal, "stories_next", {"lineageId": "story"}, staff=context.staff)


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
            assert json.loads(variables["input"]) == {"lineageId": "story", "expectedCurrentVersionId": "story-v1"}
            return {"agentRequestStoryPublish": {"status": "pending", "requestId": "review", "versionId": "story-v1"}}
    context.principal = Principal("staff", "editor", is_agent=True)
    context.staff = StaffReads(PublishSite())


@when('the agent requests publication for the current Story')
def request_story_publish(context):
    context.result = call_tool(context.principal, "stories_request-publish", {"lineageId": "story", "expectedCurrentVersionId": "story-v1"}, staff=context.staff)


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
    context.result = call_tool(context.principal, "stories_search", {"query": "agent", "limit": 5}, staff=context.staff)


@then('the result holds the match and no continuation token')
def match_without_token(context):
    assert [row["lineageId"] for row in context.result["stories"]] == ["s120"]
    assert context.result["nextToken"] is None


@given('an editor connected to a site with a published, a spiked and a retired Story that match')
def inactive_stories(context):
    connect_document(context, [story_row(1), story_row(2, stage="spiked"), story_row(3, stage="retired")])


@when('the editor searches for the Stories')
def search_stories(context):
    context.result = call_tool(context.principal, "stories_search", {"query": "story"}, staff=context.staff)


@then('only the published Story is listed')
def only_published(context):
    assert [row["lineageId"] for row in context.result["stories"]] == ["s1"]


@when('the editor searches for the Stories including archived ones')
def search_inactive(context):
    context.result = call_tool(context.principal, "stories_search", {"query": "story", "includeArchived": True}, staff=context.staff)


@then('all three Stories are listed')
def all_three(context):
    assert sorted(row["lineageId"] for row in context.result["stories"]) == ["s1", "s2", "s3"]


FRONT_MATTER = "subtitle: The subtitle\nblurb: The blurb\nauthors:\n  - Ana Ortiz\n"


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
    context.result = call_tool(context.principal, "stories_show", {"lineageId": "x"}, staff=context.staff)["story"]


@then('the card shows the slug, address, subtitle, blurb, authors, publication time, front matter, Reference and Concept')
def editorial_card(context):
    card = context.result
    assert (card["slug"], card["urlPath"], card["subtitle"], card["blurb"]) == ("roblox", "/gaming/roblox", "The subtitle", "The blurb")
    assert card["authors"] == ["Ana Ortiz"] and card["publishedAt"] == "2026-12-02T10:00:00.000Z" and "subtitle:" in card["frontMatter"]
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
    context.result = call_tool(context.principal, "stories_versions", {"lineageId": "x"}, staff=context.staff)["versions"]


@then('no version carries its text')
def versions_without_text(context):
    assert [row["versionNumber"] for row in context.result] == [2, 1]
    assert not any({"bodyMarkus", "metadata"} & set(row) for row in context.result)
    assert context.result[1]["changeReason"] == "first"


@when('the editor reads the first version')
def read_first_version(context):
    context.result = call_tool(context.principal, "stories_show", {"lineageId": "x", "version": 1}, staff=context.staff)["story"]


@then("that version's text is returned")
def first_version_text(context):
    assert context.result["bodyMarkus"] == "First text."


@given('an editor connected to a site with a published Story that has a star rating')
def rated_published_story(context):
    row = {**two_versions()[1], "lineageId": "story", "stage": "copywriting", "bodyMarkus": "Draft text."}
    connect(context, StoryTable(versions=[row]))


@then('the answer names no command line or local file outside its suggestions')
def no_commands(context):
    import json
    text = json.dumps({key: value for key, value in context.result.items() if key != "suggest"})   # the suggestions are grammar lines the tools themselves accept
    for unrunnable in ("papyrus ", ".agents/", "docs/", "SKILL.md"):
        assert unrunnable not in text
    assert all(entry["command"].startswith("papyrus stories ") for entry in context.result.get("suggest", []))


@then('the answer is short and shows the Story as rated')
def short_and_rated(context):
    import json
    assert len(json.dumps({key: value for key, value in context.result.items() if key != "suggest"})) < 4000   # the procedure itself stays brief; each suggestion is one command line
    assert {row["key"]: row["state"] for row in context.result["procedure"]["steps"]}["rated"] == "done"


@when('the editor asks for a Story that does not exist')
def ask_missing_story(context):
    from papyrus_content.mcp_tools import ToolError
    try:
        call_tool(context.principal, "stories_show", {"lineageId": "does-not-exist-123"}, staff=context.staff)
    except ToolError as error:
        context.refusal = error


@then('the refusal is not_found and names the Story')
def refusal_not_found(context):
    assert context.refusal.code == "not_found" and "'does-not-exist-123' was not found" in context.refusal.message


@when('the editor searches with a page size of five hundred')
def search_too_many(context):
    from papyrus_content.mcp_tools import ToolError
    try:
        call_tool(context.principal, "stories_search", {"query": "x", "limit": 500}, staff=context.staff)
    except ToolError as error:
        context.refusal = error


@then('the refusal is invalid_argument and names the limit field')
def refusal_invalid(context):
    assert context.refusal.code == "invalid_argument" and context.refusal.field == "limit" and "limit" in context.refusal.message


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
                                      "name": "stories_show", "arguments": {"lineageId": "does-not-exist-123"}}, None)


@then('the service answers not_found without any internal detail')
def service_not_found(context):
    assert context.answer["isError"] and context.answer["structuredContent"]["code"] == "not_found"
    assert "arn:" not in context.answer["structuredContent"]["message"] and "Traceback" not in context.answer["structuredContent"]["message"]


# PPY-cda09c, PPY-54a87e, PPY-f02343

@when('the editor searches for a phrase no Story contains')
def search_nothing(context):
    context.result = call_tool(context.principal, "stories_search", {"query": "zzz-no-such-phrase"}, staff=context.staff)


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
        arguments = {"query": "agent", "limit": 1, **({"nextToken": token} if token else {})}
        result = call_tool(context.principal, "stories_search", arguments, staff=context.staff)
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
    context.result = call_tool(context.principal, "stories_search", {"query": "story", "language": language}, staff=context.staff)


@then('only the Spanish translation is listed and its summary names the language')
def only_spanish(context):
    assert [(row["lineageId"], row["language"]) for row in context.result["stories"]] == [("s2", "es-419")]


@when('the editor searches for the Story')
def search_the_story(context):
    context.result = call_tool(context.principal, "stories_search", {"query": "story"}, staff=context.staff)


def reference_row(n, **fields):
    return {"id": f"r{n}-v1", "lineageId": f"r{n}", "versionNumber": 1, "versionState": "current", "title": f"Reference {n}", "sourceUri": f"https://example.org/{n}",
            "curationStatus": "pending", "starRating": 2, "updatedAt": f"2026-12-01T00:{n:02d}:00.000Z", "predictedAcceptProbability": 0.8,
            "predictionDecidedAt": "2026-12-01T00:00:00.000Z", "tenantId": "account", **fields}


@when('the editor searches References for the title in another letter case')
def search_references(context):
    connect_document(context, references=[reference_row(7, title="Zebra Migration"), reference_row(8, title="Zebra elsewhere", tenantId="another-account")], tenant="account")
    context.staff.single_publication = True
    context.staff.client.tenant_id = "account"
    context.result = call_tool(context.principal, "references_search", {"query": "ZEBRA"}, staff=context.staff)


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
    context.result = call_tool(context.principal, "references_search", {"query": "match", "limit": 2}, staff=context.staff)


@then('the result holds two References and a continuation token')
def reference_page(context):
    assert len(context.result["references"]) == 2 and context.result["nextToken"] and context.result["total"] == 3
