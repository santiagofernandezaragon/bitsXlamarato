"""Capa d'abstracció del model — punt 5.4 d'appspecs.md.

LA interfície: res més de l'app sap com es prediu. El contracte intern (5.1 i 5.2)
no canvia mai; si el model real de MN5 retorna altres noms, és el provider qui
els tradueix.
"""
from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


# ---------------------------------------------------------------- contracte 5.1 (entrada)
class HistoryPoint(BaseModel):
    date: date
    source: Literal["visit", "patient"]
    bulbar: float | None = None
    fvc_pct: float | None = None
    weight_kg: float | None = None


class Baseline(BaseModel):
    age: int | None = None
    sex: str | None = None
    onset_site: str | None = None
    bmi_at_baseline: float | None = None


class PredictRequest(BaseModel):
    patient_id: str
    model_version: str | None = None          # opcional; si no, usa l'activa
    landmark_date: date
    history: list[HistoryPoint] = Field(default_factory=list)
    baseline: Baseline = Field(default_factory=Baseline)


# ---------------------------------------------------------------- contracte 5.2 (sortida)
class ProbPeg6m(BaseModel):
    value: float = Field(ge=0.0, le=1.0)
    ci_low: float = Field(ge=0.0, le=1.0)
    ci_high: float = Field(ge=0.0, le=1.0)


class TimeToPegMonths(BaseModel):
    median: float = Field(gt=0)
    ci_low: float = Field(gt=0)
    ci_high: float = Field(gt=0)


class Confidence(BaseModel):
    level: Literal["low", "medium", "high"]
    reasons: list[str] = Field(default_factory=list)


class FeatureContribution(BaseModel):
    feature: str
    value: float
    contribution: str                          # ex. "+0.18" (signed string, com al contracte)


class PredictResponse(BaseModel):
    prediction_id: str
    model_version: str
    prob_peg_6m: ProbPeg6m
    expected_time_to_peg_months: TimeToPegMonths
    confidence: Confidence
    feature_contributions: list[FeatureContribution]
    risk_band: Literal["low", "medium", "high"]
    explanation: str


class ModelStatus(BaseModel):
    operational: bool
    version: str
    detail: str | None = None


# ---------------------------------------------------------------- la interfície
class ModelProvider(ABC):
    @abstractmethod
    async def predict(self, request: PredictRequest) -> PredictResponse: ...

    @abstractmethod
    async def status(self) -> ModelStatus:
        """Per saber si el servei està viu i quina versió és l'activa."""


def new_prediction_id(patient_id: str, landmark_date: date) -> str:
    """ID determinista i únic per (pacient, landmark) — útil per a tests i demos."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"peg-als:{patient_id}:{landmark_date}"))
