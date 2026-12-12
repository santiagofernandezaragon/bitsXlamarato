"""GET /patients — Fase 3: control d'accés per rol.

Admin: veu tots. Metge: només els seus pacients (patients.doctor_id).
Pacient: només la seva fitxa (users.patient_id).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..auth import can_access_patient, get_current_user, get_db, hash_password
from ..db_models import Feedback, Patient, PatientEntry, Prediction, User, Visit
from ..schemas import CreatePatientRequest, LinkAccountRequest, PatientAccountRequest, UpdatePatientRequest
from ..services.prediction import latest_prediction, predict_and_save

router = APIRouter(prefix="/patients", tags=["patients"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_patient(body: CreatePatientRequest, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    if user.role not in ("doctor", "admin"):
        raise HTTPException(status_code=403, detail="només un metge dóna d'alta pacients")
    if db.query(Patient).filter(Patient.code == body.code).first():
        raise HTTPException(status_code=409, detail="el codi ja existeix")
    account = _free_account(body.username, db) if body.username else None
    p = Patient(code=body.code, age=body.age, sex=body.sex, onset_site=body.onset_site,
                height_cm=body.height_cm, onset_date=body.onset_date,
                diagnosis_date=body.diagnosis_date, peg_date=body.peg_date, niv_date=body.niv_date,
                doctor_id=user.id if user.role == "doctor" else None)
    db.add(p)
    if account:
        db.flush()                  # fitxa i vincle, tot o res
        account.patient_id = p.id
    db.commit()
    return _patient_out(p)


def _patient_out(p: Patient) -> dict:
    iso = lambda d: d.isoformat() if d else None   # noqa: E731
    return {"id": p.id, "code": p.code, "age": p.age, "sex": p.sex,
            "onset_site": p.onset_site, "height_cm": p.height_cm, "doctor_id": p.doctor_id,
            "onset_date": iso(p.onset_date), "diagnosis_date": iso(p.diagnosis_date),
            "peg_date": iso(p.peg_date), "niv_date": iso(p.niv_date)}


@router.patch("/{patient_id}")
async def update_patient(patient_id: int, body: UpdatePatientRequest,
                         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Metge/admin: dades basals i dates clíniques (inici, diagnòstic, PEG feta, VNI iniciada).

    Canvien el que veu el model, així que es torna a predir.
    """
    if user.role not in ("doctor", "admin"):
        raise HTTPException(status_code=403, detail="només un metge modifica la fitxa")
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    p = db.get(Patient, patient_id)
    if p is None:
        raise HTTPException(status_code=404, detail="pacient no trobat")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    if p.onset_date and p.diagnosis_date and p.diagnosis_date < p.onset_date:
        raise HTTPException(status_code=422,
                            detail="la data de diagnòstic no pot ser anterior a l'inici de símptomes")
    db.commit()
    has_visits = db.query(Visit).filter(Visit.patient_id == patient_id).first() is not None
    resp, stale, error = (await predict_and_save(p, db, triggered_by="manual")
                          if has_visits else (None, False, None))
    return {"patient": _patient_out(p), "prediction": resp, "prediction_stale": stale,
            "prediction_error": error}


def _account(patient_id: int, db: Session) -> User | None:
    return db.query(User).filter(User.role == "patient", User.patient_id == patient_id).first()


def _free_account(username: str, db: Session) -> User:
    """Compte de pacient existent i encara sense fitxa; si no, l'error que ha de veure el metge."""
    account = db.query(User).filter(User.role == "patient", User.auth_ref == username).first()
    if account is None:
        raise HTTPException(status_code=404, detail=f"no hi ha cap pacient registrat amb l'usuari «{username}»")
    if account.patient_id is not None:
        raise HTTPException(status_code=409, detail=f"l'usuari «{username}» ja està connectat a una fitxa")
    return account


def _check_manages(user: User, patient_id: int, db: Session) -> None:
    """El metge (només els seus pacients) o l'admin gestionen l'accés del pacient."""
    if user.role not in ("doctor", "admin"):
        raise HTTPException(status_code=403, detail="només un metge gestiona l'accés dels pacients")
    if not can_access_patient(user, patient_id, db):
        raise HTTPException(status_code=403, detail="no tens accés a aquest pacient")
    if db.get(Patient, patient_id) is None:
        raise HTTPException(status_code=404, detail="pacient no trobat")


