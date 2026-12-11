"""ALSFRS-R: noms canònics dels ítems, subescales i velocitat de progressió.

Convenció interna (tots els loaders han de produir aquestes columnes):
    q1_speech, q2_salivation, q3_swallowing, q4_handwriting,
    q5_cutting            (puntuació 0-4, sigui 5a o 5b)
    gastrostomy           (bool: True si s'ha respost l'ítem 5b -> té gastrostomia)
    q6_dressing, q7_turning, q8_walking, q9_stairs,
    q10_dyspnea, q11_orthopnea, q12_resp_insufficiency

Referència: Shefner et al. 2024 (ALSFRS-R.pdf).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

ITEMS = [
    "q1_speech", "q2_salivation", "q3_swallowing",
    "q4_handwriting", "q5_cutting", "q6_dressing",
    "q7_turning", "q8_walking", "q9_stairs",
    "q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency",
]

SUBSCORES = {
    "bulbar": ["q1_speech", "q2_salivation", "q3_swallowing"],
    "fine_motor": ["q4_handwriting", "q5_cutting", "q6_dressing"],
    "gross_motor": ["q7_turning", "q8_walking", "q9_stairs"],
    "respiratory": ["q10_dyspnea", "q11_orthopnea", "q12_resp_insufficiency"],
}

MAX_TOTAL = 48


def validate_items(df: pd.DataFrame) -> None:
    """Comprova que hi ha totes les columnes i que els valors són 0-4 o NaN."""
    missing = [c for c in ITEMS if c not in df.columns]
    if missing:
        raise KeyError(f"Falten columnes ALSFRS-R: {missing}")
    vals = df[ITEMS].stack()
    bad = vals[(vals < 0) | (vals > 4)]
    if len(bad):
        raise ValueError(f"Hi ha {len(bad)} valors fora de 0-4, p.ex. {bad.head().to_dict()}")


def add_scores(df: pd.DataFrame) -> pd.DataFrame:
    """Afegeix alsfrs_r_total i les 4 subescales. NaN si falta algun ítem."""
    out = df.copy()
    out["alsfrs_r_total"] = out[ITEMS].sum(axis=1, min_count=len(ITEMS))
    for name, cols in SUBSCORES.items():
        out[f"{name}_subscore"] = out[cols].sum(axis=1, min_count=len(cols))
    return out


def delta_fs(total_at_visit: pd.Series | float, months_since_onset: pd.Series | float):
    """Velocitat de progressió ΔFS = (48 - ALSFRS-R) / mesos des de l'inici de símptomes.

    És el predictor pronòstic més robust (Chiò 2009; Caravaca Puchades 2025).
    Retorna NaN si els mesos són <= 0.
    """
    months = np.asarray(months_since_onset, dtype=float)
    total = np.asarray(total_at_visit, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        res = np.where(months > 0, (MAX_TOTAL - total) / months, np.nan)
    if isinstance(total_at_visit, pd.Series):
        return pd.Series(res, index=total_at_visit.index, name="delta_fs")
    return float(res) if res.ndim == 0 else res


def slope_per_patient(visits: pd.DataFrame, time_col: str = "months_from_onset",
                      score_col: str = "alsfrs_r_total", id_col: str = "subject_id",
                      min_visits: int = 2) -> pd.Series:
    """Pendent lineal (punts/mes) de l'ALSFRS-R per pacient (target clàssic del DREAM/PRO-ACT)."""
    def _slope(g: pd.DataFrame) -> float:
        g = g[[time_col, score_col]].dropna()
        if len(g) < min_visits or g[time_col].nunique() < 2:
            return np.nan
        return float(np.polyfit(g[time_col], g[score_col], 1)[0])

    return visits.groupby(id_col).apply(_slope).rename("alsfrs_slope")
