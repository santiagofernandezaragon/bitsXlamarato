"""POST /patients/:id/entries — entrada del pacient (o metge) i dispara predicció."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db
from ..db_models import Patient, PatientEntry, User
from ..schemas import EntryRequest
from ..services.prediction import predict_for_new_data

router = APIRouter(tags=["entries"])


@router.post("/patients/{patient_id}/entries", status_code=status.HTTP_201_CREATED)
async def create_entry(patient_id: int, body: EntryRequest,
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    p = db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="pacient no trobat")
    entry = PatientEntry(patient_id=patient_id, date=body.date, weight_kg=body.weight_kg,
                         fvc_pct=body.fvc_pct, notes=body.notes, source="patient")
    db.add(entry)
    db.commit()
    resp, stale, error = await predict_for_new_data(p, db, "patient_entry", body.date)
    if user.role == "patient":   # PRIVACITAT (punt 4): es prediu i es desa, però el pacient no la rep
        return {"entry_id": entry.id}
    return {"entry_id": entry.id, "prediction": resp, "prediction_stale": stale,
            "prediction_error": error}
