Feature: Retire a story: its page comes down and its address answers not found
  When two stories are merged into one article, the story that goes away still has public addresses. Papyrus implements no redirect mechanism:
  old links simply stop working. `papyrus stories retire <story>` takes the story down and moves it to the retired stage. It keeps every version and
  records when and by whom. The projection removes the story's pages, and it leaves the listings, the sitemap and the cross-story boilerplate
  check. Nothing is written for its old address, so that address answers not found, and there is no `--redirect-to`. `--dry-run` writes nothing, and
  `--undo` brings the story back and the projection serves its page again.

  Background:
    Given a site with the published stories "old-article" and "merged" in articles and "old-post" in notes

  Scenario: Retiring an article takes its page down and writes no redirect
    When the story "old-article" is retired
    Then the page "articles/old-article.html" no longer exists
    And the old address "/articles/old-article.html" answers not found
    And the incremental site store holds no redirect entry
    And the story "old-article" is in the retired stage and still has its versions
    And the retirement of "old-article" is recorded with the version that was live
    And a fresh projection of everything finds nothing to change

  Scenario: Retiring a post in another folder takes its page down and leaves the article alone
    When the story "old-post" is retired
    Then the page "notes/old-post.html" no longer exists
    And the old address "/notes/old-post.html" answers not found
    And the page "articles/merged.html" is served again

  Scenario: The addresses a story had before it was renamed answer not found too
    Given the story "old-article" was served at an alias "old/first-address" and then renamed to "old-article-renamed"
    When the story "old-article" is retired
    Then the old address "/old/first-address" answers not found
    And the old address "/articles/old-article.html" answers not found
    And the old address "/articles/old-article-renamed.html" answers not found
    And the incremental site store holds no redirect entry

  Scenario: The listings and the sitemap drop the retired story
    When the story "old-article" is retired
    Then the stored pages "index.html" and "articles/index.html" and "sitemap.xml" do not mention "old-article"

  Scenario Outline: A retirement the site cannot honour is refused and writes nothing
    When retiring "<story>" is attempted
    Then the retirement is refused saying "<reason>"
    And no record changed

    Examples:
      | story      | reason          |
      | nowhere    | No story found  |
      | draft-only | never published |

  Scenario: The cross-story boilerplate check ignores a retired story
    Given the story "old-article" is retired
    Then the cross-story boilerplate check does not compare "old-article"

  Scenario: A dry run lists what would change and writes nothing
    When the command "stories retire item-old-article --dry-run" is run
    Then the command printed a line containing "would unpublish"
    And the command printed no redirect line
    And no record changed

  Scenario: A real run prints the changes and no redirect
    When the command "stories retire item-old-article" is run
    Then the command answered that it applied the retirement and names no redirect
    And the story "old-article" is in the retired stage and still has its versions

  Scenario: Retire has no --redirect-to
    When the command "stories retire item-old-article --redirect-to item-merged" is attempted
    Then the command is refused as having an unknown flag "--redirect-to"
    And no record changed

  Scenario: Undo brings the story back and its page is served again
    Given the story "old-article" is retired
    When the retirement of "old-article" is undone
    Then the page "articles/old-article.html" is served again
    And the incremental site store holds no redirect entry
    And the story "old-article" is in the published stage
    And a fresh projection of everything finds nothing to change

  Scenario: Retiring the same story again changes nothing
    Given the story "old-article" is retired
    Then retiring "old-article" again plans no change
