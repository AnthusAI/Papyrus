Feature: The budget alert address is typed at apply time
  The account budget stack (infra/account/stacks/budget.yaml) takes the alert address as a NoEcho parameter that the operator types at apply
  time into an environment variable, so no person has to make an SSM parameter by hand and the address is never in Git, on the board or
  printed. A later apply keeps the stored value. These scenarios are checked by
  procedures/newsroom/tests/test_account_budget_address.py.

  Scenario: The address is a NoEcho parameter
    Given the account budget stack
    Then the alert address is a NoEcho parameter and no SSM parameter has to exist

  Scenario: It is never stored in Git
    When the stack is applied with the address from an environment variable
    Then the printed change set and the repository do not show it

  Scenario: A later apply keeps it
    Given the budget stack exists
    When it is applied again without the variable
    Then the previous value is kept

  Scenario: A first apply without the address stops
    Given the budget stack does not exist
    When it is applied without the variable
    Then the deployer stops before any change set and names the variable

  Scenario: An old deployment that still passes the SSM parameter name fails loudly
    Given a deployment that passes the SSM parameter name as the alert address
    Then the value does not match the address pattern and the change set is refused

  Scenario: The budget carries the cost tags
    Given the account budget stack
    Then the budget is tagged anthus:account owner, anthus:app papyrus and anthus:cost-key owner/papyrus/
    And the tags are resource tags, which change the budget in place and never replace it
