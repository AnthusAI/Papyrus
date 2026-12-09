Feature: The announcements write door runs on what the image service function carries
  The door's operations run in the image service function, whose bundle holds the standard library, boto3, PyYAML and papyrus_content. An operation that reaches for any other
  module stops there with a missing module, which the editor sees as "A permission or storage check could not be made. Nothing was changed." So each operation is run, for a person and
  for an agent (the command line is an agent when an agent runs it), on records the real code made, where an import of anything the function does not carry fails as it fails there.

  Scenario Outline: Every operation the door serves runs without a module the function does not carry
    When the door runs each of its operations as <caller> with only the modules the image service function carries
    Then no operation stops for a missing module

    Examples:
      | caller |
      | person |
      | agent  |
