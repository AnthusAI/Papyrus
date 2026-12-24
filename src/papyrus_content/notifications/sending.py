"""Sending as the site: the site's own SES identity and configuration set, shared with its newsletter.

* ``SiteMailer``       tags every message with the site, and names the one SES refusal that means "this set is paused"
* ``SiteEmailChannel`` Caducus's email channel plus three site rules: a paused set is a ``failed`` delivery with a reason,
  public-class mail is refused without a postal address (and carries it in the footer), and every sent message id is
  remembered so the SES event for it finds its delivery
* ``SesDeliveryEvents`` the EventBridge SES event of a message this site sent, applied to the delivery log

The newsletter reads the same configuration set's events and ignores any without a valid ``sub`` tag; this plugin ignores
any without a ``site`` tag naming this site and a ``delivery`` tag, so neither consumer touches the other's mail.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Mapping, Optional

from botocore.exceptions import ClientError, ConnectTimeoutError, EndpointConnectionError, HTTPClientError
from caducus.notify.channels.base import Outcome
from caducus.notify.channels.email import EmailChannel, Mailer
from caducus.notify.delivery_log import DeliveryLog
from caducus.notify.logs import emit
from caducus.notify.store import Store

from .settings import Settings

LOGGER = logging.getLogger("papyrus.notifications.sending")
PUBLIC_CLASS = "public"
MESSAGE_PARTITION = "MSG#"
MESSAGE_SORT = "DELIVERY"
TEST_PARTITION = "TESTMSG#"
TEST_SORT = "SEND"
TEST_RETENTION_SECONDS = 30 * 24 * 3600
#: The SES v2 ``SendEmail`` error for paused sending (botocore's sesv2 service model lists ``SendingPausedException``; the
#: model documents it for the account, and whether it also covers a configuration set is confirmed on the first forced pause).
PAUSED_CODE = "SendingPausedException"


class SendingPaused(Exception):
    """The site's configuration set has sending turned off."""


class OutcomeUnknown(Exception):
    """The provider was asked to mail a message and gave no clear answer: it may have gone."""


#: The delivery log's reason for a message nobody can say went or did not. It counts as failed and is never mailed again by itself.
UNKNOWN_REASON = "no answer from the mail provider, so it may have gone; it is not mailed again"
#: The request never reached the provider, so nothing went.
NEVER_ASKED = (ConnectTimeoutError, EndpointConnectionError)


def pause_reason(configuration_set: str) -> str:
    return f"sending is paused for configuration set {configuration_set or 'default'}"


