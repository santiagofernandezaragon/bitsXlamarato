"""Capa d'abstracció del model — punt 5.4 d'appspecs.md.

LA interfície: res més de l'app sap com es prediu. El contracte intern (5.1 i 5.2)
no canvia mai; si el model real de MN5 retorna altres noms, és el provider qui
els tradueix.

Ampliació (desembre 2026), tota OPCIONAL i compatible amb el MockProvider:
- 5.1: ítems ALSFRS-R per visita, total, alçada i dates clíniques (inici, diagnòstic, PEG, VNI).
- 5.2: riscos competitius (PEG/VNI/mort), semàfor, horitzons (avui 6 mesos), contribucions al
  semàfor i `after_event`. `ci_low/ci_high` i `expected_time_to_peg_months` passen a ser
  opcionals: un provider que no sap calcular-los els deixa a None en lloc d'inventar-los.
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
    items: dict[str, float] | None = None       # ítems ALSFRS-R (q1_speech ... q12_resp_insufficiency)
    alsfrs_total: float | None = None


class Baseline(BaseModel):
    age: int | None = None
    sex: str | None = None
    onset_site: str | None = None
    bmi_at_baseline: float | None = None
    height_cm: float | None = None
    onset_date: date | None = None               # inici de símptomes
    diagnosis_date: date | None = None
    peg_date: date | None = None                 # gastrostomia ja feta
    niv_date: date | None = None                 # VNI ja iniciada


class PredictRequest(BaseModel):
    patient_id: str
    model_version: str | None = None          # opcional; si no, usa l'activa
    landmark_date: date
    history: list[HistoryPoint] = Field(default_factory=list)
    baseline: Baseline = Field(default_factory=Baseline)


# ---------------------------------------------------------------- contracte 5.2 (sortida)
class ProbPeg6m(BaseModel):
    value: float = Field(ge=0.0, le=1.0)
    ci_low: float | None = Field(default=None, ge=0.0, le=1.0)    # None: el model no en calcula
    ci_high: float | None = Field(default=None, ge=0.0, le=1.0)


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
    label: str | None = None                   # nom clínic per mostrar
    imputed: bool = False                      # no informada: el model ha fet servir la mediana


class CompetingRisks(BaseModel):
    """Quin desenllaç arriba PRIMER dins l'horitzó (sumen 1)."""
    horizon_months: int
    p_peg_first: float = Field(ge=0.0, le=1.0)
    p_niv_first: float = Field(ge=0.0, le=1.0)
    p_death_first: float = Field(ge=0.0, le=1.0)
    p_none: float = Field(ge=0.0, le=1.0)
    p_niv_before_peg: float = Field(ge=0.0, le=1.0)
    base_risk: dict[str, float] | None = None  # risc mitjà de la població al mateix horitzó


class Window(BaseModel):
    """Semàfor de la finestra de gastrostomia."""
    label: Literal["oberta", "tancant-se", "risc elevat"]
    reasons: list[str] = Field(default_factory=list)


class PredictResponse(BaseModel):
    prediction_id: str
    model_version: str
    prob_peg_6m: ProbPeg6m
    expected_time_to_peg_months: TimeToPegMonths | None = None   # None: el model no l'estima
    confidence: Confidence
    feature_contributions: list[FeatureContribution]
    risk_band: Literal["low", "medium", "high"]
    explanation: str
    # --- ampliació opcional (riscos competitius)
    competing: CompetingRisks | None = None
    horizons: list[CompetingRisks] = Field(default_factory=list)  # horitzons disponibles (avui, 6 mesos)
    time_band: str | None = None               # franja de temps honesta, sense inventar una mediana
    window: Window | None = None
    window_contributions: list[FeatureContribution] = Field(default_factory=list)  # + VNI, - PEG
    after_event: bool = False                  # ja té PEG o VNI: la predicció no s'aplica
    landmark_visit_date: date | None = None    # visita clínica sobre la qual s'ha predit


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
