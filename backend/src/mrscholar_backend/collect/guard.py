"""SSRF guard: only public http(s) targets. Used for every request and every redirect hop."""

import ipaddress
import socket
from collections.abc import Callable
from urllib.parse import urlsplit

_NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
_REJECTED_V6 = (
    ipaddress.ip_network("64:ff9b:1::/48"),  # local-use NAT64
    ipaddress.ip_network("::/96"),  # IPv4-compatible (deprecated)
    ipaddress.ip_network("2001::/32"),  # Teredo
)

Resolver = Callable[[str, int], list[str]]


class BlockedUrl(Exception):
    """The URL is not allowed as a fetch target."""


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError) as exc:
        raise BlockedUrl("host name does not resolve") from exc
    return sorted({str(info[4][0]) for info in infos})


def _is_public(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None:
            ip = ip.sixtofour
        elif ip.teredo is not None:
            return False
        elif ip in _NAT64_WELL_KNOWN:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif any(ip in net for net in _REJECTED_V6):
            return False
    return ip.is_global and not ip.is_multicast


def check_url(url: str, resolver: Resolver = system_resolver) -> tuple[str, str, int]:
    """Validate ``url``. Returns (scheme, host, port). Raises BlockedUrl."""
    scheme, host, port, _addresses = resolve_url(url, resolver)
    return scheme, host, port


def resolve_url(url: str, resolver: Resolver = system_resolver) -> tuple[str, str, int, list[str]]:
    """Validate ``url`` and resolve it once. Returns (scheme, host, port, public addresses).

    The caller must connect to one of the returned addresses (not resolve again), so that a
    DNS answer that changes after this check cannot redirect the request to a private target.
    """
    if not isinstance(url, str) or len(url) > 2048 or any(ord(c) < 33 for c in url):
        raise BlockedUrl("malformed URL")
    try:
        parts = urlsplit(url)
        port = parts.port
        host = parts.hostname
    except ValueError as exc:
        raise BlockedUrl("malformed URL") from exc
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        raise BlockedUrl("only http and https URLs are allowed")
    if not host:
        raise BlockedUrl("URL has no host")
    if parts.username is not None or parts.password is not None:
        raise BlockedUrl("credentials in URL are not allowed")
    host = host.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise BlockedUrl("local host names are not allowed")
    port = port or (443 if scheme == "https" else 80)
    try:
        addresses = [str(ipaddress.ip_address(host))]
    except ValueError:
        addresses = resolver(host, port)
    if not addresses or not all(_is_public(a) for a in addresses):
        raise BlockedUrl("target address is not a public address")
    return scheme, host, port, addresses
