"""POST /patients/:id/predictions — recàlcul a demanda (body opcional = simulació what-if)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db
from ..db_models import Patient, User
from ..schemas import RecalculateRequest
from ..services.prediction import predict_and_save, real_predictions

router = APIRouter(tags=["predictions"])


@router.get("/patients/{patient_id}/predictions")
def list_predictions(patient_id: int, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    """Historial de prediccions del pacient (per a la corba de risc dinàmica), sense simulacions."""
    from ..db_models import Prediction
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    if user.role == "patient":   # el pacient no veu mai prediccions (punt 4)
        raise HTTPException(status_code=403, detail="els pacients no accedeixen a prediccions")
    rows = (real_predictions(patient_id, db)
            .order_by(Prediction.landmark_date, Prediction.id).all())
    return [{"id": r.id, "landmark_date": r.landmark_date.isoformat(),
             "model_version": r.model_version, "triggered_by": r.triggered_by,
             "prob_peg_6m": (r.response or {}).get("prob_peg_6m"),
             "expected_time_to_peg_months": (r.response or {}).get("expected_time_to_peg_months"),
             "risk_band": (r.response or {}).get("risk_band"),
             "competing": (r.response or {}).get("competing"),
             "window": (r.response or {}).get("window")} for r in rows]


@router.post("/patients/{patient_id}/predictions")
async def recalculate(patient_id: int, body: RecalculateRequest | None = None,
                      user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "patient":   # recàlcul/simulació: només metge (punt 3.5)
        raise HTTPException(status_code=403, detail="els pacients no poden recalcular prediccions")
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
