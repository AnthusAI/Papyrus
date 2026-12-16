@backend @concept-tags
Feature: An editor or an agent tags a story or a Reference with an existing concept, and nothing else
  A story or a Reference is tagged with a concept by one edge: `tagged_with`, from the story or Reference to an accepted SemanticNode, current, with
  `provenance` human (a signed-in person) or derived (an agent) and the kind `item.concept` or `reference.concept`. `mentions` stays for text the enrichment
  found, and `related_to` is the tag's older name: rows under it still exist and every reader accepts both until they are migrated. The commands
  `papyrus stories concepts link` and `papyrus references concepts link <id> --concept NAME` (a grammar command, also on the hosted tools), and the agent tool `papyrus_link_concepts`, are the rigid way in: no option or field
  chooses a predicate or a state, a concept is never created, and a name must match exactly (node key, hashtag, or name or alias, ignoring case) or the
  command lists the closest accepted concepts. A tag that already exists in any accepted form is left alone, and a tag a person rejected stays rejected.
  Each concept line says whether it has a public wiki page, because a story shows a concept as a link only once a page exists. `papyrus stories list-link-problems`
  and `papyrus references list-link-problems` list what is not the official shape. Nothing here reaches a real site, login or AWS.

  Background:
    Given a site with a published article "A big story", an accepted Reference, and these concepts: an accepted "Voice Cloning" with a public page, an accepted "Unpublished idea" with none, accepted "Translation" concepts of three kinds, and a rejected "Spam"

  Scenario: An editor tags a story with a concept by hashtag
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "#voice-cloning"
    Then the tagging succeeds and prints "write" for "Voice Cloning" with a public page
    And the story has one current "tagged_with" edge to "editor_concept--voice-cloning", kind "item.concept", provenance "human", added by "Grace Editor"
    And no concept was created

  Scenario: A tag added to a translation attaches to the original's concept edge, which every language reads
    Given the story "big" has a Spanish translation "big--es-419"
    When a signed-in editor "Grace Editor" tags the story "big--es-419" with the concept "#voice-cloning"
    Then the tagging succeeds and prints "write" for "Voice Cloning" with a public page
    And the only story edge is on "item-big" and none is on the translation

  Scenario: A story on a tenant backend is tagged although its stored language group carries the tenant prefix
    Given the site is the tenant backend "machines-on-machines", whose stored language groups carry the tenant prefix
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "#voice-cloning"
    Then the tagging succeeds and prints "write" for "Voice Cloning" with a public page
    And the only story edge is on "item-big" and none is on the translation

  Scenario: A translation on a tenant backend is tagged on its original, found through the prefixed language group
    Given the story "big" has a Spanish translation "big--es-419"
    And the site is the tenant backend "machines-on-machines", whose stored language groups carry the tenant prefix
    When a signed-in editor "Grace Editor" tags the story "big--es-419" with the concept "#voice-cloning"
    Then the tagging succeeds and prints "write" for "Voice Cloning" with a public page
    And the only story edge is on "item-big" and none is on the translation

  Scenario: An editor tags a Reference the same way
    When a signed-in editor "Grace Editor" tags the Reference "reference-a" with "Voice Cloning"
    Then the tagging succeeds and prints "write" for "Voice Cloning" with a public page
    And the Reference has one current "tagged_with" edge, kind "reference.concept"

  Scenario: A concept without a public page is tagged with a plain warning
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "#unpublished"
    Then the tagging succeeds and prints "write" for "Unpublished idea" with no public page
    And it warned that "Unpublished idea" has no published page

  Scenario: A name shared by several kinds lists them and asks for a node key
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "#translation"
    Then the tagging fails naming "task--translation", "concept--translation" and "editor_concept--translation"
    And no tag was written

  Scenario: An unknown name points at the concept search and creates nothing
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "voice cloner"
    Then the tagging fails with "No accepted concept is named"
    And it points at "knowledge concepts search"
    And the tagging read no concept table
    And no concept was created
    And no tag was written

  Scenario: A rejected concept is refused
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "concept--spam"
    Then the tagging fails with "status rejected"
    And no tag was written

  Scenario: Repeating a tag, or a tag that exists under the older name, writes nothing
    Given the story "big" is already tagged with "Voice Cloning" under the older name "related_to"
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "#voice-cloning"
    Then the tagging succeeds and prints "exists" for "Voice Cloning" with a public page
    And the only edge is still the "related_to" one

  Scenario: A tag a person rejected stays rejected
    Given the story "big" has a rejected tag for "Voice Cloning"
    When a signed-in editor "Grace Editor" tags the story "big" with the concept "#voice-cloning"
    Then the tagging succeeds and prints "rejected" for "Voice Cloning" with a public page
    And the edge is still rejected

  Scenario: No option can choose the predicate, the state or a new concept
    When a signed-in editor "Grace Editor" tags the story "big" with "#voice-cloning" passing the option "--predicate mentions"
    Then the tagging fails with "Unknown flag '--predicate'"
    And no tag was written

  Scenario: The audit lists what is not the official shape
    Given the story "big" is already tagged with "Voice Cloning" under the older name "related_to"
    When an editor audits the links of the story "big"
    Then the audit lists the problem "legacy: migrate"

  Scenario: The audit lists a link in the text to one of the site's own Stories that has no id, with the id address
    Given the site addresses its Stories by id under "articles", and "A big story" links to "/articles/a-big-story/" and "/articles/gone-story/"
    When an editor audits the links in the text of the story "big"
    Then the audit has a "text link: no id" finding that names the address "/articles/4e4f510b/a-big-story/"
    And the audit lists the problem "text link: no Story has this slug"
