Feature: An X announcement carries only hashtags that have real activity on X
  A hashtag is only worth posting if people use it. The Story's accepted concepts are an input, in CamelCase, most-used first; they are not a menu.
  The draft proposes up to 8 short hashtags readers would search for. Each is counted on X (its posts in the last 7 days, through Caducus). At most two are
  posted: those with at least 50 posts, the more specific (fewer posts) first, then the shorter. None when no candidate has that much activity, and none when the
  count cannot be had: the post is never held for a hashtag. The candidates, their counts and the choice are recorded on the Delivery's checks.
  Nothing here reaches X or a model: the model, the count and the site are stand-ins.

  Scenario: A Story's hashtags are its accepted concepts, most used first
    Given a Story "story-1" tagged with the accepted concepts "voice-cloning" used by 2 Stories and "newsrooms" used by 5 Stories
    When the hashtags of "story-1" are read
    Then the hashtags are "#Newsrooms" then "#VoiceCloning"

  Scenario: A concept nobody accepted is not a hashtag
    Given a Story "story-1" tagged with the accepted concept "newsrooms" used by 1 Stories
    And "story-1" is also tagged with the concept "half-baked" that is only suggested
    When the hashtags of "story-1" are read
    Then the hashtags are "#Newsrooms"

  Scenario: A name that cannot be a hashtag is left out
    Given a Story "story-1" tagged with the accepted concepts "2026" used by 3 Stories and "newsrooms" used by 1 Stories
    When the hashtags of "story-1" are read
    Then the hashtags are "#Newsrooms"

  Scenario: The model is asked for searchable hashtags and given the Story's concepts as context
    Given the Story's concepts are "#Newsrooms" and "#VoiceCloning"
    And X counts hashtags
    When the announcement prompt is built
    Then the model is asked for at most 8 candidate hashtags
    And the model is given the concepts "#Newsrooms" and "#VoiceCloning" as context, not as choices

  Scenario: A candidate with real activity is posted after the words
    Given X counts hashtags
    And X says "#NewsroomAI" had 1200 posts in the last 7 days
    When the draft proposes the hashtags "NewsroomAI"
    Then the post text ends with "#NewsroomAI"
    And every check passes

  Scenario: At most two hashtags are posted, the more specific first
    Given X counts hashtags
    And X says "#AI" had 90000 posts in the last 7 days
    And X says "#Newsrooms" had 300 posts in the last 7 days
    And X says "#VoiceCloning" had 90 posts in the last 7 days
    When the draft proposes the hashtags "AI", "Newsrooms" and "VoiceCloning"
    Then the post text ends with "#VoiceCloning #Newsrooms"

  Scenario: A hashtag nobody is using is not posted
    Given X counts hashtags
    And X says "#AiAssistedScientificDiscovery" had 3 posts in the last 7 days
    When the draft proposes the hashtags "AiAssistedScientificDiscovery"
    Then the post text has no hashtag
    And every check passes

  Scenario: A hashtag with exactly 50 posts is used and one with 49 is not
    Given X counts hashtags
    And X says "#Fifty" had 50 posts in the last 7 days
    And X says "#FortyNine" had 49 posts in the last 7 days
    When the draft proposes the hashtags "FortyNine" and "Fifty"
    Then the post text ends with "#Fifty"
    And the post text does not contain "#FortyNine"

  Scenario: Equally active hashtags are chosen shortest first
    Given X counts hashtags
    And X says "#Newsroom" had 200 posts in the last 7 days
    And X says "#Press" had 200 posts in the last 7 days
    And X says "#Journalism" had 200 posts in the last 7 days
    When the draft proposes the hashtags "Journalism", "Newsroom" and "Press"
    Then the post text ends with "#Press #Newsroom"

  Scenario: At most 8 candidates are counted, and each only once
    Given X counts hashtags
    When the draft proposes the hashtags "A1", "B1", "C1", "D1", "E1", "F1", "G1", "H1", "I1", "J1" and "a1"
    Then X was asked to count 8 hashtags

  Scenario: Candidates that X would not read as one hashtag are dropped before counting
    Given X counts hashtags
    And X says "#Newsrooms" had 300 posts in the last 7 days
    When the draft proposes the hashtags "two words", "2026", "#Newsrooms" and "ThisHashtagIsFarTooLongToBeSearchedFor"
    Then X was asked to count 1 hashtags
    And the post text ends with "#Newsrooms"

  Scenario: The model's own hashtag in the text fails the draft
    Given X counts hashtags
    When the draft puts "#NewsroomAI" in its text
    Then the check "markup" fails saying "#NewsroomAI"

  Scenario: The candidates, their counts and the choice are recorded on the checks
    Given X counts hashtags
    And X says "#NewsroomAI" had 1200 posts in the last 7 days
    And X says "#Quiet" had 4 posts in the last 7 days
    When the draft proposes the hashtags "NewsroomAI" and "Quiet"
    Then the hashtags check records the candidates "#NewsroomAI" with 1200 and "#Quiet" with 4, the threshold 50 and the choice "#NewsroomAI"

  Scenario: Explaining a Delivery shows its hashtag candidates, their counts and the choice
    Given X counts hashtags
    And X says "#NewsroomAI" had 1200 posts in the last 7 days
    And X says "#Quiet" had 4 posts in the last 7 days
    When the draft proposes the hashtags "NewsroomAI" and "Quiet"
    Then explaining the Delivery written from that draft says "#NewsroomAI (1200), #Quiet (4)" and "chosen: #NewsroomAI"

  Scenario: A count that cannot be had means no hashtag, and the post still passes
    Given X cannot count hashtags because "budget reached"
    When the draft proposes the hashtags "NewsroomAI", "Newsrooms"
    Then the post text has no hashtag
    And every check passes
    And the hashtags check records that counting stopped because "budget reached"
    And X was asked to count 1 hashtags

  Scenario: Where X is not wired no hashtag is asked for or posted
    Given X is not wired
    When the draft proposes the hashtags "NewsroomAI"
    Then the post text has no hashtag
    And the model was told to return no hashtags
    And the checks have no hashtags check

  Scenario: A hashtag that does not fit is left off and the post still passes
    Given X counts hashtags
    And X says "#Newsrooms" had 300 posts in the last 7 days
    When words that leave no room are drafted and the hashtags "Newsrooms" are proposed
    Then the post text has no hashtag
    And every check passes

  Scenario: The words are given room for the longest hashtag allowed, so whichever is chosen fits
    Given X counts hashtags
    When the announcement prompt is built
    Then the weight limit given to the model leaves room for a 24-character hashtag

  Scenario: A draft that is only too long is written once more, told how far over it ran
    Given X is not wired
    And the model's first text is too long and its second is short enough
    When the announcement draft is written
    Then the draft model was asked twice and the second request named the overrun
    And every check passes

  Scenario: A draft that is too long twice is not retried again
    Given X is not wired
    And the model's texts are both too long
    When the announcement draft is written
    Then the draft model was asked two times
    And the check "length" fails saying "Too long for X"

  Scenario: A draft that fails a check other than length is not written again
    Given X is not wired
    And the model writes a hashtag in a short text
    When the announcement draft is written
    Then the draft model was asked one time

  Scenario: A draft whose words say more than the Story is written once more, told which sentences
    Given X is not wired
    And the model's first text overstates the Story and its second keeps the Story's words
    When the announcement draft is written
    Then the draft model was asked twice and the second request named the unsupported sentence
    And every check passes

  Scenario: A redraft does not count a hashtag again
    Given X counts hashtags
    And X says "#NewsroomAI" had 1200 posts in the last 7 days
    And the model's first text is too long and its second is short enough
    And the model proposes the hashtags "NewsroomAI" both times
    When the announcement draft is written
    Then X was asked to count 1 hashtags
