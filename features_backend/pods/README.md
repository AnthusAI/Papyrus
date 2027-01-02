# Pods: Markdown folders for a newsroom

A pod is a folder of Markdown notes that can be checked offline and loaded into a publication. Any folder is a pod at level 0; adding ids and context files raises its level. Loading writes only what changed, and a pod can claim a stage or a review but never grants itself authority.

Documentation: [Operator CLI](../../docs/operator-cli.md), [Announcement records](../../docs/announcement-records.md)

## Starting a pod and checking it

Create a pod, give notes permanent ids, and see every problem before loading.

- [Create a pod and mint permanent ids](pod-init-and-id.feature)
- [Check a pod's level and every problem](pod-check.feature)
- [The pod context is generated from the relation types](pod-context.feature)
- [Check a pod's guideline folders](pod-check-guidelines.feature)

## Notes carry their life

Lifecycle keys in a note say its stage, rating and review.

- [Lifecycle keys carry a note's stage, rating and review claims](pod-lifecycle.feature)

## Loading a pod into a site

The load is lossless, and a load into a pod with no site never publishes.

- [Load a pod's notes, losing nothing and writing only what changed](pod-load-lossless.feature)
- [A pod with no site is private and never publishes](pod-load-private.feature)
- [A note that says it is published is published through the site's publish step](pod-load-publish.feature)

## Guardrails on what a load grants

- [A review stamp in a pod stays a claim after the load](pod-load-claims.feature)
- [A pod never grants five stars](pod-load-five-star.feature)
