"""Schemas Pydantic de l'API (punt 7 d'appspecs.md)."""
from __future__ import annotations

import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .alsfrs import clean_items, subscore, total


class _ClinicalDates(BaseModel):
    """Dates clíniques del pacient. Totes opcionals, però sense `onset_date` el model ha de suposar
    el temps des de l'inici de símptomes i la predicció perd fiabilitat."""
    onset_date: datetime.date | None = None        # inici de símptomes
    diagnosis_date: datetime.date | None = None
    peg_date: datetime.date | None = None          # gastrostomia feta
    niv_date: datetime.date | None = None          # VNI iniciada

    @model_validator(mode="after")
    def _order(self):
        if self.onset_date and self.diagnosis_date and self.diagnosis_date < self.onset_date:
            raise ValueError("la data de diagnòstic no pot ser anterior a l'inici de símptomes")
        return self


class CreatePatientRequest(_ClinicalDates):
    code: str                       # pseudònim
    age: int | None = None
    sex: str | None = None
    onset_site: str | None = None
    height_cm: float | None = None
    username: str | None = None     # compte que el pacient ja s'ha creat: queda lligat a la fitxa

    @field_validator("username")
    @classmethod
    def _username(cls, v):
        return (v or "").strip() or None


class UpdatePatientRequest(_ClinicalDates):
    """PATCH: només es canvien els camps que s'envien."""
    age: int | None = None
    sex: str | None = None
    onset_site: str | None = None
    height_cm: float | None = None


class PatientAccountRequest(BaseModel):
    """Compte de pacient: el crea ell mateix (POST /auth/register) o el metge des de la fitxa."""
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=72)      # bcrypt només admet 72 bytes

    @field_validator("username", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v

    @field_validator("password")
    @classmethod
    def _bytes(cls, v):
        if len(v.encode()) > 72:
            raise ValueError("la contrasenya és massa llarga")
        return v


class LinkAccountRequest(BaseModel):
    """Lliga una fitxa amb el compte que el pacient ja té."""
    username: str = Field(min_length=1)

    @field_validator("username", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class VisitRequest(BaseModel):
    date: datetime.date
    # Els 12 ítems de l'ALSFRS-R (0-4). La subescala bulbar i el total es calculen d'aquí.
    alsfrs_items: dict[str, int] | None = None
    # Compatibilitat: si no hi ha ítems, encara es pot enviar la subescala bulbar i el total.
    bulbar_alsfrs: float | None = None
    alsfrs_total: float | None = None
    fvc_pct: float | None = None
    weight_kg: float | None = None
    symptoms: dict | None = None
    notes: str | None = None

    @field_validator("alsfrs_items")
    @classmethod
    def _items(cls, v):
        return clean_items(v) or None

    @model_validator(mode="after")
    def _scores_from_items(self):
        items = self.alsfrs_items or {}
        bulbar, tot = subscore(items, "bulbar"), total(items)
        if bulbar is not None:
            if self.bulbar_alsfrs is not None and self.bulbar_alsfrs != bulbar:
                raise ValueError(f"la subescala bulbar ({self.bulbar_alsfrs}) no quadra amb els ítems ({bulbar})")
            self.bulbar_alsfrs = bulbar
        if tot is not None:
            if self.alsfrs_total is not None and self.alsfrs_total != tot:
                raise ValueError(f"l'ALSFRS-R total ({self.alsfrs_total}) no quadra amb els ítems ({tot})")
            self.alsfrs_total = tot
        return self


class EntryRequest(BaseModel):
    date: datetime.date
    weight_kg: float
    fvc_pct: float | None = None
    notes: str | None = None


class RecalculateRequest(BaseModel):
    """Body opcional per a simulació (what-if): valors hipotètics, no es desen com a visita."""
    date: datetime.date | None = None
    bulbar: float | None = None
    alsfrs_items: dict[str, int] | None = None     # ítems hipotètics (sobreescriuen els de l'última visita)
    fvc_pct: float | None = None
    weight_kg: float | None = None

    @field_validator("alsfrs_items")
    @classmethod
    def _items(cls, v):
        return clean_items(v) or None


class FeedbackRequest(BaseModel):
    error_type: Literal["sobreprediccio", "infraprediccio", "moment_equivocat", "dades_incorrectes"]
    severity: Literal["lleu", "greu"]
    corrected_value: dict | None = None
    reason_text: str | None = None
