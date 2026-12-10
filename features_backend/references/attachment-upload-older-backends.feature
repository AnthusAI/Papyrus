Feature: Finishing an attachment upload works on a site whose backend predates story provenance
  Story provenance (2026-12-08, #2273) added two optional arguments to completeModelAttachmentUpload: `provenance`
  (of type StoryActorProvenanceInput) and `operationId`. The client's mutation declared both on every call, sent or
  not. AppSync validates the whole document, so on a site backend older than that change (Distinctive Mark and
  Shipped ran 5.170.0 on 2026-12-10) every upload was refused with "Unknown type StoryActorProvenanceInput",
  although the call sent no provenance. The monitoring router hit it on every delivery: the Reference was created,
  and copying the item's curation card onto it failed (18 of 20 TTAB deliveries, 113 of 119 Hugging Face
  deliveries in the 2026-12-10 manual run). The mutation now declares an optional argument only when the call
  sends it, so a call without provenance works on any backend, and a call with provenance still records it.

  Scenario: An upload without provenance names no provenance type
    When an attachment upload is finished without provenance or an operation id
    Then the mutation document does not mention StoryActorProvenanceInput, provenance or operationId
    And the document still names the upload, its owner, role, file and size

  Scenario: An upload with provenance still sends it
    When an attachment upload is finished with provenance and an operation id
    Then the mutation document declares provenance as StoryActorProvenanceInput and operationId as String
    And both are passed to completeModelAttachmentUpload with their values
