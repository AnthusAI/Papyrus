Feature: Put a picture on a Story with sign-in only
  An editor, or an agent working for one, puts a candidate picture on a Story as its cover or an inline picture with only a sign-in, from the command line or the hosted tools.
  The picture is copied into the site's media and the Story's next draft version is saved, with the picture's rows, by the image function with the site's own rights. The
  person holds no storage permission, and the hosted tools function holds none either. A stale version changes nothing, a name that holds other content is never overwritten,
  and nothing is ever published.

  Background:
    Given I am signed in as an editor of the site holding no AWS credentials
    And a Story "story-1" with no cover
    And a candidate "c-1" with a dark twin, brought in by upload and marked ours

  Scenario: Set the cover from the hosted tools
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then story-1 has a new draft version whose front matter names the stored cover and its dark picture
    And the files are at "media/assets/4f099da1/" and the version has a MediaAsset row for each
    And the row records origin "upload", me and "mcp"
    And the Story is not published

  Scenario: The command line gives the same result
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    And I run the same apply with "papyrus"
    Then the apply answer equals the hosted answer apart from ids and times
    And the row records origin "upload", me and "cli"

  Scenario: A site that signs the command line and the console in with one client lets its editor apply
    The lane map once refused every sign-in of such a site (Anthus), because nothing told its command line, console and web apart. Applying never publishes, so an editor's
    session on any client may apply; the way in is recorded as "signed-in" and who acted is the declared, verified provenance.
    Given the site signs the command line and the console in with the same client as the web
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" with "papyrus"
    Then story-1 has a new draft version whose front matter names the stored cover and its dark picture
    And the row records origin "upload", me and "signed-in"
    And the Story is not published

  Scenario: On such a site a reader's token still cannot apply
    Given the site signs the command line and the console in with the same client as the web
    When a reader signed in to the site runs "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then the answer is refused and nothing is copied

  Scenario: Change the cover and put the earlier one back
    Given story-1 already has the cover "c-1"
    And a candidate "c-2" with a dark twin of another picture, brought in by upload and marked ours
    When I apply candidate "c-2" as the cover
    Then the new version names c-2's picture and the row records the cover it replaced
    When I run "images unapply" for that picture
    Then a newer version names the earlier cover again

  Scenario: A name that holds other content is numbered and never overwritten
    Given story-1 already has the cover "c-1"
    And a candidate "c-2" named "cover.png" with other content, brought in by upload and marked ours
    When I apply candidate "c-2" as the cover
    Then the new cover is stored as "assets/4f099da1/cover-2.png" and the file "media/assets/4f099da1/cover.png" still holds the first picture

  Scenario: An inline picture keeps its credit
    Given a candidate "c-3" brought in with the credit "Photo: A. Person" and the source "https://example.org/photo"
    When I apply "c-3" with --use inline
    Then the body has an image line with the credit "Photo: A. Person" and the stored path
    And the row records the credit "Photo: A. Person" and the source "https://example.org/photo"

  Scenario: An inline picture goes at the end of the first section, not after the sources
    Given the text of story-1 has an opening, a section "What changed" and a section "Further sources"
    When I apply "c-1" with --use inline
    Then the picture's line is after the opening and before the heading "What changed"

  Scenario: An inline picture can go right below a named heading
    Given the text of story-1 has an opening, a section "What changed" and a section "Further sources"
    When I apply "c-1" with --use inline and the option --after-heading "what changed"
    Then the picture's line is right below the heading "What changed"

  Scenario: An inline picture can go after a numbered paragraph
    Given the text of story-1 has an opening, a section "What changed" and a section "Further sources"
    When I apply "c-1" with --use inline and the option --after-paragraph 3
    Then the picture's line is after the third paragraph

  Scenario: A heading the Story does not have is refused and its headings are listed
    Given the text of story-1 has an opening, a section "What changed" and a section "Further sources"
    When I apply "c-1" with --use inline and the option --after-heading "Nowhere"
    Then the answer is "invalid_argument" and the headings "What changed" and "Further sources" are listed

  Scenario: Our own figure carries no credit
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then the body has no credit

  Scenario: A cover brought in as ours keeps that in the cover record, which the credit checks read
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then the cover record says the picture is ours and keeps no credit

  Scenario: A site that requires dark figures refuses a figure with no dark twin
    Given the site's design system requires a dark picture for every figure
    And a figure "c-5" drawn with no dark twin
    When I run "images apply c-5 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then the answer is "invalid_input" saying a dark picture is needed and nothing is copied

  Scenario: An agent's picture is never human-verified, and says what the site's review setting was
    Given the site's image review is "before_publish"
    When an agent applies c-1
    Then the picture's review state is "unreviewed" and the row records the site's review setting "before_publish"

  Scenario: A person who looked at the picture says so
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart' --reviewed" with "papyrus"
    Then the picture's review state is "human-verified" and the row records who reviewed it

  Scenario: A stale version changes nothing
    When I apply with a version id that is no longer current
    Then the answer is "stale_version" and story-1 has no new version and no new MediaAsset row
    And nothing is copied

  Scenario: A save that loses the race leaves the copied files, and a retry reuses them
    Given another save lands after apply has read the Story
    When I run "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then the answer is "stale_version" and story-1 has no new version and no new MediaAsset row
    And the copied files are still in the site's media and no row points at them
    When I run the apply again with the current version id
    Then the new version uses the same two stored paths and nothing is stored twice

  Scenario: No alt text
    When I apply without --alt
    Then it is refused and nothing is copied

  Scenario: A third-party candidate without a credit cannot be applied
    Given a candidate "c-4" brought in by upload with no credit, as a candidate row made before credits were required
    When I run "images apply c-4 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then the answer is "invalid_input" saying a credit is needed and nothing is copied

  Scenario: A reader's token cannot apply
    When a reader signed in to the site runs "images apply c-1 --story story-1 --use cover --version-id V --alt 'A budget chart'" on the hosted tools
    Then the answer is refused and nothing is copied

  Scenario: The tools function holds no storage rights
    Then the hosted tools function's role allows no write to the media bucket
    And "images apply" is in the commands the site's hosted tools offer
    And the image function's role may write only "media/assets/", the candidate prefix and "topics/" (the topics write door)

  Scenario: The image function may ask whether a media key is free
    A key that is not there answers 403 to a role that cannot list the bucket, so the image function may list the bucket and a free key reads as free.
    Then the image function's role may list the media bucket, so a key that holds nothing answers "not found"
    And the image function's role reads every key apply reads

  Scenario: On a site whose records carry a tenant, the image function reads and writes as that tenant
    Machines on Machines is a dedicated site whose records carry a tenant. Its Stories and candidates are found by slug only through the tenant's own slug index, so an image
    function with no tenant answered "No story in this publication" to a picture from a web address and could not apply a candidate the command line had brought in.
    Given a dedicated site whose records carry the tenant "machines-on-machines"
    Then the site backend builds the image function with that tenant as PAPYRUS_TENANT_ID
    And the image function's own client finds a Story by slug through the tenant's slug index for "machines-on-machines"
