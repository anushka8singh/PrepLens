"""The IP address of the visitor, for limits.

In production a request comes through Vercel, so the connection itself only shows
a proxy. Vercel sends the visitor's address in a header, but anyone can call our
server directly and write any header. So the header counts only together with a
secret that Vercel adds and nobody else knows.
"""

import secrets
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import get_settings

SECRET_HEADER = "x-proxy-secret"
IP_HEADER = "x-real-ip"


def client_ip(request: Request) -> str:
    if _is_from_our_proxy(request):
        address = _parse(request.headers.get(IP_HEADER, ""))
        if address:
            return address
    host = request.client.host if request.client else "unknown"
    return _parse(host) or host


ClientIp = Annotated[str, Depends(client_ip)]


def _is_from_our_proxy(request: Request) -> bool:
    secret = get_settings().proxy_secret.get_secret_value()
    given = request.headers.get(SECRET_HEADER, "")
    return bool(secret) and secrets.compare_digest(given.encode(), secret.encode())


def _parse(text: str) -> str | None:
    try:
        address: IPv4Address | IPv6Address = ip_address(text.strip())
    except ValueError:
        return None
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        # One home usually gets a whole /64, so its addresses count as one.
        return str(IPv6Network((int(address), 64), strict=False))
    return str(address)
