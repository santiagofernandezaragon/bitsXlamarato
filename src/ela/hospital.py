"""Validar i entrenar el model "què arriba primer?" amb pacients d'un hospital.

Ho fan servir scripts/train_with_hospital.py i la pantalla «Dades d'hospital» de l'app. Aquí no es
desa res: qui ho crida decideix on va el model, i mai és el que l'app fa servir per predir.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import clone

from . import metrics
from .competing import ID, _fit, _models, dynamic_first_dataset
from .evaluation import group_folds
from .features import features_for, prepare_visits

HORIZON = 6
MIN_CLASS = 20            # com competing.run_dynamic: classes amb menys casos, fora de l'entrenament
MIN_EVENTS = 10           # amb menys pacients amb la fita, l'AUC no és interpretable
PEG, NIV, DEATH, BOTH = 1, 2, 3, 4


def dataset(visits: pd.DataFrame, source: str, extra_features: list[str] = ()) -> pd.DataFrame:
    """Una fila per visita útil. Els identificadors d'hospital porten 'H_' per no xocar amb PRO-ACT."""
    ids = visits["subject_id"].astype(str)
    # La història es calcula dins de cada pacient: preparar cada font per separat és equivalent
    v = prepare_visits(visits.assign(subject_id="H_" + ids if source == "hospital" else ids))
    feats = list(dict.fromkeys([*features_for("first", dynamic=True), *extra_features]))
    return dynamic_first_dataset(v, HORIZON, feats).assign(source=source)


def patients_by_outcome(hosp: pd.DataFrame) -> dict[str, int]:
    n = hosp.groupby("target")[ID].nunique()
    return {"peg": int(n.get(PEG, 0)), "niv": int(n.get(NIV, 0)), "death": int(n.get(DEATH, 0))}


def usable_features(data: pd.DataFrame) -> list[str]:
    """Una variable sense cap valor no pot entrar al model (l'imputador la descartaria)."""
    return [c for c in features_for("first", dynamic=True) if c in data and data[c].notna().any()]


def fit(data: pd.DataFrame, feats: list[str]) -> tuple[object, list[int], pd.DataFrame]:
    """Logística multinomial. Retorna (model, classes, files fetes servir)."""
    counts = data["target"].value_counts()
    used = data[data["target"].isin(counts[counts >= MIN_CLASS].index)]
    classes = sorted(int(c) for c in used["target"].unique())
    if len(classes) < 2:
        raise ValueError(f"cal més d'un desenllaç amb {MIN_CLASS} casos o més per entrenar")
    model = clone(_models()["logistic"])
    _fit(model, used[feats], used["target"].map(classes.index), used["weight"])
    return model, classes, used


def predict(model, classes: list[int], X: pd.DataFrame) -> np.ndarray:
    """Columnes [P(PEG primer), P(VNI primer)]; NaN si el model no té aquella classe."""
    P = model.predict_proba(X)
    return np.column_stack([P[:, classes.index(c)] if c in classes else np.full(len(X), np.nan) for c in (PEG, NIV)])


def out_of_fold(hosp: pd.DataFrame, proact: pd.DataFrame | None, feats: list[str]) -> np.ndarray:
    """Prediccions dels pacients de l'hospital amb PRO-ACT + la RESTA de pacients de l'hospital."""
    n_splits = min(5, hosp[ID].nunique())
    if n_splits < 2:
        raise ValueError("cal més d'un pacient")
    P = np.full((len(hosp), 2), np.nan)
    for tr, te in group_folds(hosp["target"], hosp[ID], n_splits):
        train = hosp.iloc[tr] if proact is None else pd.concat([proact, hosp.iloc[tr]])
        assert not set(hosp[ID].iloc[te]) & set(train[ID]), "un pacient és alhora a entrenament i test"
        model, classes, _ = fit(train, feats)
        P[te] = predict(model, classes, hosp.iloc[te][feats])
    return P


def _scores(y, p, groups, w) -> dict:
    """Mètriques [valor, baix, alt] amb IC 95 % per bootstrap de pacients; None si no es poden calcular."""
    keys = ("auc", "cal_slope", "cal_intercept")
    y, p = np.asarray(y, int), np.asarray(p, float)
    if np.isnan(p).any() or len(np.unique(y)) < 2 or pd.Series(groups).nunique() < 5:
        return dict.fromkeys(keys)
    r = metrics.patient_bootstrap(y, p, groups, w, n=200)
    return {k: [round(x, 4) for x in r[k]] if np.isfinite(r[k]).all() else None for k in keys}


def evaluate(hosp: pd.DataFrame, P: np.ndarray) -> dict:
    """{'peg', 'niv', 'niv_before_peg'} -> AUC i calibratge sobre els pacients de l'hospital."""
    y, w, g = hosp["target"], hosp["weight"], hosp[ID]
    out = {"peg": _scores(y.eq(PEG), P[:, 0], g, w), "niv": _scores(y.eq(NIV), P[:, 1], g, w)}
    both = y.isin([PEG, NIV]).to_numpy()
    out["niv_before_peg"] = _scores(y[both].eq(NIV), P[both, 1] / P[both].sum(axis=1), g[both], w[both])
    return out


def evaluate_bundle(hosp: pd.DataFrame, bundle: dict) -> dict:
    """Validació externa d'un model ja entrenat (el de l'app): no ha vist cap pacient de l'hospital."""
    X = hosp.reindex(columns=bundle["features"]).astype(float)
    return evaluate(hosp, predict(bundle["models"]["logistic"], list(bundle["classes"]), X))


def train(hosp: pd.DataFrame, proact: pd.DataFrame | None, feats: list[str], results: dict) -> tuple[dict, pd.DataFrame]:
    """Model final amb totes les dades. Retorna (bundle amb el format que llegeix api.py, files)."""
    model, classes, used = fit(hosp if proact is None else pd.concat([proact, hosp], ignore_index=True), feats)
    if not {PEG, NIV} <= set(classes):
        raise ValueError(f"calen {MIN_CLASS} files o més de PEG primer i de VNI primer")
    share = lambda k: float(np.average(used["target"] == k, weights=used["weight"]))
    half = share(BOTH) / 2            # 'PEG i VNI alhora' es reparteix com a l'API
    return {"models": {"logistic": model}, "classes": classes, "features": feats, "horizon": HORIZON,
            "metrics": results, "base_risk": {"peg": share(PEG) + half, "niv": share(NIV) + half, "death": share(DEATH)},
            "sources": {k: int(n) for k, n in used.groupby("source")[ID].nunique().items()}}, used
