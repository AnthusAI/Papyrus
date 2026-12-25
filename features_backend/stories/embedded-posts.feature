Feature: An X post written into a Story is shown as a card the page serves itself
  An editor can put an X post in a Story by writing one line, and the reader gets the post's words, author, date and pictures as part of the page. The
  post is read from X once, when the Story is saved, and kept with the Story, so the page never asks X for anything, a published card does not change
  under the Story, and a post that was deleted later is still shown. When a post cannot be read the page says so plainly instead of breaking, and the
  fact check treats the saved post as a source.

  Background:
    Given a Story whose text embeds the X post 123456 by NASA

  Scenario Outline: Either address of a post names the same post
    When the editor writes the post as "<written>"
    Then the post is 123456 by NASA at "https://x.com/NASA/status/123456"

    Examples:
      | written                                                        |
      | https://x.com/NASA/status/123456                               |
      | https://twitter.com/NASA/status/123456?s=20&t=abc              |
      | https://mobile.twitter.com/NASA/statuses/123456/photo/1        |

  Scenario: An address that is not an X post is refused when the Story is saved
    When the editor saves the text with the line "::tweet{url="https://example.com/NASA/status/123456"}"
    Then the save is refused with the error "tweet-attrs"
    And the refusal says to use "https://x.com/<user>/status/<id>"

  Scenario: The post is read from X once and kept with the Story
    When the Story is saved for the first time
    Then X was asked for the post 1 time
    And the saved front matter holds a snapshot of post 123456 with the text "Hello & welcome nasa.gov/x" and the author "NASA"
    When the Story is saved again with the same text
    And a later version of the Story is saved with a new title
    Then X was asked for the post 1 time
    And the later version holds the same snapshot as the first

  Scenario: A post taken out of the text loses its snapshot
    Given the Story has been saved with its snapshot
    When the editor saves a version whose text no longer embeds the post
    Then the saved front matter holds no snapshot

  Scenario: The pictures of the post become the site's own and the page names X once
    Given the Story has been saved with its snapshot
    When the page is drawn in "en"
    Then the site stored the avatar and the first picture as its own media
    And the saved snapshot names no address on twimg.com
    And the card shows the avatar with the description "Profile picture of NASA" and the picture "A rocket"
    And the page holds no request to x.com, twitter.com or twimg.com except the one "View on X" link
    And the page holds no script and no frame

  Scenario: A post that cannot be read is shown as a plain address and the save says so
    Given X cannot give the post because it is deleted, protected or not available
    When the Story is saved for the first time
    Then the saved front matter holds no snapshot
    And the save carries the warning "tweet-unavailable" and is not refused
    When the page is drawn in "en"
    Then the page holds a plain blockquote that links to "https://x.com/NASA/status/123456"
    And the page shows nothing else from the post

  Scenario: A long post that X gives only the start of is said to be cut short
    X's public service answers a post longer than 280 characters with its start and a mark, and no public service gives the rest. The save keeps the mark and says in
    words where the card stops, so nobody publishes a broken quote without knowing.
    Given X gives only the start of the post, marked as a long post, ending "With AINORO, AI teams can"
    When the Story is saved for the first time
    Then the save carries the warning "tweet-cut-short" and is not refused
    And the warning says the card stops at "With AINORO, AI teams can"

  Scenario: A snapshot saved before the mark was kept is judged by its own text
    Given a saved snapshot of 274 characters with no mark that stops in the middle of a sentence
    When the Story is saved again with the same text
    Then the save carries the warning "tweet-cut-short" and is not refused

  Scenario Outline: A whole post raises no warning
    Given X gives the whole post "<text>"
    When the Story is saved for the first time
    Then the save carries no warning about the post

    Examples:
      | text                                   |
      | Short and unfinished                   |
      | It works. Read more at nasa.gov/launch |

  Scenario: The answer of a save on the hosted tools says the post is cut short
    Given X gives only the start of the post, marked as a long post, ending "With AINORO, AI teams can"
    When an agent saves a Story that embeds the post with "stories save-revision" on the hosted tools
    Then the version is saved and the answer's warnings hold "tweet-cut-short"

  Scenario: The command line's save from files says it too
    Given X gives only the start of the post, marked as a long post, ending "With AINORO, AI teams can"
    When an agent saves a Story that embeds the post with "stories save-revision-from-files" on the command line
    Then the save is done and prints a warning "tweet-cut-short"

  Scenario: Refreshing a long post says it is still cut short
    Given X gives only the start of the post, marked as a long post, ending "With AINORO, AI teams can"
    And the Story has been saved with its snapshot
    When the editor refreshes the post's embeds
    Then the refresh answer's warnings hold "tweet-cut-short"

  Scenario Outline: Only the words around the post are translated
    Given the Story has been saved with its snapshot
    When the page is drawn in "<language>"
    Then the card's link reads "<link>"
    And the post's text still reads "Hello & welcome nasa.gov/x"

    Examples:
      | language | link         |
      | en       | View on X    |
      | es-419   | Ver en X     |
      | zh-Hans  | 在 X 上查看  |

  Scenario: A site can word the link itself
    Given the Story has been saved with its snapshot
    And the site words the link "Abrir en X"
    When the page is drawn in "es-419"
    Then the card's link reads "Abrir en X"

  Scenario: The fact check reads the saved post and never asks X
    Given the Story has been saved with its snapshot
    And the Story cites the post with the marker "tweet-123456"
    When the editor checks the citations with the quote "Hello & welcome nasa.gov/x"
    Then the worklist lists the embedded post 123456 at "https://x.com/NASA/status/123456"
    And the citation check passes
    And X was not asked while checking

  Scenario: A quote that is not in the saved post fails the fact check
    Given the Story has been saved with its snapshot
    And the Story cites the post with the marker "tweet-123456"
    When the editor checks the citations with the quote "The mission landed on the moon"
    Then the citation check fails with a finding about the quote

  Scenario: Refreshing fetches the post again and saves a next version
    Given the Story has been saved with its snapshot
    And X now gives the post the text "Edited words"
    When the editor refreshes the post's embeds
    Then the refresh saved a next version with the reason "refreshed the embedded X posts"
    And the next version's snapshot of post 123456 has the text "Edited words"

  Scenario: A failed refresh keeps the snapshot that was good
    Given the Story has been saved with its snapshot
    And X cannot give the post because it is deleted, protected or not available
    When the editor refreshes the post's embeds
    Then the refresh saved no version
    And the Story still holds the snapshot with the text "Hello & welcome nasa.gov/x"

  Scenario: Refreshing a post the Story does not embed is refused
    Given the Story has been saved with its snapshot
    When the editor refreshes the post "999"
    Then the refresh is refused with "unknown-post"

  Rule: A site with a connected X account can read what X's public service does not give
    X's public service can refuse a post, and it gives only the start of a long one. A site that has connected its own X account may read the post through X's paid service
    instead. This is optional: a site with no connected account embeds posts exactly as before. X charges the site once for each read, never for a reader's visit, and a site
    has an allowance for it that is separate from what it may spend on announcing its Stories.

    Scenario: A post the public service refuses is read through the site's own account
      Given X's public service refuses the post
      And the site has a connected X account
      When an editor saves the Story on the site
      Then the saved card holds the text "Hello & welcome nasa.gov/x" by "NASA" and the picture "A rocket"
      And the save carries no warning about the post
      And the site's account read the post 1 time and reserved $0.015

    Scenario: The saved card is not paid for again
      Given X's public service refuses the post
      And the site has a connected X account
      When an editor saves the Story on the site
      And an editor saves the Story on the site again
      Then the site's account read the post 1 time and reserved $0.015

    Scenario: A post the public service gives is free
      Given the site has a connected X account
      When an editor saves the Story on the site
      Then the saved card holds the text "Hello & welcome nasa.gov/x" by "NASA" and the picture "A rocket"
      And the site's account read nothing

    Scenario: A post that is gone is not paid for
      Given X's public service says the post is gone
      And the site has a connected X account
      When an editor saves the Story on the site
      Then the save carries the warning "tweet-unavailable" and is not refused
      And the site's account read nothing

    Scenario: A long post is kept whole
      Given X gives only the start of the post, marked as a long post, ending "With AINORO, AI teams can"
      And the site has a connected X account that reads the whole post "With AINORO, AI teams can run a lab from anywhere."
      When an editor saves the Story on the site
      Then the saved card holds the text "With AINORO, AI teams can run a lab from anywhere." by "NASA" and the picture "A rocket"
      And the save carries no warning about the post

    Scenario: A long post is still cut short when the site's account cannot read it
      Given X gives only the start of the post, marked as a long post, ending "With AINORO, AI teams can"
      And the site has a connected X account
      And the site's allowance for embedded posts is used up
      When an editor saves the Story on the site
      Then the save carries the warning "tweet-cut-short" and is not refused

    Scenario: A site with no connected account is unchanged
      Given X's public service refuses the post
      And the site has no connected X account
      When an editor saves the Story on the site
      Then the save carries the warning "tweet-unavailable" and is not refused
      And the site's account read nothing

    Scenario: The allowance stops the reads and the save goes on
      Given X's public service refuses the post
      And the site has a connected X account
      And the site's allowance for embedded posts is used up
      When an editor saves the Story on the site
      Then the save carries the warning "tweet-unavailable" and is not refused
      And the site's account read nothing

    Scenario: A protected post is never shown, even when the site's account may read it
      Given X's public service refuses the post
      And the site has a connected X account
      And NASA has made its posts protected
      When an editor saves the Story on the site
      Then the save carries the warning "tweet-unavailable" and is not refused
      And the saved front matter holds no snapshot