class SiteMailer(Mailer):
    def __init__(self, inner: Mailer, site_id: str, configuration_set: str = "", once: Mailer | None = None):
        """``once`` mails public messages (the ones with unsubscribe headers): a mailer that asks the provider once and never repeats a request by itself."""
        self._inner = inner
        self._once = once or inner
        self._site_id = site_id
        self._set = configuration_set

    def send(self, *, to_address, subject, text, html, tags, headers=None):  # type: ignore[no-untyped-def]
        public = bool(headers)
        try:
            return (self._once if public else self._inner).send(
                to_address=to_address, subject=subject, text=text, html=html, tags={**tags, "site": self._site_id}, headers=headers
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") == PAUSED_CODE:
                raise SendingPaused(pause_reason(self._set)) from error
            if public and int(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0) >= 500:
                raise OutcomeUnknown(UNKNOWN_REASON) from error
            raise
        except HTTPClientError as error:
            if public and not isinstance(error, NEVER_ASKED):
                raise OutcomeUnknown(UNKNOWN_REASON) from error
            raise

    def max_send_rate(self) -> float:
        return self._inner.max_send_rate()


class _UnknownIsFinal(Mailer):
    """Records a message whose outcome is unknown as failed before the error travels on: Caducus gives the delivery back to its queue on an error, and this one must not be mailed again."""

    def __init__(self, inner: Mailer, record: Callable[[str], Any]):
        self._inner, self._record = inner, record

    def send(self, **message: Any) -> str:
        try:
            return self._inner.send(**message)
        except OutcomeUnknown as error:
            self._record(str(error))
            raise

    def max_send_rate(self) -> float:
        return self._inner.max_send_rate()


class SiteEmailChannel(EmailChannel):
    def __init__(self, store: Store, log: DeliveryLog, directory: Any, mailer: Mailer, *, postal_address: Callable[[], Optional[str]], **kwargs: Any):
        super().__init__(store, log, directory, _UnknownIsFinal(mailer, lambda reason: self._fail(self._current, reason)), **kwargs)
        self._current: Mapping[str, Any] = {}
        self._store_, self._log_, self._postal = store, log, postal_address

    def _fail(self, delivery: Mapping[str, Any], reason: str) -> Outcome:
        self._log_.advance(delivery["eventId"], delivery["deliveryId"], "failed", reason=reason)
        emit(LOGGER, "email_refused", eventId=delivery["eventId"], deliveryId=delivery["deliveryId"], reason=reason)
        return Outcome("failed", reason=reason)

    def send(self, delivery: Mapping[str, Any]) -> Outcome:
        self._current = delivery
        if delivery.get("class") == PUBLIC_CLASS:
            address = (self._postal() or "").strip()
            if not address:
                return self._fail(delivery, "postal address missing")
            self._renderer.postal_address = address  # type: ignore[attr-defined]
        try:
            outcome = super().send(delivery)
        except SendingPaused as error:
            return self._fail(delivery, str(error))
        except OutcomeUnknown as error:
            return Outcome("failed", reason=str(error))   # recorded where it happened (``_UnknownIsFinal``)
        finally:
            if hasattr(self._renderer, "postal_address"):
                self._renderer.postal_address = None  # type: ignore[attr-defined]
        if outcome.status == "duplicate" and delivery.get("class") == PUBLIC_CLASS:
            # Claimed by an earlier run of this function, which handles one message at a time. If that run recorded no answer it stopped between asking SES and writing it down.
            now = self._log_.get(delivery["eventId"], delivery["deliveryId"])
            if now is not None and now["status"] == "queued":
                return self._fail(delivery, UNKNOWN_REASON)
        if outcome.provider_message_id:
            self._store_.put(
                {
                    "pk": MESSAGE_PARTITION + outcome.provider_message_id,
                    "sk": MESSAGE_SORT,
                    "eventId": delivery["eventId"],
                    "deliveryId": delivery["deliveryId"],
                    "expiresAt": delivery["expiresAt"],
                }
            )
        return outcome


def _tag(mail: Mapping[str, Any], name: str) -> str:
    values = (mail.get("tags") or {}).get(name)
    value = values[0] if isinstance(values, list) and values else values
    return value if isinstance(value, str) else ""


def apply_ses_event(
    store: Store, log: DeliveryLog, settings: Settings, envelope: Mapping[str, Any], audience: Any = None, marks: Any = None
) -> str:
    """Apply one EventBridge SES event to the delivery log, and a permanent bounce or a complaint to the reader.

    Returns what happened."""
    detail = envelope.get("detail") or {}
    mail = detail.get("mail") or {}
    if _tag(mail, "site") == settings.site_id and _tag(mail, "kind") == "test":
        return record_test_event(store, detail)
    if _tag(mail, "site") != settings.site_id or not _tag(mail, "delivery"):
        return "ignored"
    kind = detail.get("eventType")
    if kind == "Delivery":
        status, reason = "delivered", None
    elif kind == "Bounce":
        bounce = detail.get("bounce") or {}
        permanent = bounce.get("bounceType") == "Permanent"
        status, reason = ("bounced" if permanent else "delayed"), f"{bounce.get('bounceType', 'Undetermined')} bounce"
    elif kind == "Complaint":
        status, reason = "complained", "complaint"
    elif kind == "Reject":
        status, reason = "rejected", "rejected by SES"
    elif kind == "DeliveryDelay":
        status, reason = "delayed", "delivery delayed"
    else:
        return "ignored"
    message_id = mail.get("messageId")
    row = store.get(MESSAGE_PARTITION + message_id, MESSAGE_SORT) if isinstance(message_id, str) else None
    if row is None:
        return "unknown_message"
    delivery = log.advance(row["eventId"], row["deliveryId"], status, reason=reason)
    if marks is not None:
        marks.change(row["eventId"])   # the Delivery's counts follow at the next minute
    if audience is not None and status in ("bounced", "complained"):
        audience.provider_event(delivery["recipientKey"], status)  # suppresses readers; ignores operators
    return status


def record_test_send(store: Store, message_id: str, now: float) -> None:
    """Remember that a test copy was handed to the mail provider, so the events that follow can be kept against its message id."""
    store.put({"pk": TEST_PARTITION + message_id, "sk": TEST_SORT, "sentAt": int(now), "events": [], "expiresAt": int(now) + TEST_RETENTION_SECONDS})


def record_test_event(store: Store, detail: Mapping[str, Any]) -> str:
    """Keep one SES event (Delivery, Bounce, Complaint, DeliveryDelay, Reject) against the test copy it is about. Only the type and the time are kept, never an address."""
    kind = detail.get("eventType")
    message_id = (detail.get("mail") or {}).get("messageId")
    if kind not in ("Delivery", "Bounce", "Complaint", "DeliveryDelay", "Reject") or not isinstance(message_id, str):
        return "ignored"
    if store.get(TEST_PARTITION + message_id, TEST_SORT) is None:
        return "unknown_test_message"
    at = ((detail.get(kind[0].lower() + kind[1:]) or {}).get("timestamp")) or (detail.get("mail") or {}).get("timestamp") or ""
    detail_text = (detail.get("bounce") or {}).get("bounceType") if kind == "Bounce" else None
    store.update(TEST_PARTITION + message_id, TEST_SORT, lambda row: {**(row or {}), "events": [*((row or {}).get("events") or []), {"type": kind, "at": at, **({"detail": detail_text} if detail_text else {})}]})
    return "test_" + kind.lower()
