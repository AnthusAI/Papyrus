"""A per-publication projection lease: one projection of a site store at a time.

A deploy-time reprojection, a ``papyrus`` CLI projection, a publish-time item
projection and a scheduled cloud run all write the same site bucket. Each takes
a lease in a shared DynamoDB table before it writes and gives it back when it
finishes. The lease is a single item keyed by the site bucket name (on a shared stack,
``<bucket>#<tenant>``, so tenants in one bucket never queue behind each other):

* acquire is a conditional put that succeeds when no item exists or the
  existing item has expired, so a crashed holder blocks nobody for longer than
  the time to live;
* release and renew are conditional on the owner, so a projection never deletes
  or extends somebody else's lease;
* a projection that finds the lease held waits with exponential backoff and
  jitter up to ``PAPYRUS_PROJECTION_LOCK_WAIT_SECONDS``, then fails with
  ``ProjectionLeaseHeld``;
* nested engine calls in one context share one hold, so they cannot deadlock;
* an interactive acquirer (one a person or agent is waiting on, ``interactive=True``) that finds the lease held leaves a short-lived waiting marker
  in the same table (one item beside the lease, written and read by key). Every other acquirer defers to a standing marker, and a long holder (the
  post-deploy drain) checks it between builds with ``interactive_waiting`` and lets go with ``yield_to_interactive``, so the interactive task gets a fair
  turn instead of polling for a gap that back-to-back holders never leave. The marker expires with the waiter's own wait, so a waiter that is gone
  delays nobody for longer than that.

Without a lock table (no environment variable, no SSM parameter) there is no
lease and projection behaves as it always did.
"""

from __future__ import annotations

import os
import random
import socket
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from ..tenancy import TENANT_KEY_SEPARATOR, TenantError, is_shared_stack, validate_tenant_id

TABLE_ENV = "PAPYRUS_PROJECTION_LOCK_TABLE"
TABLE_PARAMETER = "/papyrus/projection-lock/table-name"
WAIT_SECONDS_ENV = "PAPYRUS_PROJECTION_LOCK_WAIT_SECONDS"
PURPOSE_ENV = "PAPYRUS_PROJECTION_LEASE_PURPOSE"
DEFAULT_WAIT_SECONDS = 120.0
DEFAULT_TTL_SECONDS = 30 * 60
BACKOFF_BASE_SECONDS = 1.0
BACKOFF_CAP_SECONDS = 15.0
CONDITION_FAILED = "ConditionalCheckFailedException"
WAITING_SUFFIX = "#interactive-waiting"
INTERACTIVE_BACKOFF_CAP_SECONDS = 2.0

_table_name_cache: dict[str, str | None] = {}


