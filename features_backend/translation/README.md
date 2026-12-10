# Translation: publishing in more than one language

A site chooses the languages it writes in and how each is served. A published Story is translated into each language as a Story of its own, or has copy attached that a person wrote. Each language is checked against its own rules and served at its own address with a switcher between them.

Documentation: [Serving a site in several languages](../../docs/multilingual-serving.md), [The Story translation procedure](../../docs/story-translation-procedure.md), [Names in several languages](../../docs/multilingual-labels.md)

## A language edition is its own Story

Each translation is a sibling Story joined by a language group, and each language is in exactly one lifecycle state.

- [Every Story version knows its language, and translations are sibling Stories](item-language.feature)
- [The Translation lifecycle is data, and every language is in exactly one state](translation-lifecycle.feature)
- [A publication tells a subject in its own words in each language](authored-editions.feature)

## Languages are enabled and set in one place

- [A language is enabled and disabled with the languages command](editorial-languages-enable.feature)
- [Which languages are public, and how each is served, are set in one place](editorial-languages-setting.feature)
- [How a site serves its languages and the slug of each translation](language-serving-settings.feature)
- [Each language is checked against its own rules](editorial-languages.feature)

## An agent translates a Story

The translation procedure revises each Story against the checks, one language per run.

- [A published Story is translated by an agent that revises it against the checks](story-localize.feature)
- [A Directive stays one block of a translation](localize-blocks.feature)
- [The bilingual judge reads the notes the translator was given](localize-judge-notes.feature)
- [A translated Story may show a localized picture, and never needs to](story-localize-images.feature)
- [Each language of a Story has its own checklist](translation-language-checklist.feature)
- [A translation is published as a person's act, with its own gates](translation-publishing.feature)
- [A translated page says what it is, and never claims AI for a person's copy](translation-notice-kind.feature)

## Whole sites and new publications are translated automatically

- [A whole site is translated by one command, and only what remains is done](story-localize-all.feature)
- [A published Story is translated and published by the site's own runner](story-localize-on-publish.feature)

## People supply and correct copy

- [A publication decides how its terms are translated](translation-glossary.feature)
- [Finished copy written by a person or agent is attached as a translation](translation-import.feature)
- [A person's correction of a published translation is saved as their own wording](translation-correction.feature)

## Each language is served at its own address

- [Each language of a Story is served at its own address, and each page names the others](language-serving.feature)
- [Core draws a language switcher on every page that exists in several languages](language-switcher.feature)
- [Each language serves sections, types and pages under its own path segments](language-path-segments.feature)
- [A localized authored page lives at its translated segment](language-authored-page-paths.feature)
- [An authored page can be rendered in each language that has its file](language-authored-pages.feature)
- [A language edition ranks its Stories as their originals are ranked](language-edition-ranking.feature)

## Words on the page are in the page's language

- [Words and dates the standard front end prints are the page's language's](language-chrome.feature)
- [A language edition has the publication's name in its own language](language-site-name.feature)
- [A language edition says the publication's notice in its own language](language-edition-notice.feature)
- [A section is named for translation from its title and the site's sections file](section-names-for-translation.feature)

## Migrations and cleanup

- [A backend deploy gives older rows their language](deploy-item-languages.feature)
- [The deploy render removes pages no edition writes any more](language-segments-stale-pages.feature)
- [Flag review requests of held translations are closed](localize-flags-closed.feature)
