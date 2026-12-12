Feature: A site finds out at synth, not at deploy, that a function's environment is too big
  Lambda refuses a function whose environment variables, every name and value, total more than 4 KB, and it says so only at
  deploy, minutes into an Amplify build, after which the whole backend stack rolls back. Shipped's deploy of Papyrus 6.1.2 failed
  that way: its content-actions environment measured 4,176 bytes. Two variables had grown it: a JSON list of the private Story
  source tables with their full generated names, and the reader-steering snapshot settings, a JSON copy of the plugin's config.

  Structured settings now travel with the function's code instead. The site backend writes them into the content-actions bundle
  as papyrus_settings.json (each plugin's run-time settings under plugins, the publication's live page prefixes under
  publication), and the environment keeps short names and ids: the private sources are named by model, since the handler reads
  each record's table from its stream. Every synth then measures every function's environment and fails when one is over a
  3,500-byte budget, naming the function and each variable with its size, largest first. Values CloudFormation fills in at deploy
  (generated names, ARNs, URLs) are counted at an estimate for their kind that leans high.

  Scenario: A site with the reader-steering plugin and live page prefixes keeps both out of every environment
    Given a site backend config with the reader-steering plugin and the live page prefix "conversations/"
    When that site backend is synthesized without bundling
    Then the content-actions bundle gets papyrus_settings.json with the reader-steering snapshot settings and the live page prefix
    And no function's environment holds the snapshot settings or the live page prefixes
    And every function's environment in that backend is under the environment budget

  Scenario: content-actions holds the site storage bucket's name once, though the search document lives in that bucket
    # Shipped's deploy of Papyrus 6.7.2 failed the synth check at about 3,519 bytes: every site gained the search document, and
    # content-actions gained the storage bucket's name a third time (PAPYRUS_SEARCH_DOCUMENT_BUCKET, beside PAPYRUS_MEDIA_BUCKET_NAME
    # and papyrusMedia_BUCKET_NAME). It now reads the document's bucket from PAPYRUS_MEDIA_BUCKET_NAME and carries no other copy.
    Given a site backend config with the reader-steering plugin and the live page prefix "conversations/"
    When that site backend is synthesized without bundling
    Then the search document consumer is in that backend
    And the content-actions environment names the storage bucket only as PAPYRUS_MEDIA_BUCKET_NAME

  Scenario: A function under the environment budget synthesizes
    Given a function whose environment holds two short names
    When its stack is synthesized with the environment budget check
    Then the stack synthesizes
    And the environment measures exactly the bytes of its names and values

  Scenario: A function over the environment budget fails the synth and names every variable
    Given a function whose environment holds a 4,000-byte settings blob, a table ARN and a one-letter flag
    When its stack is synthesized with the environment budget check
    Then the synth fails before anything is deployed
    And the error names the function and the 3,500-byte budget
    And the error lists the blob, then the ARN marked as estimated, then the flag, each with its size

  Scenario: Variables an Amplify property override sets count toward the budget
    Given a function whose environment Amplify replaces by a property override holding a 4,000-byte value
    When its stack is synthesized with the environment budget check
    Then the synth fails before anything is deployed
    And the error names the variable the override set

  Scenario: A site whose URL settings are large still fits, and the newsletter function reads the same settings
    # Shipped's deploy of Papyrus 6.18.0 failed the synth check at about 3,629 bytes: the newsletter function held the site's urls block (SITE_URLS_JSON, 1,050 bytes),
    # its lists (LISTS_JSON, 893) and its theme (THEME_JSON, 553). Those variables of any size now travel in the function's bundle as papyrus_environment.json,
    # with the same names and the same text, and the function loads them into its environment at start.
    Given a newsletter site with 200 URL types in its urls settings
    When the newsletter function's environment and bundle are made
    Then the environment holds names and ids only and is under the environment budget
    And the settings as variables would have been over Lambda's 4,096-byte limit
    And the function loads the bundle and reads the same urls, lists and theme
