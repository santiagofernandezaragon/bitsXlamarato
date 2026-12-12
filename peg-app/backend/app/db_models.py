"""Esquema de la base de dades — punt 6 d'appspecs.md.

patients        id, code (pseudònim), age, sex, onset_site, height_cm, created_at,
                onset_date, diagnosis_date, peg_date, niv_date (dates clíniques; opcionals)
visits          id, patient_id, date, author_id (metge), alsfrs_items (jsonb: els 12 ítems),
                bulbar_alsfrs, alsfrs_total (calculats dels ítems si hi són),
                fvc_pct, weight_kg, symptoms (jsonb), notes
patient_entries id, patient_id, date, weight_kg, fvc_pct (opcional), notes, source='patient'
predictions     id, patient_id, model_version, landmark_date, payload_enviat (jsonb),
                response (jsonb), triggered_by ('visit'|'patient_entry'|'manual'|'simulation')
feedback        id, prediction_id, doctor_id, error_type, severity, corrected_value (jsonb),
                reason_text, created_at, reviewed (bool)
model_versions  id, tag, active (bool), trained_at, metrics (jsonb), notes
users           id, role ('doctor'|'patient'|'admin'), auth_ref, patient_id (si rol pacient)
"""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from .db import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(16))            # 'doctor'|'patient'|'admin'
    auth_ref: Mapped[str] = mapped_column(String(255), unique=True)  # username (Fase 3: login)
    password_hash: Mapped[str] = mapped_column(String(255))   # bcrypt (punt 10: mai en clar)
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"), nullable=True)

    patient: Mapped["Patient | None"] = relationship(
        "Patient", foreign_keys="User.patient_id")   # si rol=patient, la seva fitxa


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)   # pseudònim
    age: Mapped[int | None] = mapped_column(nullable=True)
    sex: Mapped[str | None] = mapped_column(String(8), nullable=True)
    onset_site: Mapped[str | None] = mapped_column(String(32), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(nullable=True)
    # Dates clíniques: el model necessita el temps des de l'inici de símptomes i el retard
    # diagnòstic; PEG/VNI fetes diuen a partir de quan la predicció ja no s'aplica.
    onset_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    diagnosis_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    peg_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    niv_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    doctor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)  # Fase 3: metge assignat

    doctor: Mapped["User | None"] = relationship(
        "User", foreign_keys="Patient.doctor_id")    # metge assignat (Fase 3)
    visits: Mapped[list["Visit"]] = relationship(back_populates="patient")
    entries: Mapped[list["PatientEntry"]] = relationship(back_populates="patient")
    predictions: Mapped[list["Prediction"]] = relationship(back_populates="patient")


class Visit(Base):
    __tablename__ = "visits"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    date: Mapped[date]
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))   # metge
    alsfrs_items: Mapped[dict | None] = mapped_column(JSON, nullable=True)   # {"q1_speech": 3, ...}
    bulbar_alsfrs: Mapped[float | None] = mapped_column(nullable=True)
    alsfrs_total: Mapped[float | None] = mapped_column(nullable=True)
    fvc_pct: Mapped[float | None] = mapped_column(nullable=True)
    weight_kg: Mapped[float | None] = mapped_column(nullable=True)
    symptoms: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    patient: Mapped[Patient] = relationship(back_populates="visits")


class PatientEntry(Base):
    __tablename__ = "patient_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    date: Mapped[date]
    weight_kg: Mapped[float]
    fvc_pct: Mapped[float | None] = mapped_column(nullable=True)     # opcional
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="patient")

    patient: Mapped[Patient] = relationship(back_populates="entries")


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    landmark_date: Mapped[date]
    payload_enviat: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    triggered_by: Mapped[str] = mapped_column(String(16))            # 'visit'|'patient_entry'|'manual'|'simulation'

    patient: Mapped[Patient] = relationship(back_populates="predictions")
    feedback: Mapped[list["Feedback"]] = relationship(back_populates="prediction")


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id"))
    doctor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    error_type: Mapped[str] = mapped_column(String(32))               # sobrepredicció|infrapredicció|moment|dades
    severity: Mapped[str] = mapped_column(String(16))                 # lleu|greu
    corrected_value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reason_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)

    prediction: Mapped[Prediction] = relationship(back_populates="feedback")


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    tag: Mapped[str] = mapped_column(String(64), unique=True)         # ex. "rsf-v1.2"
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    trained_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
