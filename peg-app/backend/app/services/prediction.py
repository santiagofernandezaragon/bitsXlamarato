"""Servei de predicció: construeix el contracte 5.1 des de la BD, crida el provider
i guarda la resposta a `predictions` (regla 5.3). Si el provider falla, l'app no es
trenca: es retorna l'última predicció guardada marcada com a desactualitzada (regla 5.4.1).
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from ..db_models import Patient, PatientEntry, Prediction, Visit
from ..models import get_provider
from ..models.base import Baseline, HistoryPoint, PredictRequest, PredictResponse


def build_request(patient: Patient, db: Session, sim: dict | None = None,
                  landmark: date | None = None) -> PredictRequest:
    history: list[HistoryPoint] = []
    for v in db.query(Visit).filter(Visit.patient_id == patient.id).order_by(Visit.date):
        history.append(HistoryPoint(date=v.date, source="visit", bulbar=v.bulbar_alsfrs,
                                    fvc_pct=v.fvc_pct, weight_kg=v.weight_kg))
    for e in db.query(PatientEntry).filter(PatientEntry.patient_id == patient.id).order_by(PatientEntry.date):
        history.append(HistoryPoint(date=e.date, source="patient", fvc_pct=e.fvc_pct,
                                    weight_kg=e.weight_kg))
    if sim:   # punt what-if: afegim el valor hipotètic sense desar-lo
        history.append(HistoryPoint(
            date=sim.get("date") or landmark or date.today(), source="patient",
            bulbar=sim.get("bulbar"), fvc_pct=sim.get("fvc_pct"), weight_kg=sim.get("weight_kg")))
        history.sort(key=lambda h: h.date)
    bmi = None
    if patient.height_cm:
        first_w = (db.query(Visit.weight_kg).filter(Visit.patient_id == patient.id, Visit.weight_kg.isnot(None))
                   .order_by(Visit.date).first() or (None,))
        w = first_w[0] if first_w else None
        if w:
            bmi = round(w / (patient.height_cm / 100) ** 2, 1)
    return PredictRequest(
        patient_id=str(patient.id),
        landmark_date=landmark or date.today(),
        history=history,
        baseline=Baseline(age=patient.age, sex=patient.sex, onset_site=patient.onset_site,
                          bmi_at_baseline=bmi),
    )


async def predict_and_save(patient: Patient, db: Session, triggered_by: str,
                           sim: dict | None = None) -> tuple[PredictResponse | None, bool, str | None]:
    """Crida el provider i guarda la predicció. Retorna (resposta, stale, error).

    Si el provider falla: no es guarda res nou i es marca stale l'última predicció.
    """
    landmark = sim.get("date") if sim else None
    req = build_request(patient, db, sim=sim, landmark=landmark)
    try:
        provider = get_provider()
        resp = await provider.predict(req)
    except Exception as e:                      # regla 5.4.1: l'app no es trenca
        last = (db.query(Prediction).filter(Prediction.patient_id == patient.id)
                .order_by(Prediction.id.desc()).first())
        stale_resp = last.response if last else None
        return stale_resp, True, f"{type(e).__name__}: {e}"
    row = Prediction(patient_id=patient.id, model_version=resp.model_version,
                     landmark_date=req.landmark_date,
                     payload_enviat=req.model_dump(mode="json"),
                     response=resp.model_dump(mode="json"), triggered_by=triggered_by)
    db.add(row)
    db.commit()
    return resp, False, None