@router.put("/{patient_id}/account")
def link_patient_account(patient_id: int, body: LinkAccountRequest,
                         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Connecta la fitxa amb el compte que el pacient s'ha creat."""
    _check_manages(user, patient_id, db)
    if _account(patient_id, db):
        raise HTTPException(status_code=409, detail="aquest pacient ja té un compte")
    account = _free_account(body.username, db)
    account.patient_id = patient_id
    db.commit()
    return {"username": account.auth_ref, "patient_id": patient_id}


@router.delete("/{patient_id}/account")
def unlink_patient_account(patient_id: int, user: User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    """Desfà el vincle (p. ex. si s'ha connectat l'usuari equivocat). No esborra ni el compte ni la fitxa."""
    _check_manages(user, patient_id, db)
    account = _account(patient_id, db)
    if account is None:
        raise HTTPException(status_code=404, detail="aquest pacient no té cap compte connectat")
    account.patient_id = None
    db.commit()
    return {"username": account.auth_ref, "patient_id": None}


@router.post("/{patient_id}/account", status_code=status.HTTP_201_CREATED)
def create_patient_account(patient_id: int, body: PatientAccountRequest,
                           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Dona accés al pacient: el metge (només els seus pacients) o l'admin. Un compte per fitxa."""
    _check_manages(user, patient_id, db)
    if _account(patient_id, db):
        raise HTTPException(status_code=409, detail="aquest pacient ja té un compte")
    if db.query(User).filter(User.auth_ref == body.username).first():
        raise HTTPException(status_code=409, detail="aquest nom d'usuari ja existeix: tria'n un altre")
    db.add(User(role="patient", auth_ref=body.username, password_hash=hash_password(body.password),
                patient_id=patient_id))
    db.commit()
    return {"username": body.username, "patient_id": patient_id}


@router.get("")
def list_patients(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        rows = db.query(Patient).all()
    elif user.role == "doctor":
        rows = db.query(Patient).filter(Patient.doctor_id == user.id).all()
    elif user.role == "patient":
        # compte acabat de registrar: encara no té fitxa
        rows = [p for p in [db.get(Patient, user.patient_id)] if p] if user.patient_id else []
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
    last = latest_prediction(patient_id, db)
    pending = (db.query(Feedback).join(Prediction, Feedback.prediction_id == Prediction.id)
               .filter(Prediction.patient_id == patient_id, Feedback.reviewed.is_(False)).count())
    # PRIVACITAT (punt 4): el pacient NO veu mai la predicció ni el feedback
    if user.role == "patient":
        return {
            "patient": _patient_out(p),
            "latest_prediction": None,
            "latest_prediction_db_id": None,
            "latest_prediction_at": None,
            "n_visits": db.query(Visit).filter(Visit.patient_id == patient_id).count(),
            "n_entries": db.query(PatientEntry).filter(PatientEntry.patient_id == patient_id).count(),
            "feedback_pending": 0,
        }
    return {
        "patient": _patient_out(p),
        "latest_prediction": last.response if last else None,
        "latest_prediction_db_id": last.id if last else None,     # per al feedback
        "latest_prediction_at": last.landmark_date.isoformat() if last else None,
        "n_visits": db.query(Visit).filter(Visit.patient_id == patient_id).count(),
        "n_entries": db.query(PatientEntry).filter(PatientEntry.patient_id == patient_id).count(),
        "feedback_pending": pending,
        "account_username": account.auth_ref if (account := _account(patient_id, db)) else None,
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
        items = v.alsfrs_items or {}
        resp = [items.get(k) for k in ("q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency")]
        series.append({"date": v.date.isoformat(), "source": "visit", "bulbar": v.bulbar_alsfrs,
                       "respiratory": sum(resp) if None not in resp else None,
                       "alsfrs_total": v.alsfrs_total,
                       "fvc_pct": v.fvc_pct, "weight_kg": v.weight_kg})
    for e in db.query(PatientEntry).filter(PatientEntry.patient_id == patient_id).order_by(PatientEntry.date):
        series.append({"date": e.date.isoformat(), "source": "patient",
                       "fvc_pct": e.fvc_pct, "weight_kg": e.weight_kg})
    series.sort(key=lambda r: r["date"])
    return {"patient_id": patient_id, "series": series}
