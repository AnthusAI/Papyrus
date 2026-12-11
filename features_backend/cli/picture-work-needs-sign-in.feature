Feature: Picture work runs on a person's sign-in, never with AWS credentials
  Putting a picture on a Story goes through the site's image door, which admits an editor's sign-in and records the client the person signed in through.
  AWS credentials carry neither, so an operator does picture work signed in, like any editor (Ryan, 2026-12-11, PPY-7ddedb). Every images command and
  stories save-revision-from-files is refused on the AWS lane before anything reaches the site, and the refusal's usage line is how to sign in.
  Docs: docs/operating-without-aws.md (Pictures).

  Scenario: Applying a picture with AWS credentials
    Given the command line is on the AWS lane, as papyrus --auth iam sets it
    When the operator types "images apply candidate-1 --story story-1 --use cover --alt 'A filing cabinet' --version-id v-3", asking for JSON
    Then the refusal is "forbidden" and says picture work runs on a sign-in
    And its usage is "papyrus login <site>"
    And nothing reached the site

  Scenario: Saving a Story with its pictures with AWS credentials
    Given the command line is on the AWS lane, as papyrus --auth iam sets it
    When the operator types "stories save-revision-from-files story-1 --version-id v-3 --reason 'Add the cover' --body 'The story.' --images ./pictures", asking for JSON
    Then the refusal is "forbidden" and says picture work runs on a sign-in
    And its usage is "papyrus login <site>"
    And nothing reached the site

  Scenario: The refusal names the site the run chose
    Given the command line is on the AWS lane, as papyrus --auth iam sets it
    And the run chose the signed-in site "news.example"
    When the operator types "images candidates create --story story-1 --image-type cover-illustration --upload picture-upload-x --ours", asking for JSON
    Then the refusal is "forbidden" and says picture work runs on a sign-in
    And its usage is "papyrus login news.example"

  Scenario: Every picture command is sign-in only and its help says so
    Then every images command and stories save-revision-from-files is marked sign-in only
    And each one's command-line help names papyrus login and says papyrus --auth iam is refused
    And no other command is marked sign-in only

  Scenario: Signed in, the same command is not refused on its lane
    Given the command line is on the signed-in lane
    When the operator types "images candidates show candidate-1", asking for JSON
    Then the answer is not the AWS lane refusal
