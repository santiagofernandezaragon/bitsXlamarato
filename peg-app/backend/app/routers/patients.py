"""GET /patients — Fase 3: control d'accés per rol.

Admin: veu tots. Metge: només els seus pacients (patients.doctor_id).
Pacient: només la seva fitxa (users.patient_id).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db
from ..db_models import Patient, User

router = APIRouter(prefix="/patients", tags=["patients"])


def _patient_out(p: Patient) -> dict:
    return {"id": p.id, "code": p.code, "age": p.age, "sex": p.sex,
            "onset_site": p.onset_site, "doctor_id": p.doctor_id}


@router.get("")
def list_patients(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        rows = db.query(Patient).all()
    elif user.role == "doctor":
        rows = db.query(Patient).filter(Patient.doctor_id == user.id).all()
    elif user.role == "patient":
        rows = [p for p in [db.get(Patient, user.patient_id)] if p]
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="rol desconegut")
    return [_patient_out(p) for p in rows]


@router.get("/{patient_id}")
def get_patient(patient_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="no tens accés a aquest pacient")
    p = db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="pacient no trobat")
    return _patient_out(p)
