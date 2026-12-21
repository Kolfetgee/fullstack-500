from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.core.config import get_app_metadata
from app.core.database import check_database_health
from app.core.errors import build_problem_response
from app.schemas.health import DatabaseHealth, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(request: Request) -> HealthResponse | JSONResponse:
    metadata = get_app_metadata()
    db_ok, _ = check_database_health()

    if not db_ok:
        return build_problem_response(
            status_code=503,
            error_code="SERVICE_UNAVAILABLE",
            title="Database Unavailable",
            detail="Database connectivity check failed.",
            type_slug="service-unavailable",
            instance=str(request.url.path),
            details={
                "service": "fullstack-500-backend",
                "version": metadata.project_version,
                "database": {
                    "status": "unavailable",
                    "available": False,
                },
            },
        )

    return HealthResponse(
        status="ok",
        service="fullstack-500-backend",
        project_name=metadata.project_name,
        version=metadata.project_version,
        architecture_version=metadata.architecture_version,
        database=DatabaseHealth(
            status="connected",
            available=True,
            dialect="postgresql",
        ),
    )
