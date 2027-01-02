@backend @item-create-keeps-language
Feature: A new Item version is created with its language
  Publishing refuses an Item row that has no language. Every new Item row, created through the client's upsert as a save is, therefore carries the language and the
  language group the client stamps on it, exactly as it did before Reference index keys were cleaned of nulls. Nothing here touches production: the backend is in memory.

  Scenario: A new Item created through upsert keeps its language fields
    Given a client with no stored Item
    When a new Item is saved through upsert
    Then the create request names the Item's language and language group
