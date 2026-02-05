from fastapi import FastAPI
from contextlib import asynccontextmanager
from app.api.router import api_router 
from app.db.session import engine
from app.db.models import Base

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield

app = FastAPI(
    title="Luxury Task API",
    version="1.1.0",
    lifespan=lifespan
)

app.include_router(api_router, prefix="/api")
