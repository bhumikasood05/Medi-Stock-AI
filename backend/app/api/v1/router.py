"""Central v1 router aggregating all feature routers."""

from fastapi import APIRouter

from app.api.v1 import (
    copilot,
    decisions,
    expiry,
    facilities,
    health,
    inventory,
    medicines,
    predictions,
    suppliers,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(facilities.router)
api_router.include_router(suppliers.router)
api_router.include_router(medicines.router)
api_router.include_router(inventory.router)
api_router.include_router(predictions.router)
api_router.include_router(expiry.router)
api_router.include_router(decisions.router)
api_router.include_router(copilot.router)
