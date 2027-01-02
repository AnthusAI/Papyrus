Feature: An embedded X post is translated into the language of the page, and the original stays the post's own words
  A card shows the post in the reader's language first, labelled as a translation by AI, with the author's own words one tap away. The translation is kept
  beside the snapshot, made when the Story is saved (or translated into another language), never held up the save, and never read as what the author said:
  the fact check quotes the original.

  Background:
    Given an English Story that embeds the X post 123456 written in Chinese saying "火箭今天成功发射了 @NASA #发射 https://nasa.gov/x 🚀"
    And the translator answers "The rocket launched successfully today @NASA #launch https://nasa.gov/x 🚀" with every handle, hashtag and link as a placeholder

  Scenario: A Chinese post on an English page is translated when the Story is saved
    When the Story is saved
    Then the snapshot of post 123456 keeps the author's text exactly as it was
    And the snapshot holds a translation for "en" by AI whose text reads "The rocket launched successfully today @NASA #发射 https://nasa.gov/x 🚀"
    And the card data for an English page shows the translation and keeps the original one tap away
    And the card data for a Chinese page shows the author's own words with nothing to reveal

  Scenario: The card shows the translation first, labelled, with the original a tap away and no script
    When the Story is saved
    Then the card on an English page shows the translation in English under the label "Translated by AI"
    And the card keeps the author's own words in Chinese inside a closed "Show original" reveal that needs no script
    And the card on a Chinese page shows the author's own words with no label and no reveal

  Scenario: A page in the post's own language needs no translation
    Given the Story is written in "zh-Hans"
    When the Story is saved
    Then the translator was not asked
    And the snapshot of post 123456 holds no translation

  Scenario: The translation is never asked twice for the same words
    Given the Story has been saved with its translation
    When the Story is saved again
    Then the translator was asked 1 time

  Scenario: Changed words on X hide the old translation until it is made again
    Given the Story has been saved with its translation
    When the post's text changes on X and the Story is refreshed with the translator unavailable
    Then the card data for an English page shows the author's own words with nothing to reveal
    And the save says the post has no translation yet

  Scenario: A translation that loses a link or a handle is not kept
    Given the translator answers "The rocket launched" with every handle, hashtag and link as a placeholder
    When the Story is saved
    Then the snapshot of post 123456 holds no translation
    And the save still goes through

  Scenario: A translator that is not available never blocks the save
    Given the translator is not available
    When the Story is saved
    Then the snapshot of post 123456 holds no translation
    And the save still goes through

  Scenario: A person can hide the translation of one post
    Given the Story has been saved with its translation
    When a person hides the translation of post 123456
    Then the card data for an English page shows the author's own words with nothing to reveal

  Scenario Outline: Posts that are not worth translating are shown as they are
    Given an English Story that embeds the X post 123456 written in "<language>" saying "<text>"
    When the Story is saved
    Then the translator was not asked

    Examples:
      | language | text                     |
      | und      | 火箭今天成功发射了       |
      | zh       | https://t.co/x #a @b 🚀 |
      | en       | The rocket launched      |

  Scenario: A quote of the translation is not a quote of the post
    Given the Story has been saved with its translation
    And the Story cites the post with the marker "tweet-123456"
    When the editor checks the citations with the quote "The rocket launched successfully today"
    Then the citation check fails with a finding that the quote is from the AI translation
    And X was not asked while checking

  Scenario: A quote of the author's own words passes
    Given the Story has been saved with its translation
    And the Story cites the post with the marker "tweet-123456"
    When the editor checks the citations with the quote "火箭今天成功发射了"
    Then the citation check passes

  Scenario: A Spanish translation of the Story gets its own translation of the post
    Given the Story has been saved with its translation
    When the Story is translated into "es-419"
    Then the snapshot holds a translation for "es-419" as well as for "en"
    And the card data for a "es-419" page shows the translation and keeps the original one tap away

  Scenario: One save translates only so many posts
    Given a Story that embeds 9 posts in Chinese
    When the Story is saved
    Then the translator was asked 6 times
    And the save says 3 posts have no translation yet
