"""Outbound-URL guard for web fetches.

`fetch_page` takes a URL from the model (which can be steered by a prompt
injection on any page it reads) and fetches it from inside the container. That is
an SSRF primitive: the same request can reach the metadata service
(`169.254.169.254`), the app's own `/health` on loopback, or anything else in the
network namespace. The previous check was `url.startswith(("http://",
"https://"))` — scheme only, no host filtering, and redirects were followed
blindly.

Rules:
- only http(s);
- an IP literal in a private/loopback/link-local/reserved range is refused;
- a hostname is resolved and *every* address it answers with must be public
  (so a name pointing at `127.0.0.1` is refused);
- callers must validate every redirect hop (see `fetch_page`).
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeUrlError(ValueError):
    """The URL points somewhere the fetcher must not dial."""


def _blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def validate_url(url: str, resolver=socket.getaddrinfo) -> str:
    """Return `url` if it is safe to fetch, else raise `UnsafeUrlError`.

    `resolver` is injectable so tests can simulate a hostname that resolves to a
    private address without a DNS server.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeUrlError("url must start with http:// or https://")

    host = parts.hostname
    if not host:
        raise UnsafeUrlError("url has no host")

    # IP literal?
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if _blocked(literal):
            raise UnsafeUrlError(f"host {host} is in a private or reserved range")
        return url

    try:
        infos = resolver(host, None)
    except OSError:
        # Cannot resolve: let the fetch fail on its own rather than claim SSRF.
        return url

    for info in infos:
        # getaddrinfo returns (family, type, proto, canonname, sockaddr)
        sockaddr = info[4]
        address = sockaddr[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if _blocked(ip):
            raise UnsafeUrlError(
                f"host {host} resolved to {address}, which is in a private or reserved range"
            )
    return url
