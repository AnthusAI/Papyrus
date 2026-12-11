Feature: A person requires native covers at a terminal, checked against what the site's backend reports
  The console's "Require the Story cover on single X posts" setting is also a flag of `papyrus announcements settings update` and `settings check`:
  `--require-native-image`. Whether the sender can upload a cover is what the site's backend reports in its X status (`capabilities.nativeImageUpload`,
  read from the Caducus installed where the posts are sent), never what the caller's own install has (PPY-dc0ae8). The setting is refused until the connected
  account has the permission to upload media and the price list holds a mediaUpload price. Messages and help name the commands as they are typed today.

  Background:
    Given a site whose quality floor is 3 stars
    And the announcement commands run against the site's backend
    And the announcement settings are saved for the account "mom" in Dry run at 5 stars
    And the caller's own install has no Caducus

  Scenario: The check passes when the backend reports cover uploads, the account may upload media and the price is set
    Given the backend's X status reports native cover uploads for an account with the permission to upload media
    And the price list holds a mediaUpload price
    When a person types "papyrus announcements settings check --require-native-image"
    Then the announcement command succeeds
    And the checked settings require a native cover
    And the saved settings still do not require a native cover

  Scenario: Saving it from the command line turns it on
    Given the backend's X status reports native cover uploads for an account with the permission to upload media
    And the price list holds a mediaUpload price
    When a person types "papyrus announcements settings update --require-native-image"
    Then the announcement command succeeds
    And the saved settings require a native cover

  Scenario: The backend's sender cannot upload covers
    Given the backend's X status reports no native cover uploads for an account with the permission to upload media
    And the price list holds a mediaUpload price
    When a person types "papyrus announcements settings check --require-native-image"
    Then the announcement command is refused with "cannot attach required native cover images"

  Scenario: The account was connected without the permission to upload media
    Given the backend's X status reports native cover uploads for an account without the permission to upload media
    And the price list holds a mediaUpload price
    When a person types "papyrus announcements settings check --require-native-image"
    Then the announcement command is refused with "permission to upload media"

  Scenario: Showing a single post as a thread names the command that saves its words
    When a person asks to show a single-post Delivery as a thread
    Then the thread refusal says "its words are saved with papyrus announcements save-revision"

  Scenario: The help of every announcement command names the commands as they are typed today
    Then every hyphenated word in the help of the announcement commands is one of their command words, or the ordinary words "signed-in" and "most-used"
