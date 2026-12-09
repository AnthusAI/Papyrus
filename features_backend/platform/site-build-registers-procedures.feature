Feature: A site's build can register the site's own procedures
  A site's Amplify build installs Papyrus with the extra the generated build spec names, then registers the site's
  procedures with `python -m papyrus.site_build seed-required`. Registering a site's own Tactus procedure parses it with tactus,
  so the extra the build installs carries tactus. Distinctive Mark has three site procedures; a build without tactus
  stopped at that step.

  Scenario: The extra the build installs carries what registering procedures needs
    Given the generated build spec and the package's extras
    Then the build spec installs papyrus-newsroom with the markus extra
    And the markus extra requires tactus
    And the newsroom extra requires the same tactus range
