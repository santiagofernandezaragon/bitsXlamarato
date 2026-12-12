"""Pas de dades app -> model real: el que entra al model ha de quadrar amb com es va entrenar.

Pacient de prova DEMO-002 (fictici): dona de 55 anys, inici espinal, deteriorament respiratori.
Amb els 12 ítems, la data d'inici i l'FVC, el model dona P(VNI abans que PEG) ~0,93 i semàfor
vermell a l'última visita. Abans, l'app només passava la bulbar (repartida en 3), un temps des de
l'inici inventat i feia la predicció sobre l'última entrada del pacient: 0,53.
"""
import asyncio
from datetime import date

import joblib
import numpy as np
import pytest

from app.models.artifact import ArtifactProvider, _request_to_visits, artifact_path
from app.models.base import Baseline, HistoryPoint, PredictRequest

ITEMS = ["q1_speech", "q2_salivation", "q3_swallowing", "q4_handwriting", "q5_cutting", "q6_dressing",
         "q7_turning", "q8_walking", "q9_stairs", "q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency"]
ONSET = date(2025, 3, 10)
# (data, ítems, FVC %, pes): visites als 10, 13, 16 i 19 mesos de l'inici
DEMO2 = [
    (date(2026, 1, 9), [4, 4, 4, 3, 3, 3, 3, 3, 3, 4, 4, 4], 85, 64.0),
    (date(2026, 4, 10), [4, 4, 4, 3, 3, 3, 3, 2, 2, 3, 4, 4], 72, 63.5),
    (date(2026, 7, 10), [4, 4, 4, 2, 2, 2, 2, 2, 1, 3, 3, 4], 60, 62.5),
    (date(2026, 10, 9), [4, 4, 3, 2, 2, 2, 2, 1, 1, 2, 2, 4], 48, 61.5),
]


def demo2(extra=(), landmark=date(2026, 10, 9), **baseline) -> PredictRequest:
    hist = [HistoryPoint(date=d, source="visit", items=dict(zip(ITEMS, q)), fvc_pct=f, weight_kg=w)
            for d, q, f, w in DEMO2]
    b = dict(age=55, sex="F", onset_site="limb", height_cm=162, onset_date=ONSET,
             diagnosis_date=date(2025, 9, 10))
    b.update(baseline)
    return PredictRequest(patient_id="DEMO-002", landmark_date=landmark,
                          history=hist + list(extra), baseline=Baseline(**b))


def predict(req):
    return asyncio.run(ArtifactProvider().predict(req))


def test_complete_visit_leaves_no_feature_imputed():
    from ela.features import prepare_visits
    v, notes = _request_to_visits(demo2())
    v = prepare_visits(v)
    feats = joblib.load(artifact_path())["features"]
    last = v.reindex(columns=feats).iloc[-1]
    assert [f for f in feats if np.isnan(last[f])] == []
    assert notes == []
    assert v["months_from_onset"].round(1).tolist() == [10.0, 13.0, 16.0, 19.0]
    assert v["q10_dyspnea"].tolist() == [4, 3, 3, 2]          # ítems reals, no la bulbar / 3


def test_demo2_red_light_and_niv_before_peg():
    r = predict(demo2())
    assert r.window.label == "risc elevat"
    assert r.competing.p_niv_before_peg > 0.85
    assert r.competing.p_niv_first > r.competing.p_peg_first
    assert r.confidence.level == "high", r.confidence.reasons


def test_patient_entry_does_not_erase_clinical_data():
    """Una entrada de pes posterior actualitza el pes, però es prediu sobre l'última visita."""
    base = predict(demo2())
    entry = HistoryPoint(date=date(2026, 11, 20), source="patient", weight_kg=61.0)
    r = predict(demo2(extra=[entry], landmark=date(2026, 11, 20)))
    assert r.landmark_visit_date == date(2026, 10, 9)
    assert abs(r.competing.p_niv_before_peg - base.competing.p_niv_before_peg) < 0.03
    assert r.window.label == "risc elevat"


def test_without_onset_date_assumes_median_and_says_so():
    r = predict(demo2(onset_date=None, diagnosis_date=None))
    assert any("inici de símptomes" in x for x in r.confidence.reasons)
    assert r.confidence.level != "high"


def test_bulbar_only_visits_are_flagged():
    hist = [HistoryPoint(date=d, source="visit", bulbar=sum(q[:3]), fvc_pct=f, weight_kg=w)
            for d, q, f, w in DEMO2]
    req = demo2()
    req.history = hist
    r = predict(req)
    assert any("repartit" in x for x in r.confidence.reasons)
    assert any("sense dada" in x for x in r.confidence.reasons)


def test_after_event_when_peg_done():
    r = predict(demo2(peg_date=date(2026, 9, 1)))
    assert r.after_event and r.confidence.level == "low"
    assert "ja no" in r.explanation


def test_peg_contributions_sign_matches_peg_risk():
    """+ a feature_contributions vol dir que puja P(PEG primer) (no que empeny cap a VNI)."""
    r = predict(demo2())
    by = {f.feature: float(f.contribution) for f in r.feature_contributions}
    assert r.feature_contributions and all(f.label for f in r.feature_contributions)
    # deglució i parla conservades a DEMO-002: si apareixen, han de baixar el risc de PEG
    for f in ("q1_speech", "q2_salivation"):
        if f in by:
            assert by[f] < 0


def test_only_the_6_month_model_is_used():
    r = predict(demo2())
    assert [h.horizon_months for h in r.horizons] == [6]
    assert "6 mesos" in r.time_band
    assert r.expected_time_to_peg_months is None


def test_no_clinical_visit_is_an_error():
    req = PredictRequest(patient_id="X", landmark_date=date(2026, 1, 1),
                         history=[HistoryPoint(date=date(2026, 1, 1), source="patient", weight_kg=70)])
    with pytest.raises(ValueError, match="visita clínica"):
        predict(req)
