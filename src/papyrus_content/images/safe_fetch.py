"""The one safe fetch of a picture at a web address (PPY-24a00d; design: PPY-83bba1). ``images candidates create --url`` uses it, and so does PPY-f1e4c4 (localise an external picture).

It runs in the image-service function and never in the tools function. What it will not do, and why:

* Only ``https`` on port 443, with no user name or password in the address. A plain address can be changed on the way, and another port is a way to reach a service that was not meant to be.
* It resolves the host once per address and checks every address the name gives, IPv4 and IPv6: a name that resolves to even one address that is not public is refused. It then connects to an
  address that was checked, with the host name only for the TLS handshake, so a second lookup cannot change the target.
* The ranges it refuses are the special-use ranges of RFC 6890 and its IPv6 counterpart (``REFUSED_RANGES``): loopback, private, link-local (the metadata address 169.254.169.254 is in it),
  carrier-grade NAT, multicast, unspecified, documentation, benchmarking, reserved and the address forms that carry an IPv4 address inside an IPv6 one (mapped, NAT64, 6to4).
* A redirect is followed through the same checks as the first address. At most ``MAX_REDIRECTS`` (three) are followed, and an address seen twice is a loop and is refused. Three because a picture is
  a hop or two from its host (a moved file, then a CDN), and every further hop is another host to resolve, check and wait for inside the deadline, so a longer chain is refused, not followed.
* The body is read as a stream and reading stops at the size limit (``picture_limits.MAX_PICTURE_BYTES``); the declared length is not trusted.
* The type comes from the bytes (``picture_checks.sniff_type``), never from the server's ``Content-Type``. SVG is refused: a stranger's SVG can carry script.
* No cookies, no credentials and no forwarded headers are sent, only a plain client name; nothing the server sets is kept.
* The time is short: ``SOCKET_SECONDS`` for each read and ``DEADLINE_SECONDS`` for the whole fetch, so a slow server cannot hold the function.

Nothing here reaches storage. ``fetch`` answers with the bytes, and the caller judges and stores them. Tests give the resolver, the connection and the TLS context; none calls the internet.
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import SplitResult, urljoin, urlsplit

from papyrus_content.picture_limits import MAX_PICTURE_BYTES

from .picture_checks import sniff_type

#: What a picture host sees: a name, a version and a contact address, as Wikimedia's User-Agent policy asks.
CLIENT_NAME = "PapyrusPictureFetch/1 (+https://github.com/AnthusAI/Papyrus)"
SOCKET_SECONDS = 5.0
DEADLINE_SECONDS = 10.0
PICTURE_ACCEPT_HEADER = "image/avif,image/webp,image/png,image/jpeg,image/gif"
MAX_REDIRECTS = 3
CHUNK_BYTES = 64 * 1024
FETCHABLE_TYPES_TEXT = "PNG, JPEG, GIF, WebP or AVIF"
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
HOST_REFUSED_STATUSES = (403, 429)
HOST_REFUSED_TEXT = ("The picture's host refused the server's fetch (it answered {status} {reason}). You can still add the picture: download it, then run "
                     "`papyrus images candidates create ... --file <path>` on the command line, or, if the site offers the `files request` command, use `files request` to get an upload box.")

REFUSED_RANGES: tuple[tuple[str, str], ...] = (
    ("0.0.0.0/8", "this network (unspecified)"), ("10.0.0.0/8", "private"), ("100.64.0.0/10", "carrier-grade NAT"), ("127.0.0.0/8", "loopback"),
    ("169.254.0.0/16", "link-local (the metadata address is in it)"), ("172.16.0.0/12", "private"), ("192.0.0.0/24", "reserved for protocol assignments"),
    ("192.0.2.0/24", "documentation"), ("192.88.99.0/24", "reserved (6to4 relay)"), ("192.168.0.0/16", "private"), ("198.18.0.0/15", "benchmarking"),
    ("198.51.100.0/24", "documentation"), ("203.0.113.0/24", "documentation"), ("224.0.0.0/4", "multicast"), ("240.0.0.0/4", "reserved"),
    ("::/128", "unspecified"), ("::1/128", "loopback"), ("64:ff9b::/96", "NAT64, which carries an IPv4 address"), ("64:ff9b:1::/48", "local-use NAT64"),
    ("100::/64", "discard-only"), ("2001::/23", "reserved for protocol assignments"), ("2001:db8::/32", "documentation"), ("2002::/16", "6to4, which carries an IPv4 address"),
    ("3fff::/20", "documentation"), ("fc00::/7", "private (unique local)"), ("fe80::/10", "link-local"), ("fec0::/10", "site-local (deprecated)"), ("ff00::/8", "multicast"),
)
_REFUSED = tuple((ipaddress.ip_network(text), reason) for text, reason in REFUSED_RANGES)


class FetchRefused(Exception):
    """The picture will not be fetched. The message says why in plain words."""


class HostAnsweredWithStatus(FetchRefused):
    """The host was reached and answered with an HTTP status other than 200, so a caller can tell a missing file from a host that would not say."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Fetched:
    """A picture's bytes and its type read from them. ``address`` is the one asked for; ``final_address`` the one that answered after any redirects."""
    data: bytes
    media_type: str
    address: str
    final_address: str


