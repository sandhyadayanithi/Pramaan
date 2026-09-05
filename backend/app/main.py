import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import models  # noqa: F401  - registers the tables on Base.metadata
from app.database import Base, engine
from app.routes.devices import router as devices_router
from app.routes.audit import router as audit_router
from app.services.redis_service import redis_status

# Without this the application loggers have no handler, so every logger.info() in the
# services (device registration, SSH collection, Redis state) is silently discarded.
# Uvicorn's own loggers do not propagate to the root, so its output is unaffected.
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(levelname)s:     %(name)s - %(message)s",
)

logger = logging.getLogger(__name__)


def create_tables() -> None:
    """Create any missing tables so a fresh database is usable immediately.

    A failure here is not fatal: the standard workflow falls back to the built-in device
    catalog and the external workflow needs no database at all.
    """
    try:
        Base.metadata.create_all(bind=engine)
        logger.info("Database schema ready (%s).", ", ".join(sorted(Base.metadata.tables)))
    except Exception as err:
        logger.warning(
            "Could not create the database schema (%s: %s). Standard devices will come from "
            "the built-in catalog.",
            type(err).__name__,
            err,
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Prepare the datastores up front so their state is known before the first request.

    External devices are held in Redis, so a silent outage there is the difference
    between a device surviving across requests and only living in this process.
    """
    create_tables()

    status = redis_status()
    if status["connected"]:
        logger.info("Redis ready at %s:%s (db %s).", status["host"], status["port"], status["db"])
    else:
        logger.warning(
            "Redis unavailable at %s:%s (%s). External devices will be kept in this process only; "
            "run the API with a single worker until Redis is back.",
            status["host"],
            status["port"],
            status["error"],
        )
    yield


app = FastAPI(title="Pramaan API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(devices_router, prefix="/api")
app.include_router(audit_router, prefix="/api")