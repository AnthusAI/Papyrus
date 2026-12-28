"""The one spend ledger: a counter for each scope and budget cycle (PPY-fa165c, slice G1).

A scope is what is being counted (``ai`` for a site's whole model spend, ``ai:<responsibility>`` for one agent) and a cycle is the budget period of the site's
agent policy (``day``, ``week`` or ``month``) that contains the moment. The ledger holds numbers only, in integer millionths of a dollar so that adding is exact.

It lives in the shared monitoring table, because the procedure runner is one stack for every site and a site's own tables cannot be named in its role. A
row's partition key starts with ``SPEND#<tenant>#``, which is the one key prefix the runner's role may write besides its trigger rows::

    pk = SPEND#<tenant>#<scope>#<cycle start>   sk = TOTAL        microUsd, calls, unpricedCalls, updatedAt
    pk = SPEND#<tenant>#<scope>#<cycle start>   sk = RUN#<run id> a marker: this run was counted here (ttl: it only has to outlive a redelivery)
    pk = SPEND#<tenant>#ai:<responsibility>#history   sk = RUNS   runs, sumLogMicroUsd, sumSquaredLogMicroUsd (the agent's cost history, below)

A run is counted once. The markers and the totals of every scope the run belongs to are written in one transaction, and a marker that already exists cancels the
whole transaction, so a wake that is delivered twice adds its cost once. A model call with no price is counted in ``unpricedCalls`` and never as free: it is added
at the set estimate of its kind (``spend_estimates.py``), and the total of a cycle that has any is ``partial``.

**Money is set aside before a job starts.** ``reserve`` adds a job's estimate to ``reservedMicroUsd`` on the site's total, in one conditional write: it holds only
while the total still says what was read, so of two jobs that both see room for one, one write fails, reads again and finds no room. The reservation is a row of
its own, so the end of the job finds it whatever cycle it was made in::

    pk = SPEND#<tenant>#reservations                  sk = RESERVED#<run id>   state (held or settled), microUsd, cycleStart, period, reservedAt, heldUntil

``record_run`` replaces the reservation with the real cost in the same transaction that counts the run. A job that ended without a cost gives its reservation back
(``release_reservation``), and one that ended or died without saying what it spent is charged it (``charge_reservation``). A reservation nobody closed is given back
once it is older than any run can last (``release_stale_reservations``, which the brake asks for at its next check). A run that reports its cost after that is still counted.

An agent's **cost history** (PPY-eef85d, slice G3) is three running sums over the natural logarithm of each fully priced run's cost in millionths of a dollar:
how many runs, the sum of the logarithms and the sum of their squares. They are added in the same transaction as the run's markers, so a redelivered wake adds
to the history once, and they are all ``unusual_cost.py`` needs to judge the next run against every earlier one without reading any run record.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Mapping

PERIODS = ("day", "week", "month")
KEY_PREFIX = "SPEND#"
TOTAL_SORT_KEY = "TOTAL"
MARKER_SORT_PREFIX = "RUN#"
MARKER_LIFETIME = timedelta(days=30)   # longer than the queue keeps a message, so no redelivery meets a missing marker
RESERVATION_LIFETIME = timedelta(days=60)   # longer than the longest cycle, so a reservation outlives the total it is part of
SETTLED_RESERVATION_LIFETIME = timedelta(days=1)   # a settled one has no more use, and the search for stale ones reads past it until it is gone
MICRO = Decimal(1_000_000)
HISTORY_CYCLE = "history"
HISTORY_SORT_KEY = "RUNS"
LOGARITHM_PLACES = Decimal("0.000000001")   # a logarithm is stored to nine places, so the running sums add exactly in DynamoDB's decimal numbers


RESERVATIONS = "reservations"
RESERVATION_SORT_PREFIX = "RESERVED#"
HELD, SETTLED = "held", "settled"
WRITE_ATTEMPTS = 12                    # another job changing the same total is read again and tried again, this many times
LONGEST_PAUSE_SECONDS = 0.25


class SpendError(Exception):
    """The ledger could not be written."""


def cycle_start(period: str, moment: datetime) -> date:
    """The first day of the budget cycle that contains ``moment`` (UTC): the day itself, the Monday of its week, or the first of its month."""
    if period not in PERIODS:
        raise ValueError(f"A budget period is one of {', '.join(PERIODS)}, not {period!r}.")
    day = moment.astimezone(timezone.utc).date()
    if period == "day":
        return day
    if period == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1)


def next_cycle_start(period: str, moment: datetime) -> date:
    """The first day of the budget cycle after the one that contains ``moment``: when the waiting paid work of a site at its budget runs (PPY-9376f8)."""
    start = cycle_start(period, moment)
    if period == "day":
        return start + timedelta(days=1)
    if period == "week":
        return start + timedelta(days=7)
    return (start.replace(day=28) + timedelta(days=4)).replace(day=1)


def scopes_of(responsibility: str | None) -> list[str]:
    """The scopes a run's spend is added to: the site's, and the agent's when an agent made the run."""
    return ["ai", f"ai:{responsibility}"] if responsibility else ["ai"]


