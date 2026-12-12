"""Backend PEG-ALS — Fase 1: health-check + esquema de BD (appspecs.md punt 6)."""
from fastapi import FastAPI

from . import db_models as models  # noqa: F401  (registra les taules al metadata)
from .db import Base, engine
from .routers import auth, patients, users

Base.metadata.create_all(bind=engine)   # Fase 1: crea l'esquema si no existeix

app = FastAPI(title="PEG-ALS API", version="0.2.0")

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(patients.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
