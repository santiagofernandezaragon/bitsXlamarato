"""Dades de demo: usuaris i dos pacients FICTICIS amb les seves visites i prediccions.

    docker compose exec backend python -m app.seed_demo

Es pot executar més d'una vegada: el que ja existeix no es toca ni es duplica. NOMÉS per a la demo:
les contrasenyes són públiques. Els pacients són inventats, no surten de cap dataset.
"""
from __future__ import annotations

import asyncio
import sys
from datetime import date, timedelta

from sqlalchemy.orm import Session

from .alsfrs import ITEMS, subscore, total
from .auth import hash_password
from .db_models import Patient, User, Visit
from .services.prediction import predict_for_new_data

PATIENT_OF_USER = "DEMO-BULBAR"      # la fitxa que veu l'usuari `pacient`

# Dates en dies abans d'avui, perquè la demo no caduqui (última visita: ahir).
# Visita: (dies, 12 ítems de l'ALSFRS-R en ordre, FVC %, pes kg)
PATIENTS = {
    "DEMO-BULBAR": {        # inici bulbar, deglució i pes a la baixa: risc de PEG alt (ambre)
        "data": dict(age=66, sex="F", onset_site="bulbar", height_cm=160), "onset": 367, "diagnosis": 206,
        "visits": [(183, [3, 3, 3, 4, 4, 4, 4, 4, 4, 4, 4, 4], 88, 62.0),
                   (92, [2, 2, 3, 4, 4, 4, 4, 4, 4, 4, 4, 4], 82, 59.5),
                   (1, [1, 2, 2, 3, 4, 3, 4, 4, 3, 4, 4, 4], 75, 56.5)]},
    "DEMO-ESTABLE": {       # inici espinal, evolució lenta: cap risc alt (verd)
        "data": dict(age=52, sex="M", onset_site="limb", height_cm=176), "onset": 757, "diagnosis": 458,
        "visits": [(183, [4, 4, 4, 3, 3, 3, 4, 3, 3, 4, 4, 4], 98, 78.0),
                   (92, [4, 4, 4, 3, 3, 3, 4, 3, 2, 4, 4, 4], 97, 78.0),
                   (1, [4, 4, 4, 3, 2, 3, 4, 3, 2, 4, 4, 4], 95, 77.5)]},
}


def _user(db: Session, name: str, role: str, patient_id: int | None = None) -> User:
    """Crea l'usuari si no existeix. La contrasenya és el mateix nom."""
    user = db.query(User).filter(User.auth_ref == name).first()
    if user:
        print(f"usuari {name}: ja existia (no es canvia la contrasenya)")
        return user
    user = User(role=role, auth_ref=name, password_hash=hash_password(name), patient_id=patient_id)
    db.add(user)
    db.commit()
    print(f"usuari {name}: creat, contrasenya {name}")
    return user


async def _patient(db: Session, code: str, spec: dict, doctor: User, today: date) -> tuple[Patient, bool]:
    """Retorna (pacient, si totes les prediccions han anat bé)."""
    patient = db.query(Patient).filter(Patient.code == code).first()
    if patient:
        print(f"pacient {code}: ja existia")
        return patient, True

    def ago(days: int) -> date:
        return today - timedelta(days=days)

    patient = Patient(code=code, doctor_id=doctor.id, onset_date=ago(spec["onset"]),
                      diagnosis_date=ago(spec["diagnosis"]), **spec["data"])
    db.add(patient)
    db.commit()
    ok = True
    for days, values, fvc, weight in spec["visits"]:
        items = dict(zip(ITEMS, values, strict=True))
        db.add(Visit(patient_id=patient.id, date=ago(days), author_id=doctor.id, alsfrs_items=items,
                     bulbar_alsfrs=subscore(items, "bulbar"), alsfrs_total=total(items),
                     fvc_pct=fvc, weight_kg=weight))
        db.commit()
        resp, _, error = await predict_for_new_data(patient, db, "visit", ago(days))
        if error:
            ok = False
            print(f"pacient {code}, visita {ago(days)}: NO s'ha pogut predir: {error}")
        else:
            light = f", semàfor {resp.window.label}" if resp.window else ""
            print(f"pacient {code}, visita {ago(days)}: PEG {resp.prob_peg_6m.value:.0%}{light}")
    return patient, ok


async def seed(db: Session, today: date | None = None) -> bool:
    today = today or date.today()
    _user(db, "admin", "admin")
    doctor = _user(db, "metge", "doctor")
    ok = True
    for code, spec in PATIENTS.items():
        patient, done = await _patient(db, code, spec, doctor, today)
        ok = ok and done
        if code == PATIENT_OF_USER:
            _user(db, "pacient", "patient", patient_id=patient.id)
    return ok


def main() -> int:
    from . import main as _app  # noqa: F401  (crea les taules si encara no hi són)
    from .db import SessionLocal

    with SessionLocal() as db:
        ok = asyncio.run(seed(db))
    print("Demo a punt: http://localhost:5173" if ok else "Hi ha prediccions que han fallat (vegeu a dalt).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
