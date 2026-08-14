"""Liveness and readiness.

Two levels, because they answer different questions. ``GET /health`` is a
liveness probe: it must stay cheap and must not touch the database, or a brief
Postgres blip gets the container killed and restarted into the same blip.
``GET /health?deep=true`` is readiness: it runs ``SELECT 1``, which is what a
compose healthcheck or a load balancer should gate traffic on.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import get_session, ping

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
async def health(
    response: Response,
    deep: bool = Query(default=False, description="Also check the database."),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str | bool]:
    """Report service health. Shallow by default."""
    body: dict[str, str | bool] = {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.version,
    }
    if not deep:
        return body

    try:
        await ping(session)
        body["database"] = "ok"
    except Exception as exc:  # noqa: BLE001 - any driver error means "not ready"
        logger.warning("deep health check failed: %s", exc)
        body["status"] = "degraded"
        body["database"] = "unavailable"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return body
