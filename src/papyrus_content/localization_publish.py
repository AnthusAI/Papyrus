"""Publishing a translation: the rules that hold a localization back (docs/story-translation-procedure.md, "Publishing a translation").

A translation is published through the ordinary publish path (``publishing.publish_item``), as a person's act. Because it is a Story lineage of its
own (``{story}--{language}``) that the machine wrote, three of that path's rules read differently for it, and this module is where they are decided:

* **Its checklist is its provenance.** The English Story's checklist (research, draft, the review lenses, the cover, the rating) describes how a person
  or an agent writes a Story; a translation has none of those steps. The steps that apply to it (translate, faithfulness, copy edit) are proven by the
  records of the run that saved the version, which the run itself writes, so there is no sub-task Item and nothing to tick by hand.
* **No translation is held.** The translation run ends with the translation its agent declared done, after every check that blocks was fixed or
  dismissed with a recorded reason (docs/story-translation-procedure.md, "The translator's loop"); it raises no review request and nothing here waits for a
  person to clear it. (A version saved by an older run with ``metadata.localization.outcome: held`` is not a finished translation: the dispatcher
  and ``papyrus stories localizations create --publish-clean`` never publish it, and ``papyrus stories localizations create`` translates it again.)
* **It is published only while its original is.** Its page is served beside the original's (hreflang, the original link in the label), so the original's
  published row must exist. The projection serves it by the same rule (``projection/source.py``), so taking the original down takes the translation
  off the site without touching its record, and publishing the original again brings it back.

Ratings: a translation has no rating of its own (the localize run does not copy the original's, and a machine never creates one). One star rating serves
every language of a Story (plan decision 10), so the rating gate is the original's, which it passed when it was published. Never read here.
"""
from __future__ import annotations

from typing import Any

from .item_language import localization_original

ORIGINAL_UNPUBLISHED = "original-unpublished"


def original_of(client, item: dict[str, Any]) -> str | None:
    """The primary lineage ``item`` translates, or None when it is a Story of its own."""
    return localization_original(item, getattr(client, "tenant_id", None))


def require_publishable(client, item: dict[str, Any], original: str) -> None:
    """Raises ``PublishError`` unless the localization version ``item`` of the Story ``original`` may be published now: its original is published."""
    from .publishing import PublishError, published_item_id_for

    live = client.get_record("PublishedItem", published_item_id_for(original))
    if live is None or live.get("status") not in (None, "published"):
        raise PublishError(ORIGINAL_UNPUBLISHED, f"The original ({original}) is not published. A translation is published only while its original is: "
                           f"publish {original} first.")
