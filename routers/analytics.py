from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from core.client_ip import get_client_ip
from core.deps import DbSession, get_current_admin
from core.rate_limit import rate_limit
from schemas.analytics import AnalyticsSummary, TrackEvent
from services import analytics as analytics_service

public_router = APIRouter(prefix="/api/public", tags=["Site public"])

admin_router = APIRouter(
    prefix="/api/admin/analytics",
    tags=["Admin · Statistiques"],
    dependencies=[Depends(get_current_admin)],
)


@public_router.post(
    "/track",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(rate_limit("track", max_requests=120, window_seconds=60))],
)
def track(event: TrackEvent, request: Request, db: DbSession):
    """Enregistre une visite ou une action. Les robots sont ignorés silencieusement."""
    analytics_service.record_event(
        db,
        event,
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
        origin=request.headers.get("origin"),
        accept_language=request.headers.get("accept-language"),
        proxy_country=request.headers.get("cf-ipcountry") or request.headers.get("x-vercel-ip-country"),
        proxy_region=request.headers.get("x-vercel-ip-country-region"),
        proxy_city=request.headers.get("x-vercel-ip-city"),
    )


@admin_router.get("/summary", response_model=AnalyticsSummary)
def summary(db: DbSession, days: Annotated[int, Query(ge=1, le=365)] = 30):
    """Statistiques sur les `days` derniers jours (aujourd'hui inclus)."""
    return analytics_service.get_summary(db, days)
