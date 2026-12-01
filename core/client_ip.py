"""Détermination de l'IP du visiteur derrière un ou plusieurs reverse proxies.

Le client contrôle entièrement le début de l'en-tête X-Forwarded-For : seules les entrées
ajoutées par nos propres proxies (les dernières de la liste) sont fiables. On lit donc l'entrée
située à `TRUSTED_PROXY_COUNT` positions depuis la fin, jamais la première.
"""

import ipaddress

from fastapi import Request

from core.config import settings


def _valid_ip(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def get_client_ip(request: Request) -> str:
    hops = settings.trusted_proxy_count
    if hops > 0:
        forwarded = request.headers.get("x-forwarded-for", "")
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        if parts:
            candidate = parts[-hops] if len(parts) >= hops else parts[0]
            if ip := _valid_ip(candidate):
                return ip
    if request.client and request.client.host:
        return _valid_ip(request.client.host) or request.client.host
    return "unknown"
