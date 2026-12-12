"""Schemas Pydantic de l'API (punt 7 d'appspecs.md)."""
from __future__ import annotations

import datetime
from typing import Literal

from pydantic import BaseModel, Field


class CreatePatientRequest(BaseModel):
    code: str                       # pseudònim
    age: int | None = None
    sex: str | None = None
    onset_site: str | None = None
    height_cm: float | None = None


class VisitRequest(BaseModel):
    date: datetime.date
    bulbar_alsfrs: float | None = None
    alsfrs_total: float | None = None
    fvc_pct: float | None = None
    weight_kg: float | None = None
    symptoms: dict | None = None
    notes: str | None = None


class EntryRequest(BaseModel):
    date: datetime.date
    weight_kg: float
    fvc_pct: float | None = None
    notes: str | None = None


class RecalculateRequest(BaseModel):
    """Body opcional per a simulació (what-if): valors hipotètics, no es desen com a visita."""
    date: datetime.date | None = None
    bulbar: float | None = None
    fvc_pct: float | None = None
    weight_kg: float | None = None


class FeedbackRequest(BaseModel):
    error_type: Literal["sobreprediccio", "infraprediccio", "moment_equivocat", "dades_incorrectes"]
    severity: Literal["lleu", "greu"]
    corrected_value: dict | None = None
    reason_text: str | None = None
