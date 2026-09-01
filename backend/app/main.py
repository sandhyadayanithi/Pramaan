from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.devices import router as devices_router
from app.routes.audit import router as audit_router

app = FastAPI(title="Pramaan API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(devices_router, prefix="/api")
app.include_router(audit_router, prefix="/api")