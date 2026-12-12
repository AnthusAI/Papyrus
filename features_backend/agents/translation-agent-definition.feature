Feature: The translation agent is a core agent definition, bound to the site's translation automation
  The engine ships a definition for the standing responsibility "translate": the agent that translates a published Story into one language.
  Since the run gate starts nothing for an automation with no responsibility or a rung of off, and only an agent with a definition
  can be given a rung, translations ran nowhere until this definition existed. Its runs are started by the translation dispatcher, one for each
  LocalizationRequest that becomes wanted, so no change feed and no schedule wakes it and a request is never started twice. It writes an
  unpublished translation version, so its ceiling is draft, and it never publishes. No translation is ever held or failed: the agent revises it until it declares it done. A site's translation automation
  ran before the definitions existed and is named for the site (<site>.story-localize): once a person has adopted it as translate, the deploy
  registers the definition on that automation instead of creating a second one, so the Automation page shows the agent and its rung there.

  Scenario: The engine ships the translation agent definition
    When the engine's core definitions are validated
    Then the set is accepted
    And the core set holds the definition "translate" for the responsibility "translate"
    And the definition "translate" runs the procedure "story.localize" on the tier "work"

  Scenario: The translation dispatcher starts its runs; no feed and no schedule wakes it
    When the engine's core definitions are validated
    Then the definition "translate" is started by the dispatcher "localization"
    And the listener index built from the core definitions names "translate" for no change
    And the definition "translate" names no schedule

  Scenario: Its ceiling is draft and it never publishes
    When the engine's core definitions are validated
    Then every operation of the definition "translate" is named at the lowest rung the operation table allows
    And the highest rung the definition "translate" uses is "draft"
    And the definition "translate" must never "Publish or unpublish a translation or a Story"
    And the definition "translate" must never "Overwrite a block a person corrected"
    And the definition "translate" names no rung, pause, budget or model

  Scenario: A wake names an engine dispatcher that exists
    Given the engine's core definition "translate" for the responsibility "translate"
    And the definition "translate" is started by the dispatcher "newsletter"
    When the definition folders are validated
    Then the refusal names the definition "translate", the line "wakes.dispatcher" and the code "invalid_value"

  Scenario: The deploy registers the definition on the translation automation a person adopted
    Given a site with the automation "news.example.story-localize" that runs the procedure "news.example.story-localize" and is adopted as "translate"
    When the deploy applies the core definition "translate"
    Then the automation "news.example.story-localize" holds the registered definition "translate" at version 1
    And no automation "translate" was created
    And the deploy reports "translate" landing on the automation "news.example.story-localize"
    And the automation "news.example.story-localize" still runs the procedure "news.example.story-localize" and is enabled

  Scenario: Two automations adopted as one responsibility stop the deploy before any write
    Given a site with the automation "news.example.story-localize" that runs the procedure "news.example.story-localize" and is adopted as "translate"
    And the site also has the automation "news.example.story-localize-2" adopted as "translate"
    When the deploy applies the core definition "translate"
    Then the deploy stops naming "news.example.story-localize, news.example.story-localize-2"
    And the deploy wrote nothing

  Scenario: Without an adopted automation the deploy creates a disabled one named for the definition
    Given a site with no automations and no agent policy
    When the deploy applies the core definition "translate"
    Then the automation "translate" exists and is disabled
    And the automation "translate" holds the registered definition "translate" at version 1