def partition_key(tenant_id: str, scope: str, start: date) -> str:
    return f"{KEY_PREFIX}{tenant_id}#{scope}#{start.isoformat()}"


def micro_usd(cost_usd: Any) -> int:
    """Whole millionths of a dollar for a cost in dollars; nothing for a run that priced no call."""
    return int((Decimal(str(cost_usd or 0)) * MICRO).to_integral_value())


@dataclass(frozen=True)
class Spent:
    """What one scope's cycle holds. ``partial`` when some call had no price and is in the total at a set estimate. ``reservedMicroUsd`` is set aside for
    jobs that have started and not ended."""
    microUsd: int
    calls: int
    unpricedCalls: int
    reservedMicroUsd: int = 0

    @property
    def usd(self) -> Decimal:
        return Decimal(self.microUsd) / MICRO

    @property
    def reserved_usd(self) -> Decimal:
        return Decimal(self.reservedMicroUsd) / MICRO

    @property
    def committed_usd(self) -> Decimal:
        """Spent and set aside together: what a new job is judged against."""
        return self.usd + self.reserved_usd

    @property
    def partial(self) -> bool:
        return self.unpricedCalls > 0


def history_key(tenant_id: str, responsibility: str) -> str:
    return f"{KEY_PREFIX}{tenant_id}#ai:{responsibility}#{HISTORY_CYCLE}"


def log_micro_usd(cost_usd: Any) -> Decimal:
    """The natural logarithm of a positive cost in millionths of a dollar, to nine places: what the history adds up."""
    return (Decimal(str(cost_usd)) * MICRO).ln().quantize(LOGARITHM_PLACES)


@dataclass(frozen=True)
class CostHistory:
    """An agent's fully priced runs so far, as running sums of the logarithm of each run's cost in millionths of a dollar."""
    runs: int
    sumLogMicroUsd: Decimal
    sumSquaredLogMicroUsd: Decimal


def cost_history(table: Any, *, tenant_id: str, responsibility: str) -> CostHistory:
    """What the agent's history holds now (no runs when nothing was counted)."""
    item = table.get_item(Key={"pk": history_key(tenant_id, responsibility), "sk": HISTORY_SORT_KEY}, ConsistentRead=True).get("Item") or {}
    return CostHistory(int(item.get("runs", 0)), Decimal(str(item.get("sumLogMicroUsd", 0))), Decimal(str(item.get("sumSquaredLogMicroUsd", 0))))


