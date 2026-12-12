"""POST /patients/:id/predictions — recàlcul a demanda (body opcional = simulació what-if)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db
from ..db_models import Patient, User
from ..schemas import RecalculateRequest
from ..services.prediction import predict_and_save

router = APIRouter(tags=["predictions"])


@router.post("/patients/{patient_id}/predictions")
async def recalculate(patient_id: int, body: RecalculateRequest | None = None,
                      user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    p = db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="pacient no trobat")
    sim = body.model_dump() if body and any(v is not None for k, v in
                                            [("date", body.date), ("bulbar", body.bulbar),
                                             ("fvc_pct", body.fvc_pct), ("weight_kg", body.weight_kg)]) else None
    triggered = "simulation" if sim else "manual"
    resp, stale, error = await predict_and_save(p, db, triggered_by=triggered, sim=sim)
    return {"prediction": resp, "prediction_stale": stale, "prediction_error": error,
            "triggered_by": triggered}
