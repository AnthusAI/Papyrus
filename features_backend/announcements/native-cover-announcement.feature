Feature: A publication can require its Story cover on the X post
  An administrator can require each automated single-Story announcement to carry a validated cover as a native image. This stops a missing or broken cover from silently becoming text-only.

  Background:
    Given the installed Caducus transport supports native covers

  Scenario: Native covers stay disabled until upload permission and price are configured
    Given an X account connected without media upload permission
    When the administrator enables required native covers with a configured price
    Then Papyrus refuses the setting and explains that the permission to upload media is needed
    And the existing setting remains disabled

  Scenario: A connection made before X renamed the media scope still allows native covers
    Given an X account connected with the legacy media.write permission
    When the administrator enables required native covers with a configured price
    Then the setting requires a native cover for each automated single-Story announcement
    And the configured upload price is saved

  Scenario: An administrator enables native covers after the account grants upload permission
    Given an X account connected with media upload permission
    When the administrator enables required native covers with a configured price
    Then the setting requires a native cover for each automated single-Story announcement
    And the configured upload price is saved
