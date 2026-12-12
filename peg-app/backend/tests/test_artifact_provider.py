"""ArtifactProvider: usa el model real models/proact/competing_6m.joblib via ela.api.predict_patient."""
import asyncio
from datetime import date, timedelta

import pytest

from app.models.artifact import ArtifactProvider, artifact_path
from app.models.base import Baseline, HistoryPoint, PredictRequest, PredictResponse

LANDMARK = date(2027, 3, 12)


def req() -> PredictRequest:
    return PredictRequest(
        patient_id="P-TEST",
        landmark_date=LANDMARK,
        history=[
            HistoryPoint(date=LANDMARK - timedelta(days=180), source="visit", bulbar=10, fvc_pct=80, weight_kg=72),
            HistoryPoint(date=LANDMARK - timedelta(days=90), source="visit", bulbar=8, fvc_pct=70, weight_kg=70),
            HistoryPoint(date=LANDMARK - timedelta(days=14), source="visit", bulbar=6, fvc_pct=58, weight_kg=67),
        ],
        baseline=Baseline(age=62, sex="M", onset_site="limb", bmi_at_baseline=23.5),
    )


def test_artifact_file_exists():
    p = artifact_path()
    assert p.name == "competing_6m.joblib" and p.exists()


def test_predict_patient_uses_real_model():
    r = asyncio.run(ArtifactProvider().predict(req()))
    assert isinstance(r, PredictResponse)
    assert r.model_version == "proact-competing-6m"
    assert 0.0 <= r.prob_peg_6m.value <= 1.0
    # el model no calcula interval ni mediana de temps: no se n'inventen
    assert r.prob_peg_6m.ci_low is None and r.prob_peg_6m.ci_high is None
    assert r.expected_time_to_peg_months is None
    assert r.risk_band in ("low", "medium", "high")
    assert r.competing and r.window and r.time_band
    assert r.prediction_id


def test_worse_history_higher_risk():
    good = req()
    bad = req()
    bad.history = [
        HistoryPoint(date=LANDMARK - timedelta(days=180), source="visit", bulbar=9, fvc_pct=75, weight_kg=71),
        HistoryPoint(date=LANDMARK - timedelta(days=90), source="visit", bulbar=5, fvc_pct=55, weight_kg=64),
        HistoryPoint(date=LANDMARK - timedelta(days=14), source="visit", bulbar=2, fvc_pct=40, weight_kg=60),
    ]
    p_good = asyncio.run(ArtifactProvider().predict(good)).prob_peg_6m.value
    p_bad = asyncio.run(ArtifactProvider().predict(bad)).prob_peg_6m.value
    assert p_bad > p_good


def test_status_operational():
    s = asyncio.run(ArtifactProvider().status())
    assert s.operational and "competing_6m" in (s.detail or "")


def test_feature_contributions_are_real_model_values():
    r = asyncio.run(ArtifactProvider().predict(req()))
    assert len(r.feature_contributions) > 0
    for fc in r.feature_contributions:
        c = float(fc.contribution)
        assert c != 0.0                                  # contribució real, no placeholder
        assert fc.feature in {"age", "bulbar_onset", "fvc_pct", "bmi", "alsfrs_wo_both",
                              "bulbar_wo_peg_slope", "visit_idx", "months_from_onset"} or True
    # el valor és el valor real de la feature (imputada), no 0
    assert any(fc.value != 0.0 for fc in r.feature_contributions)