def refused_range(address: str) -> str | None:
    """Why an IP address may not be fetched, or None when it is public. An IPv4 address inside an IPv6 one is judged as the IPv4 address."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return "not an address"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    for network, reason in _REFUSED:
        if ip.version == network.version and ip in network:
            return reason
    return None if ip.is_global else "not a public address"


def check_address_text(address: str) -> SplitResult:
    """What can be said about an address without asking the network: https only, port 443, no user name or password, and an address written as an IP number must be a public one."""
    try:
        parts = urlsplit(address.strip())
        host, port = parts.hostname, parts.port
    except ValueError:
        raise FetchRefused(f"{address[:200]} is not a web address.") from None
    if parts.scheme.lower() != "https":
        raise FetchRefused(f"Only https addresses are fetched, and {address[:200]} is not one.")
    if not host:
        raise FetchRefused(f"{address[:200]} names no host.")
    if parts.username is not None or parts.password is not None:
        raise FetchRefused("An address with a user name or password is not fetched: no credentials are sent.")
    if port not in (None, 443):
        raise FetchRefused(f"Only port 443 is fetched, and {address[:200]} asks for {port}.")
    reason = refused_range(host)
    if reason not in (None, "not an address"):
        raise FetchRefused(f"{host} is a {reason} address, and only public addresses are fetched.")
    return parts


def resolve_host(host: str) -> list[str]:
    """Every address the name gives, once, as text."""
    try:
        found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise FetchRefused(f"The host {host} could not be found ({error.strerror or error}).") from None
    return list(dict.fromkeys(str(entry[4][0]) for entry in found))


def open_socket(address: str, port: int, timeout: float) -> socket.socket:
    return socket.create_connection((address, port), timeout=timeout)


class _CheckedConnection(http.client.HTTPSConnection):
    """An HTTPS connection to one address that was checked; the host name is for the handshake and the Host header only."""

    def __init__(self, host: str, address: str, connect: Callable[[str, int, float], socket.socket], context: ssl.SSLContext, timeout: float):
        super().__init__(host, 443, timeout=timeout, context=context)
        self._checked_address, self._open = address, connect

    def connect(self) -> None:
        raw = self._open(self._checked_address, 443, self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


class SafeFetcher:
    def __init__(self, *, resolve: Callable[[str], list[str]] = resolve_host, connect: Callable[[str, int, float], socket.socket] = open_socket,
                 tls_context: ssl.SSLContext | None = None, max_bytes: int = MAX_PICTURE_BYTES, socket_seconds: float = SOCKET_SECONDS,
                 deadline_seconds: float = DEADLINE_SECONDS, max_redirects: int = MAX_REDIRECTS, clock: Callable[[], float] = time.monotonic):
        self.resolve, self.connect, self.tls_context = resolve, connect, tls_context or ssl.create_default_context()
        self.max_bytes, self.socket_seconds, self.deadline_seconds, self.max_redirects, self.clock = max_bytes, socket_seconds, deadline_seconds, max_redirects, clock

    def _checked_addresses(self, host: str) -> list[str]:
        addresses = self.resolve(host)
        if not addresses:
            raise FetchRefused(f"The host {host} has no address.")
        for address in addresses:
            reason = refused_range(address)
            if reason is not None:
                raise FetchRefused(f"{host} resolves to {address}, a {reason} address, and only public addresses are fetched.")
        return addresses

    def _connection(self, host: str, addresses: list[str]) -> _CheckedConnection:
        """A connection to the first checked address that answers. Only addresses that passed the check are tried."""
        failure: Exception | None = None
        for address in addresses:
            connection = _CheckedConnection(host, address, self.connect, self.tls_context, self.socket_seconds)
            try:
                connection.connect()
                return connection
            except (OSError, ssl.SSLError) as error:
                connection.close()
                failure = error
        raise FetchRefused(f"Could not connect to {host}: {failure}.")

    def _read(self, response: http.client.HTTPResponse, started: float) -> bytes:
        body = bytearray()
        while True:
            if self.clock() - started > self.deadline_seconds:
                raise FetchRefused(f"The server was too slow: the whole fetch may take at most {self.deadline_seconds:.0f} seconds.")
            chunk = response.read(min(CHUNK_BYTES, self.max_bytes + 1 - len(body)))
            if not chunk:
                return bytes(body)
            body.extend(chunk)
            if len(body) > self.max_bytes:
                raise FetchRefused(f"The picture is larger than the size limit of {self.max_bytes // (1024 * 1024)} MB; reading stopped there.")

    def fetch(self, address: str) -> Fetched:
        data, final_address = self.fetch_bytes(address, accept=PICTURE_ACCEPT_HEADER)
        return self._judged(data, address, final_address)

    def fetch_bytes(self, address: str, *, accept: str) -> tuple[bytes, str]:
        """The body and the address that answered, through every check but the picture's own: for an answer about a picture, such as a platform's oEmbed document."""
        started = self.clock()
        current, seen = address.strip(), set()
        for hop in range(self.max_redirects + 1):
            parts = check_address_text(current)
            where = parts._replace(fragment="").geturl()
            if where in seen:
                raise FetchRefused("The address redirects back to an address it already went through, which is a loop.")
            seen.add(where)
            addresses = self._checked_addresses(parts.hostname)
            connection = self._connection(parts.hostname, addresses)
            try:
                connection.request("GET", (parts.path or "/") + (f"?{parts.query}" if parts.query else ""),
                                   headers={"User-Agent": CLIENT_NAME, "Accept": accept, "Accept-Encoding": "identity", "Connection": "close"})
                response = connection.getresponse()
                if response.status in REDIRECT_STATUSES:
                    location = response.getheader("Location")
                    if not location:
                        raise FetchRefused(f"The server answered {response.status} with no address to go to.")
                    current = urljoin(current, location)
                    continue
                if response.status != 200:
                    if response.status in HOST_REFUSED_STATUSES:
                        raise HostAnsweredWithStatus(response.status, HOST_REFUSED_TEXT.format(status=response.status, reason=response.reason))
                    raise HostAnsweredWithStatus(response.status, f"The server answered {response.status} {response.reason}, not the picture.")
                data = self._read(response, started)
            except (OSError, ssl.SSLError, http.client.HTTPException) as error:
                raise FetchRefused(f"The picture could not be fetched ({type(error).__name__}: {str(error)[:120]}).") from None
            finally:
                connection.close()
            return data, current
        raise FetchRefused(f"The address redirects more than {self.max_redirects} times, which is more than a picture needs.")

    @staticmethod
    def _judged(data: bytes, address: str, final_address: str) -> Fetched:
        if not data:
            raise FetchRefused("The server sent no body.")
        media_type = sniff_type(data)
        if media_type == "image/svg+xml":
            raise FetchRefused("An SVG is not taken from a web address, because a stranger's SVG can carry script. Download it, look at it, and bring it in as a file.")
        if media_type is None:
            raise FetchRefused(f"The address is not a {FETCHABLE_TYPES_TEXT} picture: its type is read from the bytes, not from what the server said, and these are not one of those.")
        return Fetched(data, media_type, address, final_address)
