Feature: An approval-required refusal says who decides and how to see the answer
  When the publish gate holds an agent's change for a person (an agent's change to a live Story, or a site that needs a person's approval), the
  refusal names the review request it filed. Its hints say that a person approves it in the Notification Center and what approving does, and give
  the command that reads the request later. They never tell the agent to publish again: nothing public changed, and the request stands.

  Scenario Outline: The refusal's hints name the request and what approving it does
    Given the publish gate refused an agent's "<command>" with review request "rr-publish-1" for version 3 to <action>
    Then the hint "<id>" of kind "<kind>" says "<words>"

    Examples:
      | command           | action    | id                      | kind     | words                                                           |
      | stories publish   | publish   | stories.approval.person | required | approves review request rr-publish-1 in the Notification Center |
      | stories publish   | publish   | stories.approval.person | required | approving it publishes version 3                                |
      | stories unpublish | unpublish | stories.approval.person | required | approving it takes the page down                                |
      | stories publish   | publish   | stories.approval.watch  | related  | papyrus reviews show rr-publish-1                               |

  Scenario: A refusal with no review request carries no approval hint
    Given the publish gate refused an agent's "stories publish" with no review request
    Then no hint names an approval
