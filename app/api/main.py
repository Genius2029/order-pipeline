from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response
from sqlalchemy import text
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.routers.auth import router as auth_router
from app.api.routers.orders import router as orders_router
from app.api.routers.products import router as products_router
from app.core.logconfig import setup_logging
from app.core.cache import cache
from app.database import get_session


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging("api")
    yield
    await cache.redis_client.aclose()


app = FastAPI(
    title="Order Pipeline",
    description="Event-driven order processing: orders, payments, stock and Telegram notifications.",
    lifespan=lifespan,
)

app.include_router(auth_router)
app.include_router(products_router)
app.include_router(orders_router)


@app.get("/", tags=["Health"])
def root():
    return {"message": "Order Pipeline API is running"}


@app.get("/health", tags=["Health"])
def health():
    """Liveness: process is alive and responding."""
    return {"status": "ok"}


@app.get("/ready", tags=["Health"])
async def ready(response: Response, session: AsyncSession = Depends(get_session)):
    """Readiness: The database is accessible. The RabbitMQ API is not required, so we are not checking it.."""
    try:
        await session.execute(text("SELECT 1"))
    except Exception:
        response.status_code = 503
        return {"status": "unavailable", "database": "down"}
    return {"status": "ok", "database": "up"}