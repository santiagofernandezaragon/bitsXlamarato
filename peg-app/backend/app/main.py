"""Backend PEG-ALS — Fase 1: health-check + esquema de BD (appspecs.md punt 6)."""
from fastapi import FastAPI
from sqlalchemy import inspect, text

from . import db_models as models  # noqa: F401  (registra les taules al metadata)
from .db import Base, engine
from .routers import auth, entries, feedback, hospital, patients, predictions, users, visits

Base.metadata.create_all(bind=engine)   # Fase 1: crea l'esquema si no existeix

# Columnes afegides després de la Fase 7. create_all no altera taules que ja existeixen, així que
# les afegim a mà perquè una BD de demo ja creada continuï funcionant sense esborrar-la.
NEW_COLUMNS = {
    "patients": {"onset_date": "DATE", "diagnosis_date": "DATE", "peg_date": "DATE", "niv_date": "DATE"},
    "visits": {"alsfrs_items": "JSON"},
}


def add_missing_columns() -> None:
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in NEW_COLUMNS.items():
            have = {c["name"] for c in insp.get_columns(table)}
            for name, sql_type in cols.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"))


add_missing_columns()

app = FastAPI(title="PEG-ALS API", version="0.2.0")

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(patients.router)
app.include_router(visits.router)
app.include_router(entries.router)
app.include_router(predictions.router)
app.include_router(feedback.router)
app.include_router(hospital.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