class ProjectionLeaseHeld(RuntimeError):
    """The publication is being projected by someone else and the wait limit passed."""

    def __init__(self, key: str, table: str, holder: Mapping[str, Any], waited_seconds: float) -> None:
        self.key = key
        self.owner = str(holder.get("owner", "unknown"))
        self.purpose = str(holder.get("purpose", "unknown"))
        self.expires_at = float(holder.get("expiresAt", 0))
        expiry = datetime.fromtimestamp(self.expires_at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        super().__init__(
            f"Projection lease for {key} is held by {self.owner} ({self.purpose}) until {expiry}; "
            f"waited {waited_seconds:.0f}s. Another projection of this publication is running. "
            "Retry when it finishes; if its holder crashed, the lease expires by itself. "
            f"To clear it now: aws dynamodb delete-item --table-name {table} "
            f"--key '{{\"publication\":{{\"S\":\"{key}\"}}}}'"
        )


class ProjectionTenantRequired(TenantError):
    """A projection on a shared stack that names no tenant: there is no lease key to take, and none is guessed."""


def lease_key(bucket: str, tenant_id: str | None = None) -> str:
    """The lease item key. A dedicated stack keeps the bucket name, with or without a tenant id; a shared stack takes ``<bucket>#<tenant>``."""
    if not is_shared_stack():
        return bucket
    if not tenant_id:
        raise ProjectionTenantRequired(
            f"A projection of {bucket} on a shared stack needs a tenant; set PAPYRUS_TENANT_ID or pass --tenant."
        )
    return f"{bucket}{TENANT_KEY_SEPARATOR}{validate_tenant_id(tenant_id)}"


class ProjectionLeaseLost(RuntimeError):
    """The lease expired and was taken over while this projection was still writing."""


def backoff_seconds(attempt: int, jitter: float = 1.0, cap: float = BACKOFF_CAP_SECONDS) -> float:
    """Delay before retry number ``attempt`` (0-based): 1, 2, 4, 8, 15, 15 ... seconds (up to ``cap``), scaled by jitter in [0.5, 1]."""
    return min(BACKOFF_BASE_SECONDS * 2**attempt, cap) * (0.5 + jitter / 2)


def _is_condition_failure(error: Exception) -> bool:
    return getattr(error, "response", {}).get("Error", {}).get("Code") == CONDITION_FAILED


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ProjectionLease:
    def __init__(
        self,
        table: Any,
        key: str,
        *,
        table_name: str = "papyrus-projection-locks",
        purpose: str = "projection",
        owner: str | None = None,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        wait_seconds: float = DEFAULT_WAIT_SECONDS,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random.random,
        interactive: bool = False,
    ) -> None:
        self.table, self.key, self.table_name, self.purpose = table, key, table_name, purpose
        self.owner = owner or f"{socket.gethostname()}-{uuid.uuid4().hex[:12]}"
        self.ttl_seconds, self.wait_seconds = ttl_seconds, wait_seconds
        self.clock, self.sleep, self.jitter = clock, sleep, jitter
        self.depth = 0
        self.interactive = interactive
        #: Asked before deferring to a waiting marker or yielding to one: true when work that has waited too long must go first (a Story queued for minutes).
        self.outranks_waiting_marker: Callable[[], bool] | None = None
        self.waiting_key = f"{key}{WAITING_SUFFIX}"
        self._renewed_at = 0.0
        #: An epoch time the lease never outlives, however it is renewed: a holder that can be stopped without running its ``finally`` (a Lambda
        #: function at its timeout) sets it to its own end, so a stopped holder blocks the site for seconds, not for the rest of ``ttl_seconds``.
        self.expires_by: float | None = None

    def _expiry(self, now: float) -> int:
        expiry = now + self.ttl_seconds
        return int(expiry if self.expires_by is None else min(expiry, self.expires_by))

    def _try_put(self) -> bool:
        now = self.clock()
        try:
            self.table.put_item(
                Item={
                    "publication": self.key,
                    "owner": self.owner,
                    "acquiredAt": _iso(now),
                    "expiresAt": self._expiry(now),
                    "purpose": self.purpose,
                },
                ConditionExpression="attribute_not_exists(publication) OR expiresAt < :now",
                ExpressionAttributeValues={":now": int(now)},
            )
        except Exception as error:  # noqa: BLE001 - botocore ClientError; anything else propagates below
            if _is_condition_failure(error):
                return False
            raise
        self._renewed_at = now
        return True

    def _interactive_ahead(self) -> bool:
        """True while another owner's waiting marker stands: an interactive task is ahead in line. One read by key."""
        item = self.table.get_item(Key={"publication": self.waiting_key}, ConsistentRead=True).get("Item")
        return bool(item) and item.get("owner") != self.owner and float(item.get("expiresAt", 0)) >= self.clock()

    def _outranks_marker(self) -> bool:
        return self.outranks_waiting_marker is not None and bool(self.outranks_waiting_marker())

    def interactive_waiting(self) -> bool:
        """For a long holder to ask between builds: is an interactive task waiting for this lease?"""
        return self.depth > 0 and self._interactive_ahead()

    def _mark_waiting(self, started: float) -> None:
        """Say an interactive task is waiting, until its own wait runs out (re-written on each poll)."""
        self.table.put_item(Item={"publication": self.waiting_key, "owner": self.owner, "expiresAt": int(started + self.wait_seconds) + 1, "purpose": self.purpose})

    def _clear_waiting(self) -> None:
        try:
            self.table.delete_item(
                Key={"publication": self.waiting_key},
                ConditionExpression="#owner = :owner",
                ExpressionAttributeNames={"#owner": "owner"},
                ExpressionAttributeValues={":owner": self.owner},
            )
        except Exception as error:  # noqa: BLE001
            if not _is_condition_failure(error):
                raise  # a marker another waiter took over is theirs to clear

    def acquire(self) -> None:
        if self.depth:
            self.depth += 1
            return
        started = self.clock()
        attempt = 0
        marked = False
        cap = INTERACTIVE_BACKOFF_CAP_SECONDS if self.interactive else BACKOFF_CAP_SECONDS
        try:
            while True:
                # Anyone but an interactive task lets one that is already waiting go first.
                if not (not self.interactive and self._interactive_ahead() and not self._outranks_marker()) and self._try_put():
                    break
                waited = self.clock() - started
                if self.interactive:
                    self._mark_waiting(started)
                    marked = True
                if waited >= self.wait_seconds:
                    holder = self.table.get_item(Key={"publication": self.key}, ConsistentRead=True).get("Item") or {}
                    raise ProjectionLeaseHeld(self.key, self.table_name, holder, waited)
                self.sleep(min(backoff_seconds(attempt, self.jitter(), cap), self.wait_seconds - waited))
                attempt += 1
        finally:
            if marked:
                self._clear_waiting()
        self.depth = 1

    def yield_to_interactive(self) -> bool:
        """Let go of the outermost hold and take it again, if an interactive task is waiting; the waiting task takes its turn in between, because taking
        the lease again defers to its marker. Returns whether it yielded. Does nothing inside a nested hold (the outer holder is the one to yield)."""
        if self.depth != 1 or self._outranks_marker() or not self._interactive_ahead():
            return False
        self.release()
        self.acquire()
        return True

    def release(self) -> None:
        if self.depth > 1:
            self.depth -= 1
            return
        if self.depth == 0:
            return
        self.depth = 0
        try:
            self.table.delete_item(
                Key={"publication": self.key},
                ConditionExpression="#owner = :owner",
                ExpressionAttributeNames={"#owner": "owner"},
                ExpressionAttributeValues={":owner": self.owner},
            )
        except Exception as error:  # noqa: BLE001
            if not _is_condition_failure(error):
                raise  # a lease that was taken over or already gone is not an error; anything else is

    def renew(self, *, force: bool = False) -> None:
        """Extend the lease. Cheap to call often: it writes only once half the time to live has passed."""
        now = self.clock()
        if not self.depth or (not force and now - self._renewed_at < self.ttl_seconds / 2):
            return
        try:
            self.table.update_item(
                Key={"publication": self.key},
                UpdateExpression="SET expiresAt = :expires",
                ConditionExpression="#owner = :owner",
                ExpressionAttributeNames={"#owner": "owner"},
                ExpressionAttributeValues={":expires": self._expiry(now), ":owner": self.owner},
            )
        except Exception as error:  # noqa: BLE001
            if _is_condition_failure(error):
                raise ProjectionLeaseLost(
                    f"The projection lease for {self.key} expired and was taken over; stopping before more writes."
                ) from error
            raise
        self._renewed_at = now

    @contextmanager
    def held(self) -> Iterator["ProjectionLease"]:
        self.acquire()
        try:
            yield self
        finally:
            self.release()


def _lock_table_name(environment: Mapping[str, str], ssm_client: Any) -> str | None:
    configured = (environment.get(TABLE_ENV) or "").strip()
    if configured:
        return configured
    if TABLE_PARAMETER in _table_name_cache:
        return _table_name_cache[TABLE_PARAMETER]
    import boto3  # provided by the Lambda runtime
    from botocore.exceptions import NoCredentialsError, NoRegionError

    try:
        ssm = ssm_client or boto3.client("ssm")
        name = ssm.get_parameter(Name=TABLE_PARAMETER)["Parameter"]["Value"]
    except (NoCredentialsError, NoRegionError):
        return None  # not an AWS context: nothing to lock against
    except Exception as error:  # noqa: BLE001
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "ParameterNotFound":
            _table_name_cache[TABLE_PARAMETER] = None
            return None
        raise
    _table_name_cache[TABLE_PARAMETER] = name
    return name


def lock_table_from_environment(environ: Mapping[str, str] | None = None, *, ssm_client: Any = None, dynamodb: Any = None) -> Any:
    """The shared lock table itself (a boto3 Table), or None when no lock table is configured. For features that keep small items in it besides leases."""
    environment = os.environ if environ is None else environ
    name = _lock_table_name(environment, ssm_client)
    if not name:
        return None
    if dynamodb is None:
        import boto3

        dynamodb = boto3.resource("dynamodb")
    return dynamodb.Table(name)


def lease_from_environment(
    environ: Mapping[str, str] | None,
    bucket: str,
    *,
    tenant_id: str | None = None,
    ssm_client: Any = None,
    dynamodb: Any = None,
    **options: Any,
) -> ProjectionLease | None:
    """The lease for the publication stored in ``bucket`` (for ``tenant_id`` on a shared stack; see ``lease_key``), or None when no lock table is configured."""
    key = lease_key(bucket, tenant_id)
    environment = os.environ if environ is None else environ
    name = _lock_table_name(environment, ssm_client)
    if not name:
        return None
    if dynamodb is None:
        import boto3

        dynamodb = boto3.resource("dynamodb")
    wait = (environment.get(WAIT_SECONDS_ENV) or "").strip()
    purpose = (environment.get(PURPOSE_ENV) or "").strip() or (
        "lambda projection" if environment.get("AWS_LAMBDA_FUNCTION_NAME") else "cli projection"
    )
    if wait:
        options.setdefault("wait_seconds", float(wait))
    options.setdefault("purpose", purpose)
    return ProjectionLease(dynamodb.Table(name), key, table_name=name, **options)
