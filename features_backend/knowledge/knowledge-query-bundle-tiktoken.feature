Feature: The knowledge-query function ships tiktoken and its encoding
  The deployed knowledge-query function counts tokens exactly with tiktoken and stops
  when it cannot, with no approximate count to fall back on. So the function's bundle
  has to carry the tiktoken library and the encoding file it loads, because a Lambda
  cannot download the file when it starts. Semantic search on a site fails with
  "No module named 'tiktoken'" when the bundle lacks either one.

  Scenario: The bundle installs tiktoken however it is built
    Given the knowledge-query function's bundle definition
    Then its requirements name tiktoken in the range the package declares
    And the package-mode, checkout-mode and Docker bundles all install those requirements

  Scenario: The encoding file travels inside the bundled package
    Given the knowledge-query function's bundle definition
    Then the package the bundle copies holds the o200k_base encoding file under tiktoken's cache name
    And that file is committed, not ignored

  Scenario: The function counts tokens with no network
    Given the knowledge-query function's bundle definition
    And the function tells tiktoken to read its encoding from the bundled directory
    When a fresh process counts tokens with every outbound request refused
    Then the count is made with the o200k_base encoding