def record_run(table: Any, *, tenant_id: str, responsibility: str | None, run_id: str, period: str, cost_usd: Any, calls: int, unpriced_calls: int,
               moment: datetime, add_to_history: bool = False) -> bool:
    """Add one finished run's cost to its scopes for the cycle that contains ``moment``. True when it was added, False when this run was counted already.
    With ``add_to_history`` (an agent's run whose every call was priced and whose cost is above zero) the run joins the agent's cost history too. Money set
    aside for the run is replaced by its cost in the same transaction."""
    if not tenant_id or not run_id:
        raise SpendError("A run is counted for a site and by its run id.")
    start = cycle_start(period, moment)
    stamp = moment.astimezone(timezone.utc).isoformat()
    expires = int((moment + MARKER_LIFETIME).timestamp())
    history: list[dict[str, Any]] = []
    if add_to_history:
        if not responsibility or unpriced_calls or Decimal(str(cost_usd or 0)) <= 0:
            raise SpendError("Only an agent's run with a cost above zero and every call priced joins its cost history.")
        logarithm = log_micro_usd(cost_usd)
        history.append({"Update": {"TableName": table.name, "Key": {"pk": history_key(tenant_id, responsibility), "sk": HISTORY_SORT_KEY},
                                   "UpdateExpression": "ADD runs :one, sumLogMicroUsd :log, sumSquaredLogMicroUsd :squared SET updatedAt = :stamp",
                                   "ExpressionAttributeValues": {":one": 1, ":log": logarithm, ":squared": (logarithm * logarithm).quantize(LOGARITHM_PLACES),
                                                                 ":stamp": stamp}}})
    markers = [{"Put": {"TableName": table.name, "Item": {"pk": partition_key(tenant_id, scope, start), "sk": f"{MARKER_SORT_PREFIX}{run_id}", "ttl": expires},
                        "ConditionExpression": "attribute_not_exists(pk)"}} for scope in scopes_of(responsibility)]
    for attempt in range(WRITE_ATTEMPTS):
        held = held_reservation(table, tenant_id=tenant_id, run_id=run_id)
        totals = {partition_key(tenant_id, scope, start): {"microUsd": micro_usd(cost_usd), "calls": calls, "unpricedCalls": unpriced_calls}
                  for scope in scopes_of(responsibility)}
        if held is not None:
            given_back = totals.setdefault(partition_key(tenant_id, "ai", held.cycle_start), {})
            given_back["reservedMicroUsd"] = -held.microUsd
        items = [*markers, *(_add_to_total(table, key, amounts, stamp) for key, amounts in totals.items()), *history,
                 *([_settle_row(table, tenant_id, held, moment)] if held is not None else [])]
        refused = _transact(table, items)
        if refused is None:
            return True
        if any(reason == CONDITION_FAILED for reason in refused[:len(markers)]):
            return False   # the marker of this run is already there: its cost was added when the wake was first delivered
        _pause(attempt)
    raise SpendError(f"The spend of run {run_id} could not be added to the ledger: other work kept changing the total.")


CONDITION_FAILED, CONFLICT = "ConditionalCheckFailed", "TransactionConflict"


def _pause(attempt: int) -> None:
    time.sleep(random.uniform(0, min(LONGEST_PAUSE_SECONDS, 0.01 * 2 ** attempt)))


def _transact(table: Any, items: list[dict[str, Any]]) -> list[str] | None:
    """One transaction. None when it was written, or the reason each item gives when another writer got there first; any other failure raises ``SpendError``."""
    try:
        table.meta.client.transact_write_items(TransactItems=items)
    except Exception as error:   # a botocore ClientError; read by its response so this module needs no AWS library to be imported
        response = getattr(error, "response", None)
        if not isinstance(response, dict):
            raise
        reasons = [str(reason.get("Code") or "") for reason in response.get("CancellationReasons") or []]
        if response.get("Error", {}).get("Code") == "TransactionCanceledException" and any(reason in (CONDITION_FAILED, CONFLICT) for reason in reasons):
            return reasons
        raise SpendError(f"The spend ledger could not be written: {error}") from error
    return None


def _add_to_total(table: Any, key: str, amounts: Mapping[str, int], stamp: str) -> dict[str, Any]:
    return {"Update": {"TableName": table.name, "Key": {"pk": key, "sk": TOTAL_SORT_KEY},
                       "UpdateExpression": "ADD " + ", ".join(f"{field} :{field}" for field in amounts) + " SET updatedAt = :stamp",
                       "ExpressionAttributeValues": {**{f":{field}": amount for field, amount in amounts.items()}, ":stamp": stamp}}}


# --- money set aside for a job before it starts ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Reservation:
    run_id: str
    microUsd: int
    cycle_start: date
    period: str
    reserved_at: str


def _reservation_key(tenant_id: str, run_id: str) -> dict[str, str]:
    return {"pk": f"{KEY_PREFIX}{tenant_id}#{RESERVATIONS}", "sk": f"{RESERVATION_SORT_PREFIX}{run_id}"}


def held_reservation(table: Any, *, tenant_id: str, run_id: str) -> Reservation | None:
    """What is set aside for this run now, or None when nothing is (it never was, or the run has ended)."""
    row = table.get_item(Key=_reservation_key(tenant_id, run_id), ConsistentRead=True).get("Item")
    return _reservation_of(row) if row and row.get("state") == HELD else None


def _reservation_of(row: Mapping[str, Any]) -> Reservation:
    return Reservation(str(row["sk"])[len(RESERVATION_SORT_PREFIX):], int(row["microUsd"]), date.fromisoformat(row["cycleStart"]), str(row.get("period") or "month"),
                       str(row["reservedAt"]))


