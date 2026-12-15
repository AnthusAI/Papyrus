Feature: A Reference with an identifying address is withheld, never a failed deploy render
  A published Story's linked References are shown on its page. A Reference whose address carries a person's identity
  (an email address, a UUID or a site-subject id in its path) is withheld: it is left out of the page, the same way
  the home page leaves it out. Withholding one Reference never stops the Story's other References, the page, or the
  post-deploy render of the whole site from rendering.

  Scenario: A linked Reference whose address carries identity is left out and the render goes on
    Given a published Story with two linked accepted References, one of them at an address that carries identity
    When the site reads the Story's linked References for a render
    Then the render does not fail
    And the Story shows only the Reference with the public address
    And the identifying address is not in anything the render read
