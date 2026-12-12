"""POST /patients/:id/visits — registra visita (metge/admin) i dispara predicció."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db
from ..db_models import Patient, User, Visit
from ..schemas import VisitRequest
from ..services.prediction import predict_for_new_data

router = APIRouter(tags=["visits"])


@router.post("/patients/{patient_id}/visits", status_code=status.HTTP_201_CREATED)
async def create_visit(patient_id: int, body: VisitRequest,
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("doctor", "admin"):
        raise HTTPException(status_code=403, detail="només un metge registra visites")
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    p = db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="pacient no trobat")
    visit = Visit(patient_id=patient_id, date=body.date, author_id=user.id,
                  alsfrs_items=body.alsfrs_items, bulbar_alsfrs=body.bulbar_alsfrs, alsfrs_total=body.alsfrs_total,
                  fvc_pct=body.fvc_pct, weight_kg=body.weight_kg,
                  symptoms=body.symptoms, notes=body.notes)
    db.add(visit)
    db.commit()
    resp, stale, error = await predict_for_new_data(p, db, "visit", body.date)
    return {"visit_id": visit.id, "prediction": resp, "prediction_stale": stale,
            "prediction_error": error}
