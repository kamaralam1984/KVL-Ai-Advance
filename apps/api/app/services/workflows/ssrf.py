"""Outbound URL safety (spec §9.7): https only, no credentials in the URL, no private,
loopback, link-local or metadata addresses — checked at registration and again on every
call (DNS can change). Redirects are never followed."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

_TEST_ALLOW: set[str] = set()  # hostnames tests may use (resolved to a test transport)


def check(url: str) -> str | None:
    """Error message, or None when the URL is acceptable."""
    try:
        u = urlsplit(url)
    except ValueError:
        return "Not a valid URL."
    if u.scheme != "https":
        return "Only https:// endpoints are allowed."
    if u.username or u.password:
        return "Do not put credentials in the URL."
    host = (u.hostname or "").lower()
    if not host or host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        return "This host is not allowed."
    if host in _TEST_ALLOW:
        return None
    try:
        infos = socket.getaddrinfo(host, u.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        return "The host name does not resolve."
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return "Private or internal addresses are not allowed."
    return None
