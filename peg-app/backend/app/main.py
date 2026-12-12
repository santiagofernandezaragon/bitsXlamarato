"""Backend PEG-ALS — Fase 1: health-check + esquema de BD (appspecs.md punt 6)."""
from fastapi import FastAPI

from . import models  # noqa: F401  (registra les taules al metadata)
from .db import Base, engine

Base.metadata.create_all(bind=engine)   # Fase 1: crea l'esquema si no existeix

app = FastAPI(title="PEG-ALS API", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