def _settle_row(table: Any, tenant_id: str, held: Reservation, moment: datetime) -> dict[str, Any]:
    """The end of one reservation. It names when the money was set aside, so it never ends one a later attempt of the same run made since."""
    return {"Update": {"TableName": table.name, "Key": _reservation_key(tenant_id, held.run_id), "UpdateExpression": "SET #state = :settled, settledAt = :stamp, #ttl = :ttl",
                       "ConditionExpression": "#state = :held AND reservedAt = :reservedAt", "ExpressionAttributeNames": {"#state": "state", "#ttl": "ttl"},
                       "ExpressionAttributeValues": {":settled": SETTLED, ":held": HELD, ":stamp": moment.astimezone(timezone.utc).isoformat(),
                                                     ":reservedAt": held.reserved_at, ":ttl": int((moment + SETTLED_RESERVATION_LIFETIME).timestamp())}}}


def reserve(table: Any, *, tenant_id: str, run_id: str, period: str, estimate_usd: Any, budget_usd: Any, moment: datetime,
            held_until: datetime | None = None) -> Spent | None:
    """Set ``estimate_usd`` aside for a job, only while the site's cycle has room for it. None when it is set aside (or already was, for this run); otherwise
    what the cycle holds, which has no room. The write holds only if the total is still what was read, so two jobs can never both take the last of a budget.
    ``held_until`` keeps a long job's money from being given back as stale before that moment."""
    if not tenant_id or not run_id:
        raise SpendError("Money is set aside for a site and a run.")
    start, amount, budget = cycle_start(period, moment), micro_usd(estimate_usd), micro_usd(budget_usd)
    stamp, total_key = moment.astimezone(timezone.utc).isoformat(), partition_key(tenant_id, "ai", start)
    for attempt in range(WRITE_ATTEMPTS):
        if held_reservation(table, tenant_id=tenant_id, run_id=run_id) is not None:
            return None
        row = table.get_item(Key={"pk": total_key, "sk": TOTAL_SORT_KEY}, ConsistentRead=True).get("Item") or {}
        seen = _spent_of(row)
        committed = seen.microUsd + seen.reservedMicroUsd
        if committed >= budget or committed + amount > budget:
            return seen
        total = _add_to_total(table, total_key, {"reservedMicroUsd": amount}, stamp)
        unchanged = [f"{field} = :seen_{field}" if field in row else f"attribute_not_exists({field})" for field in ("microUsd", "reservedMicroUsd")]
        total["Update"]["ConditionExpression"] = " AND ".join(unchanged)
        total["Update"]["ExpressionAttributeValues"].update({f":seen_{field}": row[field] for field in ("microUsd", "reservedMicroUsd") if field in row})
        reservation = {"Put": {"TableName": table.name, "Item": {**_reservation_key(tenant_id, run_id), "state": HELD, "microUsd": amount, "cycleStart": start.isoformat(), "period": period,
                                                                 "reservedAt": stamp, "ttl": int((moment + RESERVATION_LIFETIME).timestamp()),
                                                                 **({"heldUntil": held_until.astimezone(timezone.utc).isoformat()} if held_until else {})},
                               "ConditionExpression": "attribute_not_exists(pk) OR #state <> :held", "ExpressionAttributeNames": {"#state": "state"},
                               "ExpressionAttributeValues": {":held": HELD}}}
        if _transact(table, [reservation, total]) is None:
            return None
        _pause(attempt)
    raise SpendError("No room could be set aside in the site's budget: other work kept changing the total.")


def _close_reservation(table: Any, *, tenant_id: str, run_id: str, moment: datetime, charge: bool, only: Reservation | None = None) -> bool:
    stamp = moment.astimezone(timezone.utc).isoformat()
    for attempt in range(WRITE_ATTEMPTS):
        held = held_reservation(table, tenant_id=tenant_id, run_id=run_id)
        if held is None or (only is not None and held != only):
            return False
        amounts = {"reservedMicroUsd": -held.microUsd, **({"microUsd": held.microUsd, "calls": 1, "unpricedCalls": 1} if charge else {})}
        if _transact(table, [_settle_row(table, tenant_id, held, moment), _add_to_total(table, partition_key(tenant_id, "ai", held.cycle_start), amounts, stamp)]) is None:
            return True
        _pause(attempt)
    raise SpendError(f"The money set aside for run {run_id} could not be settled: other work kept changing the total.")


