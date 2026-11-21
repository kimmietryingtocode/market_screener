"""Resolve the real client IP, including when a reverse proxy is in front.

The rate limiters key on this. Behind Caddy, `request.client.host` is
Caddy's own address, identical for every visitor — so a single shared
bucket would meter the whole site at ten logins a minute and one person's
failed attempts would lock everyone else out. That is both useless as
protection and an outage waiting to happen.

X-Forwarded-For is only trusted when `TRUST_PROXY_HEADERS` is set, because
a directly reachable server must not believe a header the client writes:
spoofing it would give every request a fresh bucket and defeat the limit
entirely. So the header is authoritative only where we know a proxy
rewrites it, and ignored otherwise.
"""

from __future__ import annotations

from typing import Any

from app.core.config import settings


def client_ip(request: Any) -> str | None:
    direct = request.client.host if request.client else None

    if not settings.trust_proxy_headers:
        return direct

    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return direct

    # Right-most entry, not left-most. A proxy appends the address it
    # received the connection from, so anything a client sent itself ends
    # up to the left of the hop we actually trust. Reading the left-most
    # value is the classic spoofable mistake.
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    return hops[-1] if hops else direct
