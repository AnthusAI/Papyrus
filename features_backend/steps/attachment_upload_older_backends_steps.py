"""Steps for attachment-upload-older-backends.feature: PapyrusGraphQLAuthoringClient.complete_model_attachment_upload with the
GraphQL transport replaced by a recorder, so the exact document and variables sent are checked."""
from behave import then, when

from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient

ATTACHMENT = {"ownerKind": "Reference", "ownerId": "reference-1", "role": "curation-text", "filename": "curation-text.md",
              "mediaType": "text/markdown", "byteSize": 12}


def finish(context, extra):
    client = PapyrusGraphQLAuthoringClient.__new__(PapyrusGraphQLAuthoringClient)
    sent = []
    client.graphql = lambda document, variables: sent.append((document, variables)) or {"completeModelAttachmentUpload": {"id": "a1"}}
    assert client.complete_model_attachment_upload("upload-1", {**ATTACHMENT, **extra}) == {"id": "a1"}
    context.document, context.variables = sent[0]


@when("an attachment upload is finished without provenance or an operation id")
def step_without(context):
    finish(context, {})


@when("an attachment upload is finished with provenance and an operation id")
def step_with(context):
    context.provenance = {"actorKind": "agent", "executionMode": "interactive"}
    finish(context, {"provenance": context.provenance, "operationId": "op-1"})


@then("the mutation document does not mention StoryActorProvenanceInput, provenance or operationId")
def step_no_provenance(context):
    for word in ("StoryActorProvenanceInput", "provenance", "operationId"):
        assert word not in context.document, word
    assert "provenance" not in context.variables and "operationId" not in context.variables


@then("the document still names the upload, its owner, role, file and size")
def step_core(context):
    for name in ("uploadId", "ownerKind", "ownerId", "role", "filename", "mediaType", "byteSize"):
        assert f"${name}" in context.document and f"{name}: ${name}" in context.document, name
    assert context.variables["uploadId"] == "upload-1" and context.variables["ownerId"] == "reference-1"


@then("the mutation document declares provenance as StoryActorProvenanceInput and operationId as String")
def step_declared(context):
    assert "$provenance: StoryActorProvenanceInput" in context.document
    assert "$operationId: String" in context.document


@then("both are passed to completeModelAttachmentUpload with their values")
def step_passed(context):
    assert "provenance: $provenance" in context.document and "operationId: $operationId" in context.document
    assert context.variables["provenance"] == context.provenance and context.variables["operationId"] == "op-1"
