from fastapi import APIRouter
from app.api.endpoints import tasks, healthcheck

api_router = APIRouter()

api_router.include_router(tasks.router, prefix="/tasks", tags=["Tasks"])

api_router.include_router(healthcheck.router, tags=["Healthcheck"])