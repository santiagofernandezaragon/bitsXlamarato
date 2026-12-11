"""Càrrega i harmonització de PRO-ACT.

Esperem els CSV de PRO-ACT a data/raw/proact/ (ALSFRS, ALSHISTORY, DEATHDATA,
DEMOGRAPHICS, FVC, ...). Els noms de fitxers i columnes que fem servir aquí són
els de la distribució pública habitual de PRO-ACT.
!!! VERIFICAR-HO quan arribin les dades: si canvien, només cal tocar els
    diccionaris COLMAP_* d'aquest fitxer.

Temps: a PRO-ACT tot és en dies relatius a l'inici de l'assaig ("*_Delta").
Convertim a mesos des de l'inici de símptomes: (delta - Onset_Delta) / 30.44.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .alsfrs import ITEMS, add_scores
from .config import PROACT_DIR

DAYS_PER_MONTH = 30.44

COLMAP_ALSFRS = {
    "subject_id": "subject_id",
    "alsfrs_delta": "days",
    "q1_speech": "q1_speech",
    "q2_salivation": "q2_salivation",
    "q3_swallowing": "q3_swallowing",
    "q4_handwriting": "q4_handwriting",
    "q5a_cutting_without_gastrostomy": "q5a",
    "q5b_cutting_with_gastrostomy": "q5b",
    "q6_dressing_and_hygiene": "q6_dressing",
    "q7_turning_in_bed": "q7_turning",
    "q8_walking": "q8_walking",
    "q9_climbing_stairs": "q9_stairs",
    "q10_respiratory": "q10_old_alsfrs_respiratory",  # ítem de l'ALSFRS antic (no R)
    "r_1_dyspnea": "q10_dyspnea",
    "r_2_orthopnea": "q11_orthopnea",
    "r_3_respiratory_insufficiency": "q12_resp_insufficiency",
}

COLMAP_HISTORY = {
    "subject_id": "subject_id",
    "onset_delta": "onset_days",
    "diagnosis_delta": "diagnosis_days",
    "site_of_onset": "site_of_onset",
}

COLMAP_DEATH = {
    "subject_id": "subject_id",
    "subject_died": "died",
    "death_days": "death_days",
}

COLMAP_DEMO = {
    "subject_id": "subject_id",
    "age": "age",
    "sex": "sex",
}


def _read(name: str, base: Path, colmap: dict[str, str]) -> pd.DataFrame:
    """Llegeix el primer CSV que contingui `name` al nom i n'harmonitza les columnes."""
    candidates = sorted(p for p in base.glob("*.csv") if name.lower() in p.name.lower())
    if not candidates:
        raise FileNotFoundError(f"No trobo cap CSV amb '{name}' a {base}")
    df = pd.read_csv(candidates[0], low_memory=False)
    df.columns = [c.strip().lower() for c in df.columns]
    present = {k: v for k, v in colmap.items() if k in df.columns}
    missing = sorted(set(colmap) - set(present))
    if missing:
        print(f"[proact] {candidates[0].name}: columnes no trobades {missing}")
    return df[list(present)].rename(columns=present)


def load_alsfrs(base: Path = PROACT_DIR) -> pd.DataFrame:
    """Una fila per visita amb els 12 ítems canònics + gastrostomy + is_alsfrs_r."""
    df = _read("ALSFRS", base, COLMAP_ALSFRS)
    for c in df.columns.drop("subject_id"):
        df[c] = pd.to_numeric(df[c], errors="coerce")

    # Ítem 5: 5a (sense gastrostomia) o 5b (amb gastrostomia)
    q5a = df.get("q5a", pd.Series(np.nan, index=df.index))
    q5b = df.get("q5b", pd.Series(np.nan, index=df.index))
    df["q5_cutting"] = q5a.fillna(q5b)
    df["gastrostomy"] = q5b.notna() & q5a.isna()

    for c in ITEMS:
        if c not in df:
            df[c] = np.nan
    df["is_alsfrs_r"] = df[["q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency"]].notna().all(axis=1)
    return add_scores(df.drop(columns=[c for c in ("q5a", "q5b") if c in df]))


def load_history(base: Path = PROACT_DIR) -> pd.DataFrame:
    df = _read("AlsHistory", base, COLMAP_HISTORY)
    for c in ("onset_days", "diagnosis_days"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    # Un pacient pot tenir diverses files: ens quedem la primera no nul·la per columna
    return df.groupby("subject_id", as_index=False).first()


def load_death(base: Path = PROACT_DIR) -> pd.DataFrame:
    df = _read("DeathData", base, COLMAP_DEATH)
    df["died"] = df["died"].astype(str).str.strip().str.lower().isin({"yes", "1", "true", "y"})
    df["death_days"] = pd.to_numeric(df.get("death_days"), errors="coerce")
    return df.groupby("subject_id", as_index=False).agg({"died": "max", "death_days": "min"})


def load_demographics(base: Path = PROACT_DIR) -> pd.DataFrame:
    df = _read("demographics", base, COLMAP_DEMO)
    df["age"] = pd.to_numeric(df.get("age"), errors="coerce")
    return df.groupby("subject_id", as_index=False).first()


def build_visits(base: Path = PROACT_DIR, only_alsfrs_r: bool = True) -> pd.DataFrame:
    """Taula de visites amb temps des de l'inici de símptomes i dades del pacient.

    Columnes clau: subject_id, months_from_onset, items ALSFRS-R, scores, gastrostomy,
    site_of_onset, age, sex, died, death_months_from_onset.
    """
    visits = load_alsfrs(base)
    if only_alsfrs_r:
        visits = visits[visits["is_alsfrs_r"]]
    hist = load_history(base)
    visits = visits.merge(hist, on="subject_id", how="left")
    visits["months_from_onset"] = (visits["days"] - visits["onset_days"]) / DAYS_PER_MONTH

    for loader in (load_demographics, load_death):
        try:
            visits = visits.merge(loader(base), on="subject_id", how="left")
        except FileNotFoundError as e:
            print(f"[proact] {e}")
    if "death_days" in visits:
        visits["death_months_from_onset"] = (visits["death_days"] - visits["onset_days"]) / DAYS_PER_MONTH
    return visits.sort_values(["subject_id", "months_from_onset"]).reset_index(drop=True)
