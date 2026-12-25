Feature: An agent with only the connector makes a picture
  `images generate` runs over the hosted papyrus_write tool although the tools function holds no provider key and stops at 25 seconds. The call does every refusal itself
  (no approved model, spending not approved, a spending ceiling, a model whose provider has no key on the site, the style's rules) before anything is recorded or queued.
  Otherwise it records the round with its pictures running, puts one wake on the site's wake queue and answers at once with the round id. The site's background runner
  reads the provider's key itself and makes the pictures with the same code the command line uses. A round never stays running: a failure, a runner that dies and a wake
  nobody picks up each end the picture failed with a reason, a picture whose making began is never made again, and a repeated request id or a wake delivered twice never
  pays twice. The specs run the tools function's handler with a fake provider, an in-memory store and a recording wake queue: no network and no AWS.

  Scenario: The request answers at once and the runner makes the picture
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    Then the answer gives a round id and its one picture is "running"
    And one wake for that round is on the site's queue and the provider was not called
    And the wake names the parameter that holds the "openai" key and not the key
    When the site's runner picks up the wake
    Then the agent listing the round sees its picture "ready" and the round done
    And the picture's cost is recorded from the tokens the provider reported and is in the day's spend

  Scenario: Spending that is not approved is refused before anything is queued
    Given a site whose tools hand image rounds to the runner but do not approve spending on "gpt-image-2.5-flare"
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    Then the agent is refused with "generation_not_configured" because "spend_not_approved"
    And nothing was recorded and no wake was sent

  Scenario: A site with no approved model is refused before anything is queued
    Given a site whose tools hand image rounds to the runner and have no approved image model
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    Then the agent is refused with "generation_not_configured" because "no_models"
    And nothing was recorded and no wake was sent

  Scenario: A day's ceiling that is already reached is refused before anything is queued
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare" with a daily ceiling of 0.04 dollars
    And 0.05 dollars were already spent today
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    Then the agent is refused with "spend_ceiling_exceeded"
    And nothing was recorded and no wake was sent

  Scenario: The site's AI budget has no room for the round, so no picture is made and each says why
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    And the site's AI budget is 5 dollars a month and 4.90 dollars of it are spent
    When the agent asks to generate a cover picture with the brief "A flooded street"
    And the site's runner picks up the wake
    Then no provider was asked for a picture
    And every picture of the round failed with "spend_ceiling_exceeded", saying "would be exceeded" and "nothing was spent"

  Scenario: A round's cost is added to the site's AI budget once
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    And the site's AI budget is 5 dollars a month and 1.00 dollars of it are spent
    When the agent asks to generate a cover picture with the brief "A flooded street"
    And the site's runner picks up the wake
    And the queue delivers the wake a second time
    Then the site's AI budget shows 1.03032 dollars spent and nothing set aside

  Scenario: A model whose provider has no key on the site is refused before anything is queued
    Given a site whose tools hand image rounds to the runner and approve spending on a "gemini" model "gemini-image"
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    Then the agent is refused with "generation_not_configured" because "provider_unavailable"
    And nothing was recorded and no wake was sent

  Scenario: The style's rules are checked before anything is queued
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    When the agent asks to generate an inline picture with no image type
    Then the agent is refused with "image_type_required"
    And nothing was recorded and no wake was sent

  Scenario: A provider failure ends the picture failed with the reason
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    And the provider answers 500
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    And the site's runner picks up the wake
    Then the agent listing the round sees its picture failed with the error "provider_failed" and the round done

  Scenario: A runner that dies never makes, or charges for, the same picture twice
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    When the agent asks to generate 2 cover pictures with the brief "A locked filing cabinet"
    And the site's runner dies while the first picture is being made
    And the queue delivers the wake a second time
    Then the agent listing the round sees picture 1 "failed" with the error "runner_stopped" and picture 2 "ready"
    And the provider was called 2 times in all

  Scenario: A round nobody picks up ends failed and not running
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    And the round has waited longer than the queue keeps a wake
    Then the agent listing the round sees its picture failed with the error "timed_out" and the round done

  Scenario: A repeated request id gives the first round and sends nothing more
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    When the agent asks, as request "same", to generate a cover picture with the brief "A locked filing cabinet"
    And the agent asks, as request "same", to generate a cover picture with the brief "A locked filing cabinet"
    Then both answers give the same round id
    And one wake for that round is on the site's queue and the provider was not called

  Scenario: A wake delivered twice makes the picture once
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    And the site's runner picks up the wake
    And the queue delivers the wake a second time
    Then the provider was called 1 times in all

  Scenario: A round that cannot be handed to the runner ends failed at once
    Given a site whose tools hand image rounds to the runner and approve spending on "gpt-image-2.5-flare"
    And the site's wake queue refuses messages
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    Then the agent is refused with "service_unavailable"
    And the only round recorded has its picture "failed" with the error "service_unavailable"

  Scenario: A site whose tools are not wired for rounds does not offer the command
    Given a site whose tools are not wired for image rounds
    When the agent asks to generate a cover picture with the brief "A locked filing cabinet"
    Then the agent is refused with "unavailable"
