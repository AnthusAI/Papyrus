Feature: The newsroom screen lists the flags the copy-edit step waits on, and dismisses one with a reason
  The copy-edit step closes only when every flag of the working version's check that asks for a decision (a violation or a review finding of warning or
  error severity) is fixed in a newer checked version or dismissed with a reason (PPY-40e228, PPY-4551d5). The Story's checklist panel shows that list on the
  copy-edit step: the open flags, each with a Dismiss that asks for the reason, and the dismissed flags with their reason, who dismissed them and when. The
  panel reads the flags and dismisses one through the site's content function, which runs the same dismissal as `papyrus guidelines findings dismiss`; the
  person's name comes from their own profile, never from the request. The browser side is checked by `scripts/test-story-checklist-ui.ts copy_edit_flags`
  (square, outlined, full-strength text, phone and desktop, light and dark). Everything here runs on the in-memory backend; nothing calls AWS or a model.

  Background:
    Given a Story at the "copywriting" stage
    And the signed-in editor's newsroom profile is named "Ana Reviewer"
    And a finished check of the current version with the flags "no-hype" and "claims" and "tone"

  Scenario: The screen lists the flags that ask for a decision
    When the signed-in editor opens the copy-edit step's flags
    Then the open flags are "no-hype, claims, tone"
    And no flag is dismissed

  Scenario: Dismissing a flag with a reason moves it to the dismissed list under the person's profile name
    When the signed-in editor dismisses the flag "claims" with the reason "The survey is linked in the third paragraph."
    Then the dismissal succeeded with 2 flags still open
    And the open flags are "no-hype, tone"
    And the dismissed flag "claims" shows the reason "The survey is linked in the third paragraph." by "Ana Reviewer"

  Scenario: A dismissal without a reason is refused and nothing is recorded
    When the signed-in editor dismisses the flag "claims" without a reason
    Then the dismissal was refused saying "needs a reason"
    And the open flags are "no-hype, claims, tone"

  Scenario: A flag the check does not list cannot be dismissed
    When the signed-in editor dismisses the flag "nonsense" with the reason "Because."
    Then the dismissal was refused saying "No finding nonsense"

  Scenario: Someone who is not signed in as a person sees and dismisses nothing
    When a caller who is not a signed-in person opens the copy-edit step's flags
    Then the answer is refused with the code "not-signed-in"
