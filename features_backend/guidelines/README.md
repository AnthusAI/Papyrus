# Guidelines: a publication's own rules

A publication keeps its writing rules, image style, brand pack and design system as backend data that editors and agents read and save. Writers, drafters and checkers read the same data, and sections add to the publication's rules without loosening them.

Documentation: [Brand pack](../../docs/brand-pack.md), [Image style profiles](../../docs/image-style-profiles.md), [Writing guidelines as files](../../docs/guidelines-files-cutover.md)

## A guideline is a file in a store

- [A guideline is a folder with a GUIDELINE.md that can be checked offline](guidelines-files.feature)
- [Guideline documents are stored as a catalog row and one file in S3](guidelines-store.feature)
- [Guidelines are read and saved through the site's data API door](guidelines-door.feature)
- [papyrus guidelines reads and saves any kind from the command line](guidelines-cli.feature)
- [Guideline documents pass the same upload rules as other attachments](guidelines-upload-rules.feature)
- [A set of guideline files has no made-up size or count limit](guidelines-no-caps.feature)

## Writing guidelines resolve in layers

Sections and languages add to the publication's rules.

- [A section's writing guidelines are laid over the site's, field by field](guidelines-writing-resolve.feature)
- [A section's guideline files are laid over the site's and never loosen them](guidelines-cloud-layering.feature)
- [The publication's voice applies in every language; an overlay adds what is particular](guidelines-language-overlay.feature)
- [A channel guideline reaches the drafter for that channel](guidelines-channel-layering.feature)
- [Examples reach the drafter, and every draft names what it read](drafter-examples.feature)

## Writing guidelines drive the checks

- [Writing guidelines are stored in the cloud as guideline files](guidelines-cloud-files.feature)
- [Saving writing guidelines updates the editorial checks drawn from them](guidelines-derived-policies.feature)
- [Each file with severity error or warn derives one editorial check](guidelines-cloud-derived.feature)
- [One definition of the four lenses a Story is reviewed through](audience-lenses.feature)

## Image guidelines say how pictures look

- [A visual style profile lives in the backend as versioned data](image-profile.feature)
- [Editors keep example and avoid-this pictures on each image type](image-profile-examples.feature)
- [A section's image guidelines are a document of their own](guidelines-image-sections.feature)
- [A site owns the whole text of its figure rules](site-figure-rules.feature)
- [A design system in the native layout is published with its guide, and its role colors keep figures calm and off the page](design-system-native-layout.feature)
- [Starter image style profiles are kept as files for the owner to correct](image-starter-profiles.feature)

## Brand pack and design system

- [A site's brand pack and notice are applied by the standard front end](brand-pack-applied.feature)
- [A brand pack is checked against platform policy before a shared-tier site uses it](brand-pack-validator.feature)
- [A site's design system is backend data read through the signed-in CLI](design-system-records.feature)
- [Figure guidance hands the agent the site's design system when it asks (`--with-design-system`)](design-system-with-figure-guidance.feature)
- [The front end's sizes are design tokens written at the sizes people see](front-end-tokens.feature)

## Migrations and seeds

- [Each site's JSON writing guidelines are converted to guideline files once](guidelines-cloud-conversion.feature)
- [The bundled example mission and sections belong to no publication](neutral-example-seed.feature)

## Not yet placed in the reading order

Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies.

<!-- generated:chapter-features -->
- [A learned rule has no effect until an admin accepts it](learned-guidelines.feature)
- [What the drafter learned can be seen, judged and undone](learned-undo.feature)
- [A later edit against a learned rule proposes narrowing it](learned-contradiction.feature)
- [The editorial policy verbs run on the caller's own sign-in from the command line and the hosted tools](parity-A10.feature)
<!-- /generated:chapter-features -->
