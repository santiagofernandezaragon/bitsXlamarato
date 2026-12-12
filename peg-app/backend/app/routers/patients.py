"""GET /patients — Fase 3: control d'accés per rol.

Admin: veu tots. Metge: només els seus pacients (patients.doctor_id).
Pacient: només la seva fitxa (users.patient_id).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db
from ..db_models import Feedback, Patient, PatientEntry, Prediction, User, Visit
from ..schemas import CreatePatientRequest

router = APIRouter(prefix="/patients", tags=["patients"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_patient(body: CreatePatientRequest, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    if user.role not in ("doctor", "admin"):
        raise HTTPException(status_code=403, detail="només un metge dóna d'alta pacients")
    if db.query(Patient).filter(Patient.code == body.code).first():
        raise HTTPException(status_code=409, detail="el codi ja existeix")
    p = Patient(code=body.code, age=body.age, sex=body.sex, onset_site=body.onset_site,
                height_cm=body.height_cm, doctor_id=user.id if user.role == "doctor" else None)
    db.add(p)
    db.commit()
    return _patient_out(p)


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


@router.get("/{patient_id}/summary")
def patient_summary(patient_id: int, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    p = db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="pacient no trobat")
    last = (db.query(Prediction).filter(Prediction.patient_id == patient_id)
            .order_by(Prediction.id.desc()).first())
    pending = (db.query(Feedback).join(Prediction, Feedback.prediction_id == Prediction.id)
               .filter(Prediction.patient_id == patient_id, Feedback.reviewed.is_(False)).count())
    # PRIVACITAT (punt 4): el pacient NO veu mai la predicció ni el feedback
    if user.role == "patient":
        return {
            "patient": _patient_out(p),
            "latest_prediction": None,
            "latest_prediction_at": None,
            "n_visits": db.query(Visit).filter(Visit.patient_id == patient_id).count(),
            "n_entries": db.query(PatientEntry).filter(PatientEntry.patient_id == patient_id).count(),
            "feedback_pending": 0,
        }
    return {
        "patient": _patient_out(p),
        "latest_prediction": last.response if last else None,
        "latest_prediction_at": last.landmark_date.isoformat() if last else None,
        "n_visits": db.query(Visit).filter(Visit.patient_id == patient_id).count(),
        "n_entries": db.query(PatientEntry).filter(PatientEntry.patient_id == patient_id).count(),
        "feedback_pending": pending,
    }


@router.get("/{patient_id}/charts")
def patient_charts(patient_id: int, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Sèries agregades per als gràfics: visites i entrades del pacient ordenades per data."""
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    if db.get(Patient, patient_id) is None:
        raise HTTPException(status_code=404, detail="pacient no trobat")
    series = []
    for v in db.query(Visit).filter(Visit.patient_id == patient_id).order_by(Visit.date):
        series.append({"date": v.date.isoformat(), "source": "visit", "bulbar": v.bulbar_alsfrs,
                       "fvc_pct": v.fvc_pct, "weight_kg": v.weight_kg})
    for e in db.query(PatientEntry).filter(PatientEntry.patient_id == patient_id).order_by(PatientEntry.date):
        series.append({"date": e.date.isoformat(), "source": "patient",
                       "fvc_pct": e.fvc_pct, "weight_kg": e.weight_kg})
    series.sort(key=lambda r: r["date"])
    return {"patient_id": patient_id, "series": series}
