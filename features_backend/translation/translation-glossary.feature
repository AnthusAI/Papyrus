Feature: A publication decides how its terms are translated
  A publication keeps a glossary and do-not-translate list per language. It is guideline data, the kind `glossary`: the
  publication's document holds what every language shares (terms kept exactly as written), and each language overlay holds that
  language's approved forms, including the target locale's naming conventions (Paris is París in Latin American Spanish). A section may
  add its own. Laying over is by term: a later layer's entry for a term replaces the earlier one unless the publication locks the entries.

  The glossary has two readers, and both take its entries from the same place: the translator is told only the entries whose term occurs in
  the blocks it translates, and the faithfulness check verifies each one (a missing approved form is a faithfulness finding). Names of
  people, organisations and products need no entry: they stay as written unless the glossary gives an approved local form. Nothing here
  learns a term by itself; starter documents for a language are data an admin saves.

  Scenario: The translator is told only the terms it will meet
    Given a glossary of forty entries for "es-419"
    And a block that contains two of the source terms
    When the entries for the block are chosen
    Then exactly those two entries are chosen

  Scenario: A locale's approved form of a name is used
    Given the Latin American Spanish starter glossary
    When a block saying "The Justice Department sued in North Carolina." is translated as "El Justice Department demandó en North Carolina."
    Then the faithfulness check reports that "Justice Department" should be "Departamento de Justicia"
    And it reports that "North Carolina" should be "Carolina del Norte"

  Scenario: The approved form passes the check
    Given the Latin American Spanish starter glossary
    When a block saying "The Justice Department sued in North Carolina." is translated as "El Departamento de Justicia demandó en Carolina del Norte."
    Then the faithfulness check reports no glossary finding

  Scenario Outline: An inflected form the glossary lists passes the check
    Given the Latin American Spanish starter glossary
    When a block saying "<source>" is translated as "<target>"
    Then the faithfulness check reports no glossary finding

    Examples:
      | source                                         | target                                                   |
      | One tool goes after computer systems.          | Una herramienta va tras los sistemas de computadoras.    |
      | A U.S. company sued.                           | Una empresa estadounidense demandó.                      |

  Scenario: A term inside a name the glossary excepts is not held to the approved form
    Given the Latin American Spanish starter glossary
    When a block saying "They showed it at the Chaos Communication Congress." is translated as "Lo presentaron en el Chaos Communication Congress."
    Then the faithfulness check reports no glossary finding

  Scenario: The same term outside that name still needs its approved form
    Given the Latin American Spanish starter glossary
    When a block saying "Congress passed the law." is translated as "El parlamento aprobó la ley."
    Then the faithfulness check reports that "Congress" should be "Congreso"

  Scenario: A translated headline that keeps a run of English words is reported
    Given the Latin American Spanish starter glossary
    When a block saying "The Red Team Is Moving Into the Build" is translated as "The Red Team está Moving Into the Build"
    Then the faithfulness check reports that the words "Moving Into the Build" were left untranslated

  Scenario: A short name in a headline is kept without a report
    Given the Latin American Spanish starter glossary
    When a block saying "Death by AI needed different models" is translated as "Death by AI necesitó distintos modelos"
    Then the faithfulness check reports no untranslated words

  Scenario: A do-not-translate term must stay as written
    Given the Simplified Chinese starter glossary
    When a block saying "The edits are often called abliteration." is translated as "这类改动通常称为消融。"
    Then the faithfulness check reports that "abliteration" must stay unchanged

  Scenario: A company name the glossary keeps must stay as written
    Given the Simplified Chinese starter glossary
    When a block saying "Researchers at Hugging Face disagreed." is translated as "抱抱脸的研究人员意见不一。"
    Then the faithfulness check reports that "Hugging Face" must stay unchanged

  Scenario: A capitalized name with no glossary entry is left to the judge as a warning
    Given the Simplified Chinese starter glossary
    When a block saying "Researchers at Acme Dynamics disagreed." is translated as "阿克米动力公司的研究人员意见不一。"
    Then the faithfulness check reports no error

  Scenario: An entry needs either approved forms or do-not-translate
    When an admin saves a glossary entry for "computer" with neither translations nor doNotTranslate
    Then the document is refused, saying the entry needs either translations or doNotTranslate

  Scenario: A language overlay replaces the publication's entry for the same term
    Given the publication's glossary keeps "Congress" unchanged
    And the "es-419" glossary renders "Congress" as "Congreso"
    When the glossary is resolved for "es-419"
    Then "Congress" is rendered as "Congreso"
    And the glossary's version changes when any entry changes

  Scenario: A language's glossary applies when the publication saved no shared glossary
    Given the publication has saved only an "es-419" glossary rendering "AI" as "IA"
    When the glossary is resolved for "es-419"
    Then "AI" is rendered as "IA"
    And the answer says the shared glossary is missing
    When the glossary is resolved for "en"
    Then the resolved glossary is empty

  Scenario Outline: A name with an established local form, an ordinal or a decade does not hold a translation
    Given the Simplified Chinese starter glossary
    When a block saying "<source>" is translated as "<target>"
    Then the faithfulness check reports no error

    Examples:
      | source                                  | target                         |
      | The mayor of London spoke on Monday.    | 伦敦市长周一发表了讲话。       |
      | The Federal Trade Commission sued Ring. | 美国联邦贸易委员会起诉了 Ring。 |
      | The PCs ran the demo.                   | 这些 PC 运行了演示。           |
      | The 1980s were different.               | 80 年代很不一样。              |
      | It was the 100th test.                  | 这是第 100 次测试。            |

  Scenario Outline: A country abbreviation is written its own way in the language
    Given the <glossary> starter glossary
    When a block saying "<source>" is translated as "<target>"
    Then the faithfulness check reports no error

    Examples:
      | glossary                | source                       | target                          |
      | Simplified Chinese      | The US agreed on Monday.     | 美国周一同意了。                |
      | Latin American Spanish  | The US agreed on Monday.     | EE. UU. aceptó el lunes.        |
      | Latin American Spanish  | Sources in the U.S. agreed.  | Fuentes en EE. UU. aceptaron.   |

  Scenario: A lost name that must stay as written still holds a translation
    Given the Latin American Spanish starter glossary
    When a block saying "OpenAI tested the agent." is translated as "Se probó al agente."
    Then the faithfulness check reports that the name "OpenAI" is missing

  Scenario Outline: A name the translation has right does not hold it
    Given the <glossary> starter glossary
    When a block saying "<source>" is translated as "<target>"
    Then the faithfulness check reports no lost name
    And the faithfulness check reports no error

    Examples:
      | glossary               | source                                              | target                                                           |
      | Latin American Spanish | Schools are buying AIs for tutoring.                | Las escuelas compran IA para dar tutorías.                       |
      | Latin American Spanish | The bill was backed by Representative Nick LaLota.  | El proyecto contó con el apoyo del representante Nick LaLota.    |
      | Latin American Spanish | The UN said the ID system failed on TV.             | La ONU dijo en televisión que el sistema de identificación falló. |
      | Simplified Chinese     | By the 1970s, IDs were common.                      | 到了 70 年代，身份证件已很普遍。                                   |

  Scenario: A name lost with its translated title still holds a translation
    Given the Latin American Spanish starter glossary
    When a block saying "The bill was backed by Representative Nick LaLota." is translated as "El proyecto contó con el apoyo del representante."
    Then the faithfulness check reports that the name "Representative Nick LaLota" is missing

  Scenario: The starter glossaries carry the experiment's name findings
    Then the "es-419" starter glossary renders "AI" as "IA", "Paris" as "París", "Congress" as "Congreso", "Justice Department" as "Departamento de Justicia" and "North Carolina" as "Carolina del Norte"
    And the "zh-Hans" starter glossary renders "Paris" as "巴黎" and keeps "AI" and "abliteration" unchanged

  Scenario Outline: A glossary term inside a proper name the translation keeps whole is not a finding
    Given the Latin American Spanish starter glossary
    When a block saying "<source>" is translated as "<target>"
    Then the faithfulness check reports no glossary finding

    Examples:
      | source                                                              | target                                                                         |
      | She joined the Centre for the Governance of AI last year.           | Se unió al Centre for the Governance of AI el año pasado.                      |
      | Yoshua Bengio, a Canadian computer scientist, joined the Centre.    | Yoshua Bengio, científico canadiense de la computación, se unió al Centre.     |

  Scenario: A glossary term inside a proper name the translation changed is still a finding
    Given the Latin American Spanish starter glossary
    When a block saying "She joined the Centre for the Governance of AI last year." is translated as "Se unió al Centro para la Gobernanza de la inteligencia artificial el año pasado."
    Then the faithfulness check reports that "AI" should be "IA"

  Scenario: The same term standing alone beside a kept name is still a finding
    Given the Latin American Spanish starter glossary
    When a block saying "The computer failed." is translated as "El computer falló."
    Then the faithfulness check reports that "computer" should be "computadora"
