"""What paid work counts as when its real cost is not known yet, or is never reported: one table, in dollars.

Two uses share it. Before a job starts, its kind's figure is set aside from the site's budget (``spend_ledger.reserve``) and the real cost replaces it when the job
ends. After a call, a call whose provider reported no cost, or whose model has no price in ``data/model_prices.json``, is counted at its kind's figure
(``model_cost.estimate_cost``), so unknown is never free. A figure is a deliberate round-up of the provider's list price for one unit of the work, not a bill.
"""
from __future__ import annotations

from decimal import Decimal

PROCEDURE_RUN = "procedure_run"          # one procedure run, set aside before it starts
NESTED_PROCEDURE = "nested_procedure"    # a procedure another job starts in its own process, whose model calls are not reported one by one
MODEL_CALL = "model_call"                # one text model call with no price or no reported tokens
CYCLOTRON_DECISION = "cyclotron_decision"   # one decision model request with no price or no reported tokens
TAVILY_CREDIT = "tavily_credit"          # Tavily's pay-as-you-go credit: a basic search is one
TAVILY_RESEARCH = "tavily_research"      # one deep research task, near the 250 credits its largest model may use
WEB_SEARCH = "web_search"                # one search through any other provider
PICTURE = "picture"                      # one generated picture
KNOWLEDGE_RUN = "knowledge_run"          # the model calls of one knowledge run, all its stages together

ESTIMATED_USD = {
    PROCEDURE_RUN: Decimal("0.10"),
    NESTED_PROCEDURE: Decimal("0.10"),
    MODEL_CALL: Decimal("0.10"),
    CYCLOTRON_DECISION: Decimal("0.01"),
    TAVILY_CREDIT: Decimal("0.008"),
    TAVILY_RESEARCH: Decimal("2.00"),
    WEB_SEARCH: Decimal("0.02"),
    PICTURE: Decimal("0.25"),
    KNOWLEDGE_RUN: Decimal("0.50"),
}


def estimated_usd(kind: str | None) -> Decimal:
    """The figure for one unit of ``kind``. A kind the table does not name counts as a model call, never as nothing."""
    return ESTIMATED_USD.get(kind or MODEL_CALL, ESTIMATED_USD[MODEL_CALL])