def release_reservation(table: Any, *, tenant_id: str, run_id: str, moment: datetime) -> bool:
    """Give back what was set aside for a job that ended and spent nothing. False when nothing was held for it."""
    return _close_reservation(table, tenant_id=tenant_id, run_id=run_id, moment=moment, charge=False)


def charge_reservation(table: Any, *, tenant_id: str, run_id: str, moment: datetime) -> bool:
    """Count what was set aside as spent, for a job that ended or died without saying what it cost. False when nothing was held for it."""
    return _close_reservation(table, tenant_id=tenant_id, run_id=run_id, moment=moment, charge=True)


def release_stale_reservations(table: Any, *, tenant_id: str, set_aside_before: datetime, moment: datetime) -> list[str]:
    """Give back every reservation of the site made before ``set_aside_before`` that nobody closed, and return their runs. Whoever closes one first ends it. One that
    names the moment it is held until is kept until that moment has passed."""
    question = {"KeyConditionExpression": "pk = :pk AND begins_with(sk, :prefix)", "FilterExpression": "#state = :held AND reservedAt < :before",
                "ExpressionAttributeNames": {"#state": "state"}, "ConsistentRead": True,
                "ExpressionAttributeValues": {":pk": f"{KEY_PREFIX}{tenant_id}#{RESERVATIONS}", ":prefix": RESERVATION_SORT_PREFIX, ":held": HELD,
                                              ":before": set_aside_before.astimezone(timezone.utc).isoformat()}}
    stale: list[Reservation] = []
    while True:
        page = table.query(**question)
        stale.extend(_reservation_of(row) for row in page.get("Items") or [] if not row.get("heldUntil") or datetime.fromisoformat(row["heldUntil"]) < moment)
        if not page.get("LastEvaluatedKey"):
            break
        question["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return [held.run_id for held in stale if _close_reservation(table, tenant_id=tenant_id, run_id=held.run_id, moment=moment, charge=False, only=held)]


def spent(table: Any, *, tenant_id: str, scope: str, period: str, moment: datetime) -> Spent:
    """What a scope's cycle holds now (zero when nothing was counted)."""
    return spent_in(table, tenant_id=tenant_id, scope=scope, start=cycle_start(period, moment))


def spent_in(table: Any, *, tenant_id: str, scope: str, start: date) -> Spent:
    """What a scope holds for the cycle that starts on ``start`` (a cycle whose start is not a period's, such as X's billing cycle). Zero when nothing was counted."""
    item = table.get_item(Key={"pk": partition_key(tenant_id, scope, start), "sk": TOTAL_SORT_KEY}, ConsistentRead=True).get("Item") or {}
    return _spent_of(item)


def _spent_of(item: Mapping[str, Any]) -> Spent:
    return Spent(int(item.get("microUsd", 0)), int(item.get("calls", 0)), int(item.get("unpricedCalls", 0)), int(item.get("reservedMicroUsd", 0)))


def add_charge(table: Any, *, tenant_id: str, scope: str, start: date, amount: Any, moment: datetime) -> Spent:
    """Add one charge to a scope for the cycle that starts on ``start``, atomically, and return what the cycle then holds. No marker: Caducus reports each charge once
    (it holds the delivery's own attempt log), so a charge has no run id to be counted by."""
    if not tenant_id:
        raise SpendError("A charge is counted for a site.")
    try:
        answer = table.update_item(
            Key={"pk": partition_key(tenant_id, scope, start), "sk": TOTAL_SORT_KEY},
            UpdateExpression="ADD microUsd :cost, calls :one SET updatedAt = :stamp",
            ExpressionAttributeValues={":cost": micro_usd(amount), ":one": 1, ":stamp": moment.astimezone(timezone.utc).isoformat()},
            ReturnValues="ALL_NEW")
    except Exception as error:
        raise SpendError(f"A charge could not be added to the ledger: {error}") from error
    item = answer.get("Attributes") or {}
    return _spent_of(item)


LAST_POST_CYCLE = "last-post"
LAST_POST_SORT_KEY = "LASTPOST"


def last_post_key(tenant_id: str, scope: str) -> str:
    return f"{KEY_PREFIX}{tenant_id}#{scope}#{LAST_POST_CYCLE}"


def last_post(table: Any, *, tenant_id: str, scope: str) -> str | None:
    """When the scope's account last posted, or may have, as recorded when its latest attempt opened. None: nothing is recorded yet. An empty string: recorded, and there is no post."""
    item = last_post_slot(table, tenant_id=tenant_id, scope=scope)
    return None if item is None else str(item.get("lastPostAt") or "")


def last_post_slot(table: Any, *, tenant_id: str, scope: str) -> dict | None:
    return table.get_item(Key={"pk": last_post_key(tenant_id, scope), "sk": LAST_POST_SORT_KEY}, ConsistentRead=True).get("Item")


def claim_post(table: Any, *, tenant_id: str, scope: str, seen: str | None, previous: str, at: str, event_id: str, moment: datetime, pacing: dict | None = None) -> bool:
    """Record a post at ``at`` for the attempt ``event_id``, only if the record still says what the caller read (``seen``; None: no record yet). One conditional write, so two runners
    can never both take the same slot: the one that loses reads again. ``previous`` is what the record said before, kept so ``release_post`` can give it back."""
    item = {"pk": last_post_key(tenant_id, scope), "sk": LAST_POST_SORT_KEY, "lastPostAt": at, "previousPostAt": previous, "eventId": event_id,
            "updatedAt": moment.astimezone(timezone.utc).isoformat()}
    if pacing is not None:
        item["pacing"] = pacing
    condition: dict[str, Any] = ({"ConditionExpression": "attribute_not_exists(pk)"} if seen is None
                                 else {"ConditionExpression": "lastPostAt = :seen", "ExpressionAttributeValues": {":seen": seen}})
    try:
        table.put_item(Item=item, **condition)
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise SpendError(f"The account's last post could not be recorded: {error}") from error
    return True


def release_post(table: Any, *, tenant_id: str, scope: str, event_id: str, moment: datetime) -> bool:
    """Give back the slot ``event_id`` took (its attempt was refused: no post was made), only while that attempt is still the record's latest."""
    key = {"pk": last_post_key(tenant_id, scope), "sk": LAST_POST_SORT_KEY}
    item = table.get_item(Key=key, ConsistentRead=True).get("Item")
    if not item or item.get("eventId") != event_id:
        return False
    restored = {**key, "lastPostAt": str(item.get("previousPostAt") or ""), "previousPostAt": str(item.get("previousPostAt") or ""), "eventId": "", "updatedAt": moment.astimezone(timezone.utc).isoformat()}
    if item.get("pacing"):
        restored["pacing"] = {"groups": item["pacing"]["previousGroups"], "unclassifiedAt": item["pacing"]["unclassifiedAt"]}
    try:
        table.put_item(Item=restored, ConditionExpression="eventId = :event", ExpressionAttributeValues={":event": event_id})
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False   # a later attempt took the slot since: it is the latest now
        raise SpendError(f"The account's last post could not be restored: {error}") from error
    return True


HALT_PREFIX = f"{KEY_PREFIX}HALT#"
HALT_SORT_KEY = "HALT"
EVERY_SITE = "ALL"


def halt_key(tenant_id: str | None) -> str:
    return f"{HALT_PREFIX}{tenant_id or EVERY_SITE}"


def halt_reason(table: Any, tenant_id: str | None) -> str | None:
    """Why runs are halted for this site, or None. A halt row for every site stops every run; a halt row for one site stops that site's."""
    for key in dict.fromkeys([halt_key(None), halt_key(tenant_id)] if tenant_id else [halt_key(None)]):
        item = table.get_item(Key={"pk": key, "sk": HALT_SORT_KEY}, ConsistentRead=True).get("Item")
        if item:
            return str(item.get("reason") or "no reason was recorded")
    return None


def set_halt(table: Any, *, tenant_id: str | None, reason: str, by: str, moment: datetime) -> None:
    """The kill switch: from now no run starts for the site (or for every site when ``tenant_id`` is None) until ``clear_halt``."""
    if not reason.strip() or not by.strip():
        raise SpendError("A halt says why and who set it.")
    table.put_item(Item={"pk": halt_key(tenant_id), "sk": HALT_SORT_KEY, "reason": reason.strip(), "by": by.strip(), "at": moment.astimezone(timezone.utc).isoformat()})


def clear_halt(table: Any, *, tenant_id: str | None) -> None:
    table.delete_item(Key={"pk": halt_key(tenant_id), "sk": HALT_SORT_KEY})
