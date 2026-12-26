"""Assembling Caducus's collaborators for one site, with the site's own renderer.

``assemble`` takes the stores and clients as arguments so specs and tests run on the package's in-memory fakes;
``build_runtime`` creates the real AWS ones from the function environment. Both give the same ``Runtime``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import formataddr
from typing import TYPE_CHECKING, Any, Callable, Mapping

from caducus.notify.audience import AudienceDirectory, AudienceKeys, DnsDomainChecker, DomainChecker, PublicAudience
from caducus.notify.catalog import Catalog, load_host_catalog
from caducus.notify.channels.email import EmailChannel, Mailer, Pacer, SesMailer
from caducus.notify.channels.x import Guard, Http, PriceTable, TokenProvider, UrllibHttp, XChannel
from caducus.notify.delivery_log import DeliveryLog
from caducus.notify.directory import Directory
from caducus.notify.grouping import Dispatcher
from caducus.notify.incidents import IncidentTracker
from caducus.notify.kinds import load_registry
from caducus.notify.queues import Queues, SqsQueues
from caducus.notify.routing import Router
from caducus.notify.store import DynamoStore, Store
from caducus.notify.triage import TriageSettings

from papyrus_content.announcements.caducus_linkedin import CaducusLinkedInBroadcaster, LinkedInDirectory, LinkedInGuard, LinkedInTokens
from papyrus_content.announcements.caducus_x import RECENT_POSTS_READ, CaducusBroadcaster, SettingsPrices, SiteAccounts
from papyrus_content.newsletter.postal import PostalAddress
from papyrus_content.notifications.lazy_directory import LazyOperatorDirectory

from .legacy_links import LegacyLinks
from .public import audience_settings
from .renderer import ThemedRenderer
from .sending import SiteEmailChannel, SiteMailer
from .email_handover import FanOutPages, Marks
from .settings import Settings

if TYPE_CHECKING:
    from caducus.notify.channels.linkedin import LinkedInChannel

#: Where ``notification-kinds.json`` (the plugin's own kinds) ships inside the bundle.
#: How long one request to X may take (the same as the account connection's own calls).
X_HTTP_TIMEOUT_SECONDS = 20
CONFIG_DIRECTORY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


@dataclass
class XWiring:
    """What the ``x`` channel needs from the host (Caducus's contract, ``caducus.notify.channels.x``): the account connection's status (the site's one connected account), the token provider,
    the guard (pause and budget), the price table and the transport. ``http`` and ``base_url`` are X's; a spec points them at a server on localhost."""

    connection: Callable[[], Mapping[str, Any]]
    tokens: TokenProvider
    guard: Guard
    prices: PriceTable | SettingsPrices
    http: Http
    base_url: str = "https://api.x.com"
    recent_count: int = RECENT_POSTS_READ


#: The Linkedin-Version header Caducus sends (YYYYMM). LinkedIn retires a version after about a year, so this is bumped when Caducus's LinkedIn channel moves to a newer one.
LINKEDIN_API_VERSION = "202601"
LINKEDIN_API_BASE = "https://api.linkedin.com"


@dataclass
class LinkedInWiring:
    """What Caducus's ``linkedin`` channel needs from the host: the connection's status (its one author), the token provider, the guard (mode and pause) and the transport."""

    status: Callable[[], Mapping[str, Any]]
    tokens: TokenProvider
    guard: Guard
    http: Http
    api_version: str = LINKEDIN_API_VERSION
    base_url: str = LINKEDIN_API_BASE


@dataclass
class Runtime:
    settings: Settings
    store: Store
    router: Router
    catalog: Catalog
    email: EmailChannel
    log: DeliveryLog
    audience: PublicAudience
    keys: AudienceKeys
    #: The pages of each Delivery's audience and the attempts whose record changed since they were settled (``email_handover.py``).
    pages: FanOutPages
    marks: Marks
    #: Old newsletter links, only while the migration's alias period runs (``legacy_links.py``; deleted after).
    legacy: LegacyLinks | None = None
    #: An address's recipient key in this site's table (the migration tool names its rows by it).
    recipient_key: Callable[[str], str] = lambda address: address
    #: Caducus's ``x`` channel and the broadcaster over it, only where the site is wired for X (``XWiring``); None otherwise, and an event for X is then refused as having no audience.
    x: XChannel | None = None
    broadcaster: CaducusBroadcaster | None = None
    #: Caducus's ``linkedin`` channel and the broadcaster over it, only where the site is wired for LinkedIn (``LinkedInWiring``).
    linkedin: "LinkedInChannel | None" = None
    linkedin_broadcaster: CaducusLinkedInBroadcaster | None = None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def assemble(
    settings: Settings,
    *,
    store: Store,
    queues: Queues,
    directory: Directory,
    mailer: Mailer,
    clock: Callable[[], datetime] = utcnow,
    retention_days: int = 90,
    pacer: Pacer | None = None,
    postal_address: Callable[[], str | None] = lambda: None,
    key_secret: str,
    domains: DomainChecker,
    unsuppress: Callable[[str], None] | None = None,
    legacy_token_key: bytes | None = None,
    x: XWiring | None = None,
    linkedin: LinkedInWiring | None = None,
    once_mailer: Mailer | None = None,
) -> Runtime:
    """``key_secret`` is the site's recipient-key secret (the SSM SecureString the directory also reads). ``once_mailer`` mails public messages: it asks the provider once and never repeats
    a request by itself (``mailer`` when none is given)."""
    kinds = load_registry(CONFIG_DIRECTORY)
    catalog = load_host_catalog(CONFIG_DIRECTORY)
    log = DeliveryLog(store, clock, retention_days)
    pages = FanOutPages(queues, store, log.expires_at)
    accounts_directory = SiteAccounts(x.connection, directory) if x is not None else directory
    if linkedin is not None:
        accounts_directory = LinkedInDirectory(linkedin.status, accounts_directory)
    readers = AudienceDirectory(accounts_directory)
    # The audience raises its confirmation through the router, and the router fans public kinds out over the audience.
    audience_keys = AudienceKeys.from_secret(key_secret)
    audience = PublicAudience(
        store,
        audience_settings(settings, unsuppress),
        audience_keys,
        domains,
        clock,
        lambda detail: router.handle_detail(detail),
    )
    readers.audience = audience
    router = Router(
        store=store,
        kinds=kinds,
        log=log,
        directory=readers,
        audience=audience,
        fanout_queues=pages,
        dispatcher=Dispatcher(store, log, queues, kinds, clock),
        incidents=IncidentTracker(store, clock),
        catalog=catalog,
        triage=TriageSettings(portal_url="", role_name="", accounts={}, sites={}),
        clock=clock,
    )
    email = SiteEmailChannel(
        store,
        log,
        readers,
        SiteMailer(mailer, settings.site_id, settings.configuration_set, once=once_mailer),
        postal_address=postal_address,
        pacer=pacer,
        renderer=ThemedRenderer(settings),
        audience=audience,
    )
    x_channel = broadcaster = None
    if x is not None:
        x_channel = XChannel(store, log, readers, tokens=x.tokens, prices=x.prices, guard=x.guard, clock=clock, http=x.http, recent_count=x.recent_count, base_url=x.base_url)
        broadcaster = CaducusBroadcaster(router, log, x_channel, settings.site_id, clock)
    linkedin_channel = linkedin_broadcaster = None
    if linkedin is not None:
        from caducus.notify.channels.linkedin import LinkedInChannel   # only a site wired for LinkedIn needs the release that has it

        linkedin_channel = LinkedInChannel(store, log, readers, tokens=linkedin.tokens, guard=linkedin.guard, clock=clock, http=linkedin.http, api_version=linkedin.api_version, base_url=linkedin.base_url)
        linkedin_broadcaster = CaducusLinkedInBroadcaster(router, log, linkedin_channel, settings.site_id, clock)
    return Runtime(
        x=x_channel, broadcaster=broadcaster, linkedin=linkedin_channel, linkedin_broadcaster=linkedin_broadcaster,
        settings=settings, store=store, router=router, catalog=catalog, email=email, log=log, audience=audience, keys=audience_keys,
        pages=pages, marks=Marks(store, clock, log.expires_at),
        recipient_key=audience_keys.recipient,
        legacy=LegacyLinks(legacy_token_key, audience, lambda: clock().timestamp()) if legacy_token_key else None,
    )


def require_native_image_support(announcement_settings: Mapping[str, object], x_channel_type: type) -> None:
    """Fail closed if the site opts into native covers but its installed Caducus cannot upload them."""
    if announcement_settings.get("requireNativeImage") and not getattr(x_channel_type, "NATIVE_IMAGE_UPLOAD_SUPPORTED", False):
        raise RuntimeError("This Caducus release cannot attach required native cover images; no X post was sent.")


def build_runtime(environment: Mapping[str, str] = os.environ) -> Runtime:
    import boto3
    from botocore.config import Config

    settings = Settings.from_environment(environment)
    ssm = boto3.client("ssm")
    sesv2 = boto3.client("sesv2")
    sender = formataddr((settings.from_name, settings.from_address))
    mailer = SesMailer(sesv2, sender, settings.configuration_set)
    # A public message is asked for once: botocore repeats a request it got no answer to, and SES may have accepted the first one. Caducus waits out a throttle itself.
    once_mailer = SesMailer(boto3.client("sesv2", config=Config(retries={"total_max_attempts": 1})), sender, settings.configuration_set)
    key_secret = ssm.get_parameter(Name=environment["RECIPIENT_KEY_PARAMETER"], WithDecryption=True)["Parameter"]["Value"]

    legacy_token_key = None
    if settings.legacy_newsletter_key_parameter:
        from papyrus_content.newsletter.keys import derive_keys

        legacy_secret = ssm.get_parameter(Name=settings.legacy_newsletter_key_parameter, WithDecryption=True)["Parameter"]["Value"]
        legacy_token_key = derive_keys(legacy_secret).token

    def unsuppress(address: str) -> None:
        """A reader lifted a bounce or complaint by opting in again: clear the SES account suppression list too."""
        try:
            sesv2.delete_suppressed_destination(EmailAddress=address)
        except sesv2.exceptions.NotFoundException:
            pass
    return assemble(
        settings,
        store=DynamoStore(boto3.resource("dynamodb").Table(environment["TABLE_NAME"])),
        queues=SqsQueues(boto3.client("sqs"), {"email": environment["EMAIL_QUEUE_URL"], **({"x": environment["X_QUEUE_URL"]} if environment.get("X_QUEUE_URL") else {}),
                                                              **({"linkedin": environment["LINKEDIN_QUEUE_URL"]} if environment.get("LINKEDIN_QUEUE_URL") else {})}),
        directory=LazyOperatorDirectory(ssm, environment["OPERATORS_PARAMETER"], key_secret),
        mailer=mailer,
        once_mailer=once_mailer,
        retention_days=int(environment.get("RETENTION_DAYS", "90")),
        pacer=Pacer(mailer.max_send_rate),
        postal_address=PostalAddress(settings.site_id, ssm).resolve,
        key_secret=key_secret,
        domains=DnsDomainChecker(),
        unsuppress=unsuppress,
        legacy_token_key=legacy_token_key,
        x=x_wiring(environment, ssm) if wired_for_x(environment) else None,
        linkedin=linkedin_wiring(environment, ssm) if wired_for_linkedin(environment) else None,
    )


def wired_for_x(environment: Mapping[str, str]) -> bool:
    """Only a function provisioned with the announcements stores (``X_CONNECTION_TABLE``) builds the X channel; the router, email, flush and SES functions share the x queue name
    but have no grant for those stores, and building the channel there would fail every cold start (the signup route answered 502)."""
    return bool(environment.get("X_QUEUE_URL") and environment.get("X_CONNECTION_TABLE"))


def wired_for_linkedin(environment: Mapping[str, str]) -> bool:
    """Only a function provisioned with the LinkedIn connection table builds the LinkedIn channel. It has its own variables (not X's), so a LinkedIn function is never wired for X, whose settings, spend ledger and token parameters its role does not hold."""
    return bool(environment.get("LINKEDIN_QUEUE_URL") and environment.get("LINKEDIN_CONNECTION_TABLE"))


def linkedin_wiring(environment: Mapping[str, str], ssm: Any) -> LinkedInWiring:
    """The site's LinkedIn connection and token provider, read from the ``announcements`` function's own table row (``linkedin``) and encrypted parameters."""
    import time

    import boto3

    from papyrus_content.announcements.linkedin_account import ConnectionRowPauses, LinkedInAccounts, LinkedInEndpoints
    from papyrus_content.announcements.stores import DynamoConnection, SsmParameters

    connection = DynamoConnection(boto3.resource("dynamodb").Table(environment["LINKEDIN_CONNECTION_TABLE"]), time.time, connection_id="linkedin")
    accounts = LinkedInAccounts(site_id=environment["SITE_ID"], endpoints=LinkedInEndpoints(), parameters=SsmParameters(ssm), connection=connection, pauses=ConnectionRowPauses(connection),
                                lease_seconds=float(environment["LINKEDIN_REFRESH_LEASE_SECONDS"]))
    return LinkedInWiring(status=accounts.status, tokens=LinkedInTokens(accounts), guard=LinkedInGuard(accounts.status), http=UrllibHttp(timeout=X_HTTP_TIMEOUT_SECONDS))


def x_wiring(environment: Mapping[str, str], ssm: Any) -> XWiring:
    """The site's X connection, token provider, guard and price table, read from the stores of the ``announcements`` function (its two model tables, the spend counter and the SSM
    parameters). The consumer has no signed-in person, so it reads them directly with its own role, as that function does."""
    import time

    import boto3

    from papyrus_content.announcements.channel import CaducusTokens
    from papyrus_content.announcements.guard import SpendGuard
    from papyrus_content.announcements.settings import AnnouncementSettings
    from papyrus_content.announcements.spend import ledger_from_environment
    from papyrus_content.announcements.stores import DynamoConnection, DynamoSettings, SsmParameters
    from papyrus_content.announcements.x_account import XAccounts, XEndpoints

    dynamodb = boto3.resource("dynamodb")
    announcement_settings = AnnouncementSettings(DynamoSettings(dynamodb.Table(environment["ANNOUNCEMENT_SETTINGS_TABLE"]), time.time), time.time)
    require_native_image_support(announcement_settings.read(), XChannel)
    accounts = XAccounts(
        site_id=environment["SITE_ID"],
        endpoints=XEndpoints(authorize_url=environment["X_AUTHORIZE_URL"], token_url=environment["X_TOKEN_URL"], revoke_url=environment["X_REVOKE_URL"], api_base=environment["X_API_BASE"]),
        parameters=SsmParameters(ssm), connection=DynamoConnection(dynamodb.Table(environment["X_CONNECTION_TABLE"]), time.time), pauses=announcement_settings,
        lease_seconds=float(environment["X_REFRESH_LEASE_SECONDS"]),
    )
    return XWiring(
        connection=accounts.status, tokens=CaducusTokens(accounts), guard=SpendGuard(ledger_from_environment(environment, ssm=ssm), announcement_settings),
        prices=SettingsPrices(announcement_settings.read), http=UrllibHttp(timeout=X_HTTP_TIMEOUT_SECONDS), base_url=environment["X_API_BASE"],
    )


def x_broadcaster(environment: Mapping[str, str] = os.environ) -> CaducusBroadcaster | None:
    """The site's Broadcaster over Caducus's ``x`` channel, or None where the site's config does not provide one (no ``X_QUEUE_URL``): X is then not wired and a site set to On refuses to run
    (``announcements.x_delivery``)."""
    return build_runtime(environment).broadcaster if wired_for_x(environment) else None


def linkedin_broadcaster(environment: Mapping[str, str] = os.environ) -> CaducusLinkedInBroadcaster | None:
    return build_runtime(environment).linkedin_broadcaster if wired_for_linkedin(environment) else None


_RUNTIME: Runtime | None = None


def runtime() -> Runtime:
    global _RUNTIME
    if _RUNTIME is None:
        _RUNTIME = build_runtime()
    return _RUNTIME
