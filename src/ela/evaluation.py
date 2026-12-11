"""Validació sense leakage i construcció de targets amb horitzó temporal.

Regles d'or:
  1. Particions SEMPRE per pacient (GroupKFold), mai per visita o per gravació.
  2. Les característiques només poden fer servir informació disponible fins a la
     visita de referència (landmark). El futur només s'usa per al target.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

from .config import RANDOM_STATE


def group_folds(y: pd.Series, groups: pd.Series, n_splits: int = 5):
    """Folds estratificats per classe i agrupats per pacient."""
    cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE)
    return list(cv.split(np.zeros(len(y)), y, groups))


def landmark_dataset(visits: pd.DataFrame, event_time: pd.Series, horizon_months: float,
                     feature_cols: list[str], id_col: str = "subject_id",
                     time_col: str = "months_from_onset", landmark: str = "first") -> pd.DataFrame:
    """Una fila per pacient: característiques a la visita de referència + target binari.

    event_time: Series indexada per subject_id amb el temps (mesos des de l'inici)
                en què passa la fita (PEG, VNI, mort...). NaN = no observada.
    Target = 1 si la fita passa dins (landmark, landmark + horizon].
    Exclou pacients que ja tenien la fita a la visita de referència i pacients
    censurats abans de l'horitzó (no sabem el seu target).
    """
    v = visits.sort_values([id_col, time_col])
    ref = v.groupby(id_col).first() if landmark == "first" else v.groupby(id_col).last()
    last_seen = v.groupby(id_col)[time_col].max()

    t0 = ref[time_col]
    te = event_time.reindex(ref.index)
    already = te.notna() & (te <= t0)
    target = (te > t0) & (te <= t0 + horizon_months)
    known = target | (last_seen >= t0 + horizon_months)

    out = ref[feature_cols].copy()
    out["target"] = target.astype(int)
    out = out[~already & known]
    return out.reset_index()


def bootstrap_ci(metric, y_true, y_score, n: int = 1000, alpha: float = 0.05) -> tuple[float, float, float]:
    """Mètrica amb interval de confiança bootstrap (essencial amb n petita, p.ex. VOC-ALS)."""
    rng = np.random.default_rng(RANDOM_STATE)
    y_true, y_score = np.asarray(y_true), np.asarray(y_score)
    stats = []
    for _ in range(n):
        idx = rng.integers(0, len(y_true), len(y_true))
        if len(np.unique(y_true[idx])) < 2:
            continue
        stats.append(metric(y_true[idx], y_score[idx]))
    lo, hi = np.quantile(stats, [alpha / 2, 1 - alpha / 2])
    return float(metric(y_true, y_score)), float(lo), float(hi)
