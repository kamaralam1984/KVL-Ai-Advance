"""Client IP / user-agent resolution with an explicit trusted-proxy allowlist.

X-Forwarded-For is honoured only when the direct peer is a configured trusted
proxy (CIDR or host name such as the `web` container). Otherwise a client could
spoof its IP to evade per-IP rate limits.
"""

from __future__ import annotations

import ipaddress
import socket
import time
from dataclasses import dataclass

from fastapi import Request

from app.core.config import get_settings

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
_DNS_TTL_S = 30.0
_dns_cache: dict[str, tuple[float, frozenset[str]]] = {}


@dataclass(frozen=True)
class ClientInfo:
    ip: str | None
    user_agent: str | None


def _parse_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def _resolve(host: str) -> frozenset[str]:
    now = time.monotonic()
    cached = _dns_cache.get(host)
    if cached and now - cached[0] < _DNS_TTL_S:
        return cached[1]
    try:
        addrs = frozenset(str(info[4][0]) for info in socket.getaddrinfo(host, None))
    except OSError:
        addrs = frozenset()
    _dns_cache[host] = (now, addrs)
    return addrs


def _is_trusted(ip: str, entries: list[str]) -> bool:
    addr = ipaddress.ip_address(ip)
    for entry in entries:
        try:
            net: IPNetwork = ipaddress.ip_network(entry, strict=False)
        except ValueError:
            if ip in _resolve(entry):
                return True
            continue
        if addr in net:
            return True
    return False


def resolve_client_ip(
    peer: str | None, forwarded_for: str | None, trusted: list[str]
) -> str | None:
    peer_ip = _parse_ip(peer) if peer else None
    if peer_ip is None or not trusted or not forwarded_for or not _is_trusted(peer_ip, trusted):
        return peer_ip
    # Walk right-to-left: the first address not belonging to a trusted proxy is the client.
    for hop in reversed([h for h in forwarded_for.split(",") if h.strip()]):
        hop_ip = _parse_ip(hop)
        if hop_ip is None:
            return peer_ip
        if not _is_trusted(hop_ip, trusted):
            return hop_ip
    return peer_ip


def get_client_info(request: Request) -> ClientInfo:
    settings = get_settings()
    ip = resolve_client_ip(
        request.client.host if request.client else None,
        request.headers.get("x-forwarded-for"),
        settings.trusted_proxies,
    )
    ua = request.headers.get("user-agent")
    return ClientInfo(ip=ip, user_agent=ua[:256] if ua else None)
