@backend @stories @guidance @related-content
Feature: Linking one Story to another means an inline hyperlink and a stored relation
  Ryan (2026-12-13): "link" means the other Story is worked into the copy with a literal hyperlink, built from its public address and never a slug, and the two Stories are
  associated with a relation. Every place that tells a person or agent to link must require both. The related_content step is measured from the stored relations (it needs at least one linked Story and one linked Reference); nothing yet reads the copy to check each hyperlink.

  Scenario: The related_content checklist step asks for both
    When I read the "related_content" step of the Story procedure
    Then the step text requires an inline hyperlink in the copy and the stored relation

  Scenario: The skills and guides require both
    Then the "copywriting" skill, the associations reference, the review-associations skill and the "publish" guide each require the hyperlink and the relation
