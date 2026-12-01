"""Limiteur de débit en mémoire (fenêtre glissante) pour protéger auth et routes publiques.

Les compteurs vivent dans le processus : avec plusieurs workers/instances, chaque processus a
les siens. Suffisant pour une instance unique ; passer à Redis en cas de mise à l'échelle.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from core.client_ip import get_client_ip

_lock = threading.Lock()
_buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_MAX_BUCKETS = 50_000


def reset_rate_limits() -> None:
    """Vide tous les compteurs (utile entre les tests unitaires)."""
    with _lock:
        _buckets.clear()


def _purge_expired(now: float) -> None:
    """Évite une croissance mémoire illimitée quand de nombreuses IP différentes se succèdent."""
    for key in [k for k, bucket in _buckets.items() if not bucket or bucket[-1] < now - 3600]:
        del _buckets[key]


def check_rate_limit(scope: str, key: str, max_requests: int, window_seconds: int) -> None:
    """Compte une tentative pour (scope, key) et lève HTTP 429 si la limite est dépassée."""
    now = time.monotonic()
    cutoff = now - window_seconds
    with _lock:
        if len(_buckets) > _MAX_BUCKETS:
            _purge_expired(now)
        bucket = _buckets[(scope, key)]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Trop de tentatives. Veuillez réessayer dans quelques instants.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)


def rate_limit(scope: str, max_requests: int, window_seconds: int):
    """Dépendance FastAPI limitant le débit par adresse IP du client."""

    def _dependency(request: Request) -> None:
        check_rate_limit(scope, get_client_ip(request), max_requests, window_seconds)

    return _dependency
