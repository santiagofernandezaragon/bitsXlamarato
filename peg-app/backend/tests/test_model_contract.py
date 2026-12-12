"""Tests del contracte 5.1–5.2 i de la capa ModelProvider (Fase 2 d'appspecs.md)."""
from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest

from app.models import get_provider
from app.models.base import (
    Baseline, HistoryPoint, ModelProvider, PredictRequest, PredictResponse,
)
from app.models.mock import MODEL_VERSION, MockProvider

LANDMARK = date(2027, 3, 12)


def req(history: list[HistoryPoint], patient_id: str = "P-001") -> PredictRequest:
    return PredictRequest(
        patient_id=patient_id,
        landmark_date=LANDMARK,
        history=history,
        baseline=Baseline(age=63, sex="F", onset_site="bulbar", bmi_at_baseline=24.1),
    )


def healthy_history() -> list[HistoryPoint]:
    return [
        HistoryPoint(date=LANDMARK - timedelta(days=180), source="visit", bulbar=11, fvc_pct=85, weight_kg=72),
        HistoryPoint(date=LANDMARK - timedelta(days=90), source="visit", bulbar=10.5, fvc_pct=82, weight_kg=71.5),
        HistoryPoint(date=LANDMARK - timedelta(days=7), source="patient", weight_kg=71.2),
    ]


def severe_history() -> list[HistoryPoint]:
    return [
        HistoryPoint(date=LANDMARK - timedelta(days=180), source="visit", bulbar=9, fvc_pct=78, weight_kg=71),
        HistoryPoint(date=LANDMARK - timedelta(days=90), source="visit", bulbar=6, fvc_pct=62, weight_kg=66),
        HistoryPoint(date=LANDMARK - timedelta(days=14), source="visit", bulbar=4, fvc_pct=48, weight_kg=62),
    ]


def predict(provider: ModelProvider, request: PredictRequest) -> PredictResponse:
    return asyncio.run(provider.predict(request))


# ---------------------------------------------------------------- contracte
def test_response_matches_contract_schema():
    r = predict(MockProvider(), req(healthy_history()))
    assert isinstance(r, PredictResponse)          # valida contra el model Pydantic
    assert r.model_version == MODEL_VERSION
    assert r.prediction_id


def test_probability_bounds_and_order():
    for h in (healthy_history(), severe_history()):
        p = predict(MockProvider(), req(h)).prob_peg_6m
        assert 0.0 <= p.ci_low <= p.value <= p.ci_high <= 1.0


def test_time_bounds_ordered_and_positive():
    t = predict(MockProvider(), req(healthy_history())).expected_time_to_peg_months
    assert 0 < t.ci_low < t.median < t.ci_high


def test_risk_band_consistent_with_probability():
    for h in (healthy_history(), severe_history()):
        r = predict(MockProvider(), req(h))
        expected = "low" if r.prob_peg_6m.value < 0.2 else ("medium" if r.prob_peg_6m.value < 0.5 else "high")
        assert r.risk_band == expected


def test_feature_contributions_present_and_signed():
    r = predict(MockProvider(), req(severe_history()))
    assert len(r.feature_contributions) > 0
    for fc in r.feature_contributions:
        assert fc.feature and isinstance(fc.value, float)
        assert fc.contribution[0] in "+-" and float(fc.contribution) != 0


def test_explanation_and_confidence():
    r = predict(MockProvider(), req(severe_history()))
    assert r.explanation
    assert r.confidence.level in ("low", "medium", "high")
    assert isinstance(r.confidence.reasons, list)


# ---------------------------------------------------------------- plausibilitat
def test_severe_case_has_higher_risk_than_healthy():
    healthy = predict(MockProvider(), req(healthy_history(), "P-OK"))
    severe = predict(MockProvider(), req(severe_history(), "P-MOLT"))
    assert severe.prob_peg_6m.value > healthy.prob_peg_6m.value
    assert severe.expected_time_to_peg_months.median < healthy.expected_time_to_peg_months.median


def test_deterministic_same_input():
    a = predict(MockProvider(), req(severe_history()))
    b = predict(MockProvider(), req(severe_history()))
    assert a.prediction_id == b.prediction_id
    assert a.prob_peg_6m == b.prob_peg_6m


# ---------------------------------------------------------------- provider / status / factory
def test_status_operational():
    s = asyncio.run(MockProvider().status())
    assert s.operational and s.version == MODEL_VERSION


def test_factory_defaults_to_mock(monkeypatch):
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    assert isinstance(get_provider(), MockProvider)


def test_factory_respects_env(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "mock")
    assert isinstance(get_provider(), MockProvider)


def test_factory_rejects_unknown_provider(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "rest")
    with pytest.raises(ValueError, match="MODEL_PROVIDER"):
        get_provider()
