"""Which Section choices prime a cyclotron classifier: the one rule teaching and the Section proof share.

The cyclotron engine bounds what a classifier may be primed with, twice:

* ``ENGINE_PRIMING_BOUND`` examples per classifier (``decision_flywheel.priming_context.encode_priming`` refuses more), and
* one request to the decision model may not exceed ``ENGINE_REQUEST_BYTES`` (``decision_flywheel.batched_classification.batch_request`` refuses a larger one).
  Every primed example goes into each request, so a few hundred examples of a few hundred bytes each do not fit even though the count bound allows them.

A site with more human-placed Section choices than fit must choose, and it must choose the same way when it teaches the live cyclotron and when the Section proof
primes each fold, or the proof would measure a cyclotron that does not run. The rule is deterministic and keeps every label represented: stratify by Section,
newest choice first within a Section, then deal one choice from each Section in turn (Sections in id order). The deal stops at the count bound, or at the longest
run of the deal that still makes a request the engine accepts (checked with the engine's own ``batch_request``, with room left for a longer target).
A Section with fewer choices than its share gives its slots to the others. Neither bound is raised or bypassed.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping, Sequence, TypeVar

ENGINE_PRIMING_BOUND = 200
ENGINE_REQUEST_BYTES = 32000
REQUEST_ROOM_FOR_LONGER_TARGETS = 0.85

Choice = TypeVar("Choice")


def select_bounded_teaching(choices: Sequence[Choice], *, section: Callable[[Choice], str], chosen_at: Callable[[Choice], str],
                            identity: Callable[[Choice], str], bound: int = ENGINE_PRIMING_BOUND,
                            fits: Callable[[Sequence[Choice]], bool] | None = None) -> list[Choice]:
    """At most ``bound`` of the choices, stratified by Section and newest first within a Section, returned oldest first (review order).

    ``fits`` says whether a request primed with those choices is one the engine accepts; the longest run of the deal that fits is kept."""
    queues: dict[str, list[Choice]] = {}
    for choice in sorted(choices, key=lambda choice: (chosen_at(choice), identity(choice)), reverse=True):
        queues.setdefault(section(choice), []).append(choice)
    dealt: list[Choice] = []
    depth = 0
    while len(dealt) < bound:
        progressed = False
        for section_id in sorted(queues):
            if depth < len(queues[section_id]) and len(dealt) < bound:
                dealt.append(queues[section_id][depth])
                progressed = True
        if not progressed:
            break
        depth += 1
    if fits is not None and dealt and not fits(dealt):
        low, high = 0, len(dealt)   # fits(dealt[:low]) holds (nothing primed), fits(dealt[:high]) does not
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (middle, high) if fits(dealt[:middle]) else (low, middle)
        dealt = dealt[:low]
    return sorted(dealt, key=lambda choice: (chosen_at(choice), identity(choice)))


def request_fits_engine_budget(specification, rubric: str, target_values: Mapping[str, Any]) -> Callable[[Sequence[Any]], bool]:
    """A predicate over primed examples (decision_flywheel LabeledItem): does one request for this classifier stay inside the engine's byte budget?"""
    from decision_flywheel import Item
    from decision_flywheel.batched_classification import batch_request
    from decision_flywheel.classifier_config import ClassifierConfig

    target = Item("target-for-the-request-budget", dict(target_values))

    def fits(examples: Sequence[Any]) -> bool:
        config = ClassifierConfig(specification.task, rubric=rubric, example_ids=tuple(example.item.id for example in examples))
        try:
            batch_request({specification.id: config}, target, {specification.id: list(examples)},
                          max_request_bytes=int(ENGINE_REQUEST_BYTES * REQUEST_ROOM_FOR_LONGER_TARGETS))
        except ValueError as error:
            if "context safety budget" in str(error):
                return False
            raise
        return True

    return fits
