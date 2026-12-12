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
                                    items=v.alsfrs_items or None, alsfrs_total=v.alsfrs_total,
                                    fvc_pct=v.fvc_pct, weight_kg=v.weight_kg))
    for e in db.query(PatientEntry).filter(PatientEntry.patient_id == patient.id).order_by(PatientEntry.date):
        history.append(HistoryPoint(date=e.date, source="patient", fvc_pct=e.fvc_pct,
                                    weight_kg=e.weight_kg))
    history.sort(key=lambda h: h.date)
    if landmark and not sim:            # predicció en una data: només el que se sabia aleshores
        history = [h for h in history if h.date <= landmark]
    if sim:
        history.append(_simulated_point(history, sim, landmark))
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
        landmark_date=landmark or max([date.today()] + [h.date for h in history]),
        history=history,
        baseline=Baseline(age=patient.age, sex=patient.sex, onset_site=patient.onset_site,
                          bmi_at_baseline=bmi, height_cm=patient.height_cm,
                          onset_date=patient.onset_date, diagnosis_date=patient.diagnosis_date,
                          peg_date=patient.peg_date, niv_date=patient.niv_date),
    )


def _simulated_point(history: list[HistoryPoint], sim: dict, landmark: date | None) -> HistoryPoint:
    """Punt what-if. Només FVC/pes: dada del pacient (no és una visita). Si canvia l'ALSFRS-R
    (bulbar o ítems): visita hipotètica que parteix dels ítems de l'última visita real."""
    when = sim.get("date") or landmark or max([date.today()] + [h.date for h in history])
    if sim.get("bulbar") is None and not sim.get("alsfrs_items"):
        return HistoryPoint(date=when, source="patient", fvc_pct=sim.get("fvc_pct"),
                            weight_kg=sim.get("weight_kg"))
    last = next((h for h in reversed(history) if h.source == "visit"), None)
    items = dict(last.items or {}) if last else {}
    bulbar = None
    if sim.get("bulbar") is not None:   # sense ítems bulbars concrets: el provider la reparteix
        for k in ("q1_speech", "q2_salivation", "q3_swallowing"):
            items.pop(k, None)
        bulbar = sim["bulbar"]
    items.update(sim.get("alsfrs_items") or {})
    return HistoryPoint(date=when, source="visit", bulbar=bulbar, items=items or None,
                        fvc_pct=sim.get("fvc_pct"), weight_kg=sim.get("weight_kg"))


def real_predictions(patient_id: int, db: Session):
    """Prediccions del pacient sense les simulacions (what-if): aquestes es desen a la taula, però
    no són mai la predicció vigent ni surten a la corba de risc (punt 3.5)."""
    return db.query(Prediction).filter(Prediction.patient_id == patient_id,
                                       Prediction.triggered_by != "simulation")


def latest_prediction(patient_id: int, db: Session) -> Prediction | None:
    """Predicció vigent: la de data més recent i, si n'hi ha més d'una, l'última calculada."""
    return (real_predictions(patient_id, db)
            .order_by(Prediction.landmark_date.desc(), Prediction.id.desc()).first())


async def predict_for_new_data(patient: Patient, db: Session, triggered_by: str,
                               when: date) -> tuple[PredictResponse | dict | None, bool, str | None]:
    """Predicció per a una visita o entrada, amb la data d'aquella dada (no la d'avui).

    Si la dada és antiga i ja n'hi ha de posteriors (visites, entrades, prediccions, o la PEG/VNI
    feta), també canvia la predicció vigent: es recalcula i és la que es retorna.
    """
    result = await predict_and_save(patient, db, triggered_by, landmark=when)
    dates = [d for model in (Visit, PatientEntry)
             for (d,) in db.query(model.date).filter(model.patient_id == patient.id)]
    dates += [d for (d,) in real_predictions(patient.id, db).with_entities(Prediction.landmark_date)]
    dates += [d for d in (patient.peg_date, patient.niv_date) if d and d <= date.today()]
    last = max(dates, default=when)
    if last > when:
        result = await predict_and_save(patient, db, triggered_by, landmark=last)
    return result


async def predict_and_save(patient: Patient, db: Session, triggered_by: str,
                           sim: dict | None = None, landmark: date | None = None) -> tuple[PredictResponse | None, bool, str | None]:
    """Crida el provider i guarda la predicció. Retorna (resposta, stale, error).

    Si el provider falla: no es guarda res nou i es marca stale l'última predicció.
    """
    if sim:
        landmark = sim.get("date")
    req = build_request(patient, db, sim=sim, landmark=landmark)
    try:
        provider = get_provider()
        resp = await provider.predict(req)
    except Exception as e:                      # regla 5.4.1: l'app no es trenca
        last = latest_prediction(patient.id, db)
        stale_resp = last.response if last else None
        return stale_resp, True, f"{type(e).__name__}: {e}"
    row = Prediction(patient_id=patient.id, model_version=resp.model_version,
                     landmark_date=req.landmark_date,
                     payload_enviat=req.model_dump(mode="json"),
                     response=resp.model_dump(mode="json"), triggered_by=triggered_by)
    db.add(row)
    db.commit()
    return resp, False, None
