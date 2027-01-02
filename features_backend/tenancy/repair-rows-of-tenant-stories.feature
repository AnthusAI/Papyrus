Feature: Repair checklist steps and index keys of Stories that name a tenant
  A site can hold Items that rightly carry no tenant next to Stories that carry one, so adopting every row with no tenant is wrong there.
  Sometimes a checklist step of a tenant's Story was saved with no tenant at all, and reads by tenant cannot find it. Sometimes a row
  that carries the tenant holds an index key without the tenant in front and has left the lists the site reads. The adoption command
  can be asked to repair only those rows: a step is given the tenant only when its Story names it, and a type or section key is given
  the tenant only on a row that already carries it. Head stage keys belong to the head index backfill. The dry run lists every row it would change and counts the rows with no tenant it leaves alone.

  Background:
    Given a site where the tenant "mom" has a published Story with a checklist
    And one step of that Story was saved with no tenant
    And one version of that Story holds its type and status key without the tenant
    And the site also holds a Story with no tenant, with a checklist step, and a page with no tenant

  Scenario: The dry run lists every row it would change and writes nothing
    When the repair of rows of tenant Stories is planned for the tenant "mom"
    Then it would give the tenant to 1 checklist step and name it with its Story
    And it would put the tenant in front of the index keys of 1 row
    And the repair has written nothing to the site

  Scenario: The dry run counts the rows with no tenant that it leaves alone
    When the repair of rows of tenant Stories is planned for the tenant "mom"
    Then it counts 1 checklist step left alone because its Story names no tenant
    And it counts the other rows with no tenant by type: 1 article and 1 page

  Scenario: Applying the repair gives the step the tenant and keeps its last-updated time
    When the repair of rows of tenant Stories is applied for the tenant "mom"
    Then the step carries the tenant "mom" and its type and status key has the tenant in front
    And the step's last-updated time is unchanged
    And the Story version's type and status key has the tenant in front
    And the rows with no tenant are exactly as they were

  Scenario: A second run of the repair finds nothing to change
    When the repair of rows of tenant Stories is applied for the tenant "mom"
    And the repair of rows of tenant Stories is planned for the tenant "mom"
    Then it would change no row

  Scenario: A run limited to the steps leaves every index key as it is
    When the repair of rows of tenant Stories is applied for the tenant "mom" to the steps only
    Then the step carries the tenant "mom" and its type and status key has the tenant in front
    And the Story version's type and status key is still without the tenant

  Scenario: The repair leaves a bare head stage key to the head index backfill
    The read of the whole table does not return the head stage key, so this repair cannot see one. It says so and names the command that can.
    Given the head version of an unrated published Story of the tenant holds its head stage key without the tenant
    When the repair of rows of tenant Stories is applied for the tenant "mom"
    Then that head version still holds its head stage key as it was
    And the repair's report names the head index backfill as the command that checks head stage keys
