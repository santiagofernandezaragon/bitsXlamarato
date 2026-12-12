"""Feedback del metge sobre prediccions: POST /predictions/:id/feedback, GET /feedback, PATCH /feedback/:id."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db
from ..db_models import Feedback, Prediction, User
from ..schemas import FeedbackRequest

router = APIRouter(tags=["feedback"])


@router.post("/predictions/{prediction_id}/feedback", status_code=status.HTTP_201_CREATED)
def create_feedback(prediction_id: int, body: FeedbackRequest,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in ("doctor", "admin"):
        raise HTTPException(status_code=403, detail="només un metge pot donar feedback")
    pred = db.get(Prediction, prediction_id)
    if pred is None:
        raise HTTPException(status_code=404, detail="predicció no trobada")
    if not can_access_patient(user, pred.patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    fb = Feedback(prediction_id=prediction_id, doctor_id=user.id, error_type=body.error_type,
                  severity=body.severity, corrected_value=body.corrected_value,
                  reason_text=body.reason_text, reviewed=False)
    db.add(fb)
    db.commit()
    return {"id": fb.id, "prediction_id": prediction_id, "reviewed": False}


@router.get("/feedback")
def list_feedback(reviewed: bool = False, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    if user.role not in ("doctor", "admin"):   # el feedback parla de prediccions (punt 4)
        raise HTTPException(status_code=403, detail="els pacients no accedeixen al feedback")
    q = db.query(Feedback).filter(Feedback.reviewed == reviewed)
    if user.role == "doctor":
        q = q.filter(Feedback.doctor_id == user.id)
    return [{"id": f.id, "prediction_id": f.prediction_id, "doctor_id": f.doctor_id,
             "error_type": f.error_type, "severity": f.severity,
             "corrected_value": f.corrected_value, "reason_text": f.reason_text,
             "created_at": f.created_at.isoformat(), "reviewed": f.reviewed}
            for f in q.order_by(Feedback.created_at.desc()).all()]


@router.patch("/feedback/{feedback_id}")
def mark_reviewed(feedback_id: int, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    if user.role not in ("doctor", "admin"):   # el feedback parla de prediccions (punt 4)
        raise HTTPException(status_code=403, detail="els pacients no accedeixen al feedback")
    fb = db.get(Feedback, feedback_id)
    if fb is None:
        raise HTTPException(status_code=404, detail="feedback no trobat")
    fb.reviewed = True
    db.commit()
    return {"id": fb.id, "reviewed": True}
