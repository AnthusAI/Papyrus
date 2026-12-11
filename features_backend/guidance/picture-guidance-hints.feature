Feature: Hints lead an agent to the picture guidance before it draws
  Picture guidance differs by kind of picture, by section, by use and by image type: figures have their rules and the site's design system,
  covers and photographs have the visual style of a section and an image type. An agent reading guidance or bringing a picture in is told
  what exists and the exact command for it, and an agent on a site that stores no design system is told never to invent a brand.

  Scenario Outline: The figure guidance says the site has a design system
    Given a site with MCP that stores a design system at version 1
    When an agent sends "<command>" to the papyrus tool for picture guidance
    Then a hint "<id>" of kind "recommended" has the command "papyrus figures rules show --with-design-system"
    And its why says the site has a design system for figures at version 1

    Examples:
      | command            | id                              |
      | figures rules show | figures.rules-show.design-system |
      | figures check      | figures.check.design-system      |

  Scenario Outline: A site with no design system says so and gives no command
    Given a site with MCP that stores no design system
    When an agent sends "<command>" to the papyrus tool for picture guidance
    Then a hint "<id>" of kind "required" has no command
    And its why says never to invent a brand and to use --neutral-default

    Examples:
      | command            | id                                 |
      | figures rules show | figures.rules-show.no-design-system |
      | figures check      | figures.check.no-design-system      |

  Scenario: Asking for the design system with the guidance leaves the hint out
    When the answer to "figures rules show" is built with the design system asked for
    Then no hint names "figures rules show --with-design-system"

  Scenario Outline: Reading the context pack or bringing a picture in names the style that applies
    When the answer to "<command>" is built with <arguments>
    Then a hint "<id>" has the command "<hint command>"
    And its why says "<words>"

    Examples:
      | command                  | arguments                                           | id                                    | hint command                                                             | words                                  |
      | guidelines context show  | the Story "story-1"                                  | guidelines.context-show.image-style   | papyrus images style resolve --story story-1 --use cover                 | differs by section, use and image type |
      | guidelines context show  | the Story "story-1"                                  | guidelines.context-show.figure-rules  | papyrus figures rules show --with-design-system                          | their own rules                        |
      | images uploads create    | a JPEG for the Story "story-1"                       | images.uploads-create.style           | papyrus images style resolve --story story-1 --use cover                 | differs by section and image type      |
      | images candidates create | the Story "story-1" and the image type "cover-photo" | images.candidates-create.style        | papyrus images style resolve --story story-1 --use cover --image-type cover-photo | this image type                 |

  Scenario: The upload hint lists the image type among the flags to add
    When the answer to "images uploads create" is built with a JPEG for the Story "story-1"
    Then the hint "images.uploads-create.style" lists "--image-type" among the flags to add

  Scenario: An SVG upload gets no style hint
    When the answer to "images uploads create" is built with an SVG for the Story "story-1"
    Then no hint is "images.uploads-create.style"

  Scenario Outline: A site with no visual style says so when a candidate is added
    Given a site for candidates that stores no image guidelines
    When an agent adds a candidate picture to the Story "story-1" under the image type "cover-photo"
    Then a hint "<id>" has no command and says not to make up style rules
    And no hint is "images.candidates-create.style"

    Examples:
      | id                                |
      | images.candidates-create.no-style |

  Scenario: A site with a visual style gets the style hint instead
    Given a site for candidates that stores image guidelines
    When an agent adds a candidate picture to the Story "story-1" under the image type "cover-photo"
    Then no hint is "images.candidates-create.no-style"
