Feature: Star ratings set how prominently an index page shows a Story, and for how long; ranking only sorts
  Ryan's rule (2026-12-09) is a department-store display window. Ranking (the time buckets and stars of standard-story-star-ranking.feature) only decides the
  ORDER of the plain cards. The editors' private star ratings decide PROMINENCE and DWELL: a five-star Story takes a lead slot (the largest), a four-star Story
  takes a feature slot (the middle one), and each does so only while it is inside its dwell window, counted in whole UTC days from the day it was published to
  the day of the projection (five stars 21 days and four stars 7 days unless the site says otherwise). Three stars, no rating, two stars and one star are a
  minimum card, always; a missing rating is never a number, so it can never rank itself into a slot.

  Each block has slots (home, group, sectionFront and listing, each with lead, feature and stream rows). Lead slots take the in-dwell five-star Stories, newest
  first. Feature slots take the five-star Stories that found no lead slot and then the in-dwell four-star Stories. A four-star Story never takes a lead slot.
  Whatever finds no slot is a minimum card and keeps its ranked place in the stream, which is every other Story in the existing ranking order, with the
  featured Stories removed so nothing shows twice. Equal Stories go to the newest date, the newest update, the slug and the item id.

  The row planner packs the lead, the features and the stream into rows, never more than three across: a lead spans two columns and two rows with the next two
  stream cards stacked beside it; a feature spans two columns with one stream card beside it, mirrored on every second feature row; a featured Story with no
  stream card left to fill beside it is a solo anchor; the stream is whole rows of three, trimmed to a multiple of six where it can be, else two and two. The
  planner is pure and runs on the server, so the plan is exact. The stars are private and appear in no plan: the planner is given Stories, never ratings.

  A site with no ratings, or whose prominence mode is "position", features nothing and its list is exactly what it was.

  Scenario: A five-star Story keeps the lead while newer three-star Stories arrive
    Given the ranked Stories for prominence are
      | slug       | stars | days old |
      | newer-one  | 3     | 0        |
      | newer-two  | 3     | 1        |
      | star       | 5     | 14       |
      | plain      |       | 3        |
    When the "home" block is chosen for prominence
    Then the lead is "star"
    And the stream is "newer-one", "newer-two", "plain"

  Scenario: When the dwell ends the five-star Story drops to a minimum card at its ranked place
    Given the ranked Stories for prominence are
      | slug       | stars | days old |
      | first      |       | 0        |
      | star       | 5     | 22       |
      | last       | 3     | 5        |
    When the "home" block is chosen for prominence
    Then nothing is featured
    And the stream is "first", "star", "last"

  Scenario: The last day of the window still counts and the next day does not
    Given the ranked Stories for prominence are
      | slug       | stars | days old |
      | five-in    | 5     | 21       |
      | five-out   | 5     | 22       |
      | four-in    | 4     | 7        |
      | four-out   | 4     | 8        |
    When the "home" block is chosen for prominence
    Then the lead is "five-in"
    And the features are "four-in"
    And the stream is "five-out", "four-out"

  Scenario: A four-star Story is featured for a shorter time than a five-star Story
    Given the ranked Stories for prominence are
      | slug  | stars | days old |
      | five  | 5     | 10       |
      | four  | 4     | 10       |
    When the "home" block is chosen for prominence
    Then the lead is "five"
    And the features are nothing
    And the stream is "four"

  Scenario: Unrated, three, two and one star Stories are never above a minimum card
    Given the ranked Stories for prominence are
      | slug    | stars | days old |
      | unrated |       | 0        |
      | three   | 3     | 0        |
      | two     | 2     | 0        |
      | one     | 1     | 0        |
    When the "home" block is chosen for prominence
    Then nothing is featured
    And the whole ranked list is still the stream

  Scenario: The dwell windows come from the site's settings
    Given the prominence settings are
      """
      {"dwellDays": {"5": 30, "4": 2}}
      """
    And the ranked Stories for prominence are
      | slug  | stars | days old |
      | five  | 5     | 29       |
      | four  | 4     | 3        |
    When the "home" block is chosen for prominence
    Then the lead is "five"
    And the stream is "four"

  Scenario: Two five-star Stories in the window with one lead slot, the newer leads and the other takes a feature slot
    Given the ranked Stories for prominence are
      | slug      | stars | days old |
      | older-five| 5     | 10       |
      | newer-five| 5     | 2        |
      | plain     |       | 1        |
    When the "home" block is chosen for prominence
    Then the lead is "newer-five"
    And the features are "older-five"
    And the stream is "plain"

  Scenario: A four-star Story never takes a lead slot, even when no five-star Story is in the window
    Given the prominence settings are
      """
      {"slots": {"home": {"lead": 1, "feature": 0}}}
      """
    And the ranked Stories for prominence are
      | slug | stars | days old |
      | four | 4     | 0        |
    When the "home" block is chosen for prominence
    Then nothing is featured
    And the stream is "four"

  Scenario: Three four-star Stories and two feature slots, the oldest overflows to the stream
    Given the ranked Stories for prominence are
      | slug  | stars | days old |
      | oldest| 4     | 5        |
      | middle| 4     | 3        |
      | newest| 4     | 1        |
    When the "home" block is chosen for prominence
    Then the features are "newest", "middle"
    And the stream is "oldest"

  Scenario: Leftover five-star Stories take feature slots before four-star Stories
    Given the ranked Stories for prominence are
      | slug   | stars | days old |
      | five-a | 5     | 6        |
      | five-b | 5     | 4        |
      | four   | 4     | 0        |
    When the "home" block is chosen for prominence
    Then the lead is "five-b"
    And the features are "five-a", "four"

  Scenario: Equal dates go to the newest update, then the slug, then the item id
    Given the prominence settings are
      """
      {"slots": {"home": {"lead": 4, "feature": 0}}}
      """
    And the ranked Stories for prominence are
      | slug | item id | stars | days old | updated              |
      | b    | 2       | 5     | 3        | 2026-12-06T10:00:00Z |
      | a    | 9       | 5     | 3        | 2026-12-06T10:00:00Z |
      | c    | 1       | 5     | 3        | 2026-12-06T11:00:00Z |
      | a    | 3       | 5     | 3        | 2026-12-06T10:00:00Z |
    When the "home" block is chosen for prominence
    Then the lead is "c", "a", "a", "b"

  Scenario: The stream keeps the ranked order with the featured Stories removed
    Given the ranked Stories for prominence are
      | slug    | stars | days old |
      | first   | 3     | 0        |
      | lead    | 5     | 5        |
      | second  |       | 1        |
      | feature | 4     | 2        |
      | third   | 2     | 2        |
    When the "home" block is chosen for prominence
    Then the lead is "lead"
    And the features are "feature"
    And the stream is "first", "second", "third"

  Scenario: A site with no ratings features nothing and its list is unchanged
    Given the ranked Stories for prominence are
      | slug | stars | days old |
      | a    |       | 0        |
      | b    |       | 1        |
      | c    |       | 2        |
    When the "home" block is chosen for prominence
    Then nothing is featured
    And the whole ranked list is still the stream

  Scenario: Position mode keeps today's layout even when Stories are rated
    Given the prominence settings are
      """
      {"mode": "position"}
      """
    And the ranked Stories for prominence are
      | slug | stars | days old |
      | a    | 5     | 0        |
      | b    | 4     | 0        |
    When the "home" block is chosen for prominence
    Then nothing is featured
    And the whole ranked list is still the stream

  Scenario: With no featured Story the stream is an even grid of three across
    Given the ranked Stories for prominence are
      | slug | stars | days old |
      | s1   |       | 0        |
      | s2   |       | 0        |
      | s3   |       | 0        |
      | s4   |       | 0        |
      | s5   |       | 0        |
      | s6   |       | 0        |
    When the rows are planned for the "home" block
    Then the planned rows are
      | row    | cards      |
      | stream | s1, s2, s3 |
      | stream | s4, s5, s6 |
    And the reading order is "s1", "s2", "s3", "s4", "s5", "s6"

  Scenario: A lead spans two columns and two rows with two stream cards stacked beside it, then the features mirror
    Given the ranked Stories for prominence are
      | slug  | stars | days old |
      | s1    |       | 0        |
      | s2    |       | 0        |
      | s3    |       | 0        |
      | s4    |       | 0        |
      | s5    |       | 0        |
      | s6    |       | 0        |
      | s7    |       | 0        |
      | lead  | 5     | 1        |
      | feat1 | 4     | 1        |
      | feat2 | 4     | 2        |
    When the rows are planned for the "home" block
    Then the planned rows are
      | row     | cards          | drawn    |
      | lead    | lead, s1, s2   |          |
      | feature | feat1, s3      |          |
      | feature | feat2, s4      | mirrored |
      | stream  | s5, s6, s7     |          |
    And the reading order is "lead", "s1", "s2", "feat1", "s3", "feat2", "s4", "s5", "s6", "s7"
    And no row has more than 3 cards across

  Scenario: A lead with one stream card left goes solo and the card stays in the stream
    Given the ranked Stories for prominence are
      | slug | stars | days old |
      | s1   |       | 0        |
      | lead | 5     | 1        |
    When the rows are planned for the "home" block
    Then the planned rows are
      | row    | cards |
      | solo   | lead  |
      | stream | s1    |

  Scenario: A feature with no stream card left to fill beside it is a solo anchor
    Given the ranked Stories for prominence are
      | slug  | stars | days old |
      | s1    |       | 0        |
      | feat1 | 4     | 1        |
      | feat2 | 4     | 2        |
    When the rows are planned for the "home" block
    Then the planned rows are
      | row     | cards     |
      | feature | feat1, s1 |
      | solo    | feat2     |

  Scenario: Four stream cards are two and two
    Given the ranked Stories for prominence are
      | slug | stars | days old |
      | s1   |       | 0        |
      | s2   |       | 0        |
      | s3   |       | 0        |
      | s4   |       | 0        |
    When the rows are planned for the "home" block
    Then the planned rows are
      | row    | cards  |
      | stream | s1, s2 |
      | stream | s3, s4 |

  Scenario: Eight stream cards are trimmed to six and the other two are not placed
    Given the ranked Stories for prominence are
      | slug | stars | days old |
      | s1   |       | 0        |
      | s2   |       | 0        |
      | s3   |       | 0        |
      | s4   |       | 0        |
      | s5   |       | 0        |
      | s6   |       | 0        |
      | s7   |       | 0        |
      | s8   |       | 0        |
    When the rows are planned for the "home" block
    Then the planned rows are
      | row    | cards      |
      | stream | s1, s2, s3 |
      | stream | s4, s5, s6 |
    And the unplaced stream cards are "s7", "s8"

  Scenario: A block's stream rows cap its stream
    Given the prominence settings are
      """
      {"slots": {"group": {"lead": 0, "feature": 0, "streamRows": 1}}}
      """
    And the ranked Stories for prominence are
      | slug | stars | days old |
      | s1   |       | 0        |
      | s2   |       | 0        |
      | s3   |       | 0        |
      | s4   |       | 0        |
    When the rows are planned for the "group" block
    Then the planned rows are
      | row    | cards      |
      | stream | s1, s2, s3 |
    And the unplaced stream cards are "s4"
    And no row has more than 3 cards across

  Scenario: A site that sets no prominence gets the defaults
    Given the ranked Stories for prominence are
      | slug | stars | days old |
      | s1   |       | 0        |
    When the prominence settings are read
    Then the prominence settings are accepted
    And the dwell windows are 21 days for five stars and 7 days for four stars
    And the "home" block has 1 lead, 2 feature and unlimited stream rows
    And the "group" block has 1 lead, 1 feature and 1 stream rows
    And the "sectionFront" block has 1 lead, 2 feature and 3 stream rows
    And the "listing" block has 1 lead, 2 feature and 4 stream rows
    And the mode is signals and there are at most 3 columns

  Scenario: A key left out takes its default and a key written is used
    Given the prominence settings are
      """
      {"mode": "position", "dwellDays": {"4": 3}, "slots": {"home": {"feature": 0}}}
      """
    When the prominence settings are read
    Then the prominence settings are accepted
    And the dwell windows are 21 days for five stars and 3 days for four stars
    And the "home" block has 1 lead, 0 feature and unlimited stream rows
    And the "listing" block has 1 lead, 2 feature and 4 stream rows
    And the mode is position and there are at most 3 columns

  Scenario: A five-star window shorter than the four-star window is refused naming the key
    Given the prominence settings are
      """
      {"dwellDays": {"5": 3, "4": 7}}
      """
    When the prominence settings are read
    Then the prominence settings are refused naming "listings.prominence.dwellDays.5"

  Scenario: A dwell that is not a whole number of days is refused naming the key
    Given the prominence settings are
      """
      {"dwellDays": {"4": 1.5}}
      """
    When the prominence settings are read
    Then the prominence settings are refused naming "listings.prominence.dwellDays.4"

  Scenario: A negative slot count is refused naming the key
    Given the prominence settings are
      """
      {"slots": {"sectionFront": {"lead": -1}}}
      """
    When the prominence settings are read
    Then the prominence settings are refused naming "listings.prominence.slots.sectionFront.lead"

  Scenario: An unknown block kind is refused naming the key
    Given the prominence settings are
      """
      {"slots": {"footer": {"lead": 1}}}
      """
    When the prominence settings are read
    Then the prominence settings are refused naming "listings.prominence.slots"

  Scenario: An unknown mode is refused naming the key
    Given the prominence settings are
      """
      {"mode": "stars"}
      """
    When the prominence settings are read
    Then the prominence settings are refused naming "listings.prominence.mode"

  Scenario: More than three columns is refused naming the key
    Given the prominence settings are
      """
      {"maxColumns": 4}
      """
    When the prominence settings are read
    Then the prominence settings are refused naming "listings.prominence.maxColumns"
