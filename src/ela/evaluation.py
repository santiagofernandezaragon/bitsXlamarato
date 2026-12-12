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
from . import features
from .features import reference_visit


def group_folds(y: pd.Series, groups: pd.Series, n_splits: int = 5):
    """Folds estratificats per classe i agrupats per pacient."""
    cv = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=RANDOM_STATE)
    return list(cv.split(np.zeros(len(y)), y, groups))


# GRACE_MONTHS es llegeix de `features` a cada crida: `validation.definitions` el canvia temporalment
def horizon_labels(t0: pd.Series, event_time: pd.Series, death_time: pd.Series,
                   last_seen: pd.Series, horizon_months: float) -> tuple[pd.Series, pd.Series]:
    """Target a H mesos i files amb target conegut. Regla única dels models estàtic i dinàmic.

    Totes les Series comparteixen índex (una fila per landmark) i són mesos des de l'inici.
    Retorna (target, keep):
      target : la fita passa dins (t0, t0 + H].
      keep   : la fita no havia passat a t0 i el desenllaç és conegut, és a dir:
               - la fita passa dins la finestra, o
               - el pacient MOR dins la finestra sense la fita (risc competitiu: target 0), com a
                 molt GRACE_MONTHS després de l'última visita (si no, la fita podria haver passat
                 sense que la veiéssim), o
               - el seguiment arriba a t0 + H.
    Si la fita és la mort, la segona condició no s'aplica mai: morir dins la finestra ja és target 1.
    """
    end = t0 + horizon_months
    already = event_time <= t0                       # les comparacions amb NaN donen False
    target = (event_time > t0) & (event_time <= end)
    died_in_window = ((death_time > t0) & (death_time <= end) & ~target
                      & (death_time <= last_seen + features.GRACE_MONTHS))
    return target, ~already & (target | died_in_window | (last_seen >= end))


def landmark_dataset(visits: pd.DataFrame, event_time: pd.Series, horizon_months: float,
                     feature_cols: list[str], id_col: str = "subject_id",
                     time_col: str = "months_from_onset", landmark: str = "first",
                     death_time: pd.Series | None = None) -> pd.DataFrame:
    """Una fila per pacient: característiques a la visita de referència + target binari.

    event_time: Series indexada per subject_id amb el temps (mesos des de l'inici)
                en què passa la fita (PEG, VNI, mort...). NaN = no observada.
    death_time: igual, amb el temps de la mort. Cal passar-la per a PEG/VNI: sense ella, qui mor
                abans de l'horitzó queda exclòs i el risc se sobreestima.
    Target = 1 si la fita passa dins (landmark, landmark + horizon].
    Exclou pacients que ja tenien la fita a la visita de referència i pacients amb
    target desconegut (vegeu `horizon_labels`).
    """
    ref = reference_visit(visits, id_col, time_col, landmark)
    last_seen = visits.groupby(id_col)[time_col].max()

    t0 = ref[time_col]
    te = event_time.reindex(ref.index)
    death = (death_time.reindex(ref.index) if death_time is not None
             else pd.Series(np.nan, index=ref.index))
    target, keep = horizon_labels(t0, te, death, last_seen, horizon_months)

    out = ref[feature_cols].copy()
    out["target"] = target.astype(int)
    out = out[keep]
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
