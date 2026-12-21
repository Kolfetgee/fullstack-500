from fastapi import APIRouter

from app.api.health import router as health_router

from . import audit, games, inventory, procurement, reports, session, simulation, wallet

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health_router)
for group in [
    session,
    games,
    inventory,
    procurement,
    wallet,
    simulation,
    audit,
    reports,
]:
    api_v1_router.include_router(group.router)
