"""Mètriques de validació per a prediccions a horitzó H (discriminació, calibratge, utilitat).

Totes accepten pesos (`w`) perquè en predicció dinàmica cada pacient té diverses files
(landmarks) i volem que cada pacient pesi igual. Els intervals de confiança es fan amb
BOOTSTRAP PER PACIENT: es remostregen pacients sencers, no files. Remostrejar files
(com fa `evaluation.bootstrap_ci`) dona intervals massa estrets quan les files d'un mateix
pacient estan correlacionades.

AUC "dependent del temps": en un dataset landmark amb target "la fita arriba dins (s, s+H]"
i els morts dins la finestra comptats com a 0 coneguts, l'AUC és l'AUC cumulativa/dinàmica a
l'horitzó H amb riscos competitius. Per això es reporta per horitzó (3, 6, 12 mesos).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

from .config import RANDOM_STATE

EPS = 1e-6
DCA_THRESHOLDS = np.round(np.arange(0.05, 0.51, 0.05), 2)


def _logit(p):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS)
    return np.log(p / (1 - p))


def _unpenalized() -> LogisticRegression:
    """Logística sense regularització, compatible amb versions antigues i noves d'sklearn."""
    import inspect
    params = inspect.signature(LogisticRegression).parameters
    if "alpha" in params:                     # sklearn >= 1.10
        return LogisticRegression(alpha=0.0, max_iter=1000)
    if "l1_ratio" in params and params["penalty"].default == "deprecated":
        # sklearn 1.8-1.9: 'penalty' està obsolet; C=inf vol dir sense regularització
        return LogisticRegression(C=np.inf, max_iter=1000)
    return LogisticRegression(penalty=None, max_iter=1000)


def auc(y, p, w=None) -> float:
    return float(roc_auc_score(y, p, sample_weight=w)) if len(np.unique(y)) > 1 else np.nan


def brier(y, p, w=None) -> float:
    return float(brier_score_loss(y, p, sample_weight=w))


def scaled_brier(y, p, w=None) -> float:
    """1 - Brier / Brier del model que sempre prediu la prevalença. >0 = millor que res."""
    prev = np.average(y, weights=w)
    ref = brier(y, np.full(len(y), prev), w)
    return float(1 - brier(y, p, w) / ref) if ref > 0 else np.nan


def calibration_slope_intercept(y, p, w=None) -> tuple[float, float]:
    """Pendent de calibratge (ideal 1; <1 = prediccions massa extremes) i calibratge global
    (calibration-in-the-large: prevalença observada - predita; ideal 0)."""
    if len(np.unique(y)) < 2:
        return np.nan, np.nan
    lr = _unpenalized().fit(_logit(p).reshape(-1, 1), y, sample_weight=w)
    citl = float(np.average(y, weights=w) - np.average(p, weights=w))
    return float(lr.coef_[0, 0]), citl


def calibration_table(y, p, w=None, n_bins: int = 10) -> pd.DataFrame:
    """Corba de calibratge per quantils de probabilitat predita (amb pesos)."""
    df = pd.DataFrame({"y": np.asarray(y), "p": np.asarray(p),
                       "w": np.ones(len(y)) if w is None else np.asarray(w)})
    df["bin"] = pd.qcut(df["p"].rank(method="first"), q=min(n_bins, len(df)), labels=False)
    g = df.groupby("bin")
    return pd.DataFrame({
        "predita": g.apply(lambda d: np.average(d["p"], weights=d["w"]), include_groups=False),
        "observada": g.apply(lambda d: np.average(d["y"], weights=d["w"]), include_groups=False),
        "n": g.size(),
    }).reset_index(drop=True)


def net_benefit(y, p, w=None, thresholds=DCA_THRESHOLDS) -> pd.DataFrame:
    """Corba de decisió (Vickers): benefici net de 'actuar si p >= llindar'.

    NB = VP/n - FP/n * pt/(1-pt). Es compara amb actuar en tothom i en ningú (NB = 0).
    Llindar pt = risc a partir del qual el clínic actuaria (p. ex. parlar ja de la PEG).
    """
    y, p = np.asarray(y), np.asarray(p)
    w = np.ones(len(y)) if w is None else np.asarray(w, float)
    n, prev = w.sum(), np.average(y, weights=w)
    rows = []
    for pt in thresholds:
        act = p >= pt
        tp, fp = w[act & (y == 1)].sum() / n, w[act & (y == 0)].sum() / n
        odds = pt / (1 - pt)
        rows.append({"llindar": pt, "model": tp - fp * odds, "tothom": prev - (1 - prev) * odds, "ningú": 0.0})
    return pd.DataFrame(rows)


def summary(y, p, w=None) -> dict:
    slope, citl = calibration_slope_intercept(y, p, w)
    return {"auc": auc(y, p, w), "brier": brier(y, p, w), "scaled_brier": scaled_brier(y, p, w),
            "cal_slope": slope, "cal_intercept": citl}


def patient_bootstrap(y, p, groups, w=None, n: int = 500, alpha: float = 0.05,
                      seed: int = RANDOM_STATE) -> dict:
    """`summary` amb IC 95 % per bootstrap de pacients. Retorna {mètrica: (valor, lo, hi)}."""
    y, p, groups = np.asarray(y), np.asarray(p), np.asarray(groups)
    w = np.ones(len(y)) if w is None else np.asarray(w, float)
    point = summary(y, p, w)
    ids = np.unique(groups)
    rows_of = pd.Series(np.arange(len(y))).groupby(groups).apply(np.asarray)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n):
        idx = np.concatenate(rows_of.loc[rng.choice(ids, len(ids))].values)
        if len(np.unique(y[idx])) < 2:
            continue
        boots.append(summary(y[idx], p[idx], w[idx]))
    b = pd.DataFrame(boots)
    return {k: (v, float(b[k].quantile(alpha / 2)), float(b[k].quantile(1 - alpha / 2)))
            for k, v in point.items()}
