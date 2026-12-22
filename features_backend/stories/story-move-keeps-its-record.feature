Feature: Moving a Story on the board keeps everything the Story carries
  A Story's front matter (its sources, cover and authorship), its citation check and its outline marker are kept with its version. An agent that moves the Story to Review, or spikes
  it, changes its stage and nothing else: the text still finds its sources, and the preview still opens. A record that cannot be read is left as it is for a repair, never replaced by
  an empty one.

  Scenario: An agent moves a Story and its sources, citation check and outline are still there
    Given a Story whose version carries front matter, a citation check and an outline
    When an agent moves the Story to another stage and then spikes it
    Then the version still carries all three and both moves

  Scenario: A record that cannot be read is not replaced
    Given a Story whose stored record cannot be read
    When its checklist is brought up to date
    Then the stored record is unchanged
