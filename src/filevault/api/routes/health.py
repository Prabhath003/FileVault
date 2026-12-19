from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from filevault import __version__
from filevault.api.deps import ContainerDep
from filevault.schemas import HealthOut

router = APIRouter(tags=["ops"])
log = logging.getLogger(__name__)


@router.get("/healthz", response_model=HealthOut)
def liveness() -> HealthOut:
    """Process is up. Does not touch dependencies."""
    return HealthOut(status="ok", version=__version__)


@router.get("/readyz", response_model=HealthOut)
def readiness(container: ContainerDep, response: Response) -> HealthOut:
    """Database and storage are reachable."""
    checks: dict[str, str] = {}
    try:
        with container.db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        log.exception("database readiness check failed")
        checks["database"] = "unavailable"
    try:
        container.storage.check()
        checks["storage"] = "ok"
    except Exception:
        log.exception("storage readiness check failed")
        checks["storage"] = "unavailable"
    ready = all(v == "ok" for v in checks.values())
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthOut(status="ok" if ready else "degraded", version=__version__, checks=checks)


@router.get("/metrics", include_in_schema=False)
def metrics(container: ContainerDep) -> Response:
    if not container.settings.metrics_enabled:
        return Response(status_code=status.HTTP_404_NOT_FOUND)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
