"""Pas 3 · Validació interna-externa i anàlisis de sensibilitat.

1. Interna-externa (com ENCALS amb els centres): s'entrena amb un subgrup sencer i es prova amb
   l'altre. PRO-ACT no té centre ni país, així que fem servir el lloc d'inici: entrenar amb inici
   espinal i provar amb bulbar, i a l'inrevés. Si el model només funciona dins del subgrup amb
   què s'ha entrenat, la validesa fora de PRO-ACT serà encara pitjor.

2. Sensibilitat de les decisions de disseny (la xerrada: "l'esdeveniment és una decisió"):
   - Etiqueta de PEG: ítem 3 <= 1 o 5b (oficial) / només 5b / només ítem 3 <= 1.
   - Etiqueta de VNI: ítem 12 <= 3 (oficial) / ítem 12 <= 2 (ús continu de nit, més estricte).
   - GRACE_MONTHS: quants mesos després de l'última visita una mort compta com a desenllaç
     conegut (0, 3 oficial, 6, 12).
   Si els resultats canvien molt, cal dir-ho al pitch.

Les variants s'apliquen substituint temporalment les definicions de `features.py` (propietat de
P1) dins d'un context; fora del context tot torna a les definicions oficials.
"""
from __future__ import annotations

from contextlib import contextmanager

import numpy as np
import pandas as pd
from sklearn.base import clone

from . import benchmark, competing, dynamic, features
from . import metrics as M
from .dynamic import _fit, dynamic_dataset

ID = "subject_id"

PEG_RULES = {
    "oficial (ítem 3 <= 1 o 5b)": lambda v: (v["q3_swallowing"] <= 1) | v["gastrostomy"].fillna(False).astype(bool),
    "només 5b": lambda v: v["gastrostomy"].fillna(False).astype(bool),
    "només ítem 3 <= 1": lambda v: v["q3_swallowing"] <= 1,
}
NIV_RULES = {
    "oficial (ítem 12 <= 3)": lambda v: v["q12_resp_insufficiency"] <= 3,
    "ítem 12 <= 2": lambda v: v["q12_resp_insufficiency"] <= 2,
}
GRACE_VALUES = (0.0, 3.0, 6.0, 12.0)


@contextmanager
def definitions(peg_rule=None, niv_rule=None, grace: float | None = None):
    """Canvia temporalment l'etiqueta de PEG/VNI i GRACE_MONTHS a tots els mòduls que les usen."""
    saved = (features.peg_condition, features.niv_condition,
             dynamic.GRACE_MONTHS, competing.GRACE_MONTHS, features.GRACE_MONTHS)
    try:
        if peg_rule is not None:
            features.peg_condition = peg_rule
        if niv_rule is not None:
            features.niv_condition = niv_rule
        if grace is not None:
            dynamic.GRACE_MONTHS = competing.GRACE_MONTHS = features.GRACE_MONTHS = grace
        yield
    finally:
        (features.peg_condition, features.niv_condition,
         dynamic.GRACE_MONTHS, competing.GRACE_MONTHS, features.GRACE_MONTHS) = saved


# ---------------------------------------------------------------- 1. interna-externa
def internal_external(v: pd.DataFrame, event: str = "peg", horizon: float = 6,
                      group_col: str = "bulbar_onset", n_boot: int = 300) -> pd.DataFrame:
    """Entrena amb tots els grups menys un i prova amb el que queda fora."""
    labels = {0.0: "espinal", 1.0: "bulbar"} if group_col == "bulbar_onset" else {}
    all_feats = features.features_for(event, dynamic=True)
    extra = {c for cols in benchmark.BASELINE_FEATURES.get(event, {}).values() for c in cols}
    data = dynamic_dataset(v, event, horizon, all_feats + sorted(extra - set(all_feats)))
    data = data[data[group_col].notna()].reset_index(drop=True)
    all_feats = [c for c in all_feats if c in data.columns and c != group_col]
    specs = {k: s for k, s in benchmark._specs(event, data, all_feats).items() if k != "dynamic_xgboost"}

    rows = []
    for g in sorted(data[group_col].unique()):
        test = data[group_col] == g
        tr, te = data[~test], data[test]
        if tr["target"].nunique() < 2 or te["target"].nunique() < 2:
            continue
        for name, (model, cols) in specs.items():
            cols = [c for c in cols if c != group_col]      # constant dins del grup de prova
            m = clone(model)
            _fit(m, tr[cols], tr["target"], tr["weight"])
            p = m.predict_proba(te[cols])[:, 1]
            r = M.patient_bootstrap(te["target"], p, te[ID], te["weight"], n=n_boot)
            rows.append({"fita": event, "horitzó": horizon, "prova amb": labels.get(g, g),
                         "entrenat amb": "la resta", "model": name,
                         "n_pacients_prova": te[ID].nunique(),
                         "prevalença_prova": round(float(np.average(te["target"], weights=te["weight"])), 3),
                         **{k: round(val[0], 3) for k, val in r.items()},
                         "auc_ic": f"[{r['auc'][1]:.3f}-{r['auc'][2]:.3f}]"})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- 2. sensibilitat
def _summarise(bm: benchmark.Benchmark, scenario: str) -> list[dict]:
    rows = []
    for name in ("lizio", "lizio_like", "dynamic_logistic"):
        if name in bm.results:
            r = bm.results[name]
            rows.append({"escenari": scenario, "fita": bm.event, "horitzó": bm.horizon, "model": name,
                         "n_pacients": bm.n_patients, "prevalença": round(bm.prevalence, 3),
                         "auc": round(r["auc"][0], 3), "auc_ic": f"[{r['auc'][1]:.3f}-{r['auc'][2]:.3f}]",
                         "cal_slope": round(r["cal_slope"][0], 3)})
    return rows


def sensitivity(v: pd.DataFrame, event: str = "peg", horizon: float = 6, n_boot: int = 200) -> pd.DataFrame:
    """Repeteix el benchmark amb cada variant d'etiqueta i de GRACE_MONTHS."""
    rows = []
    rules = PEG_RULES if event == "peg" else NIV_RULES if event == "niv" else {}
    for label, rule in rules.items():
        kw = {"peg_rule": rule} if event == "peg" else {"niv_rule": rule}
        with definitions(**kw):
            try:
                rows += _summarise(benchmark.run(v, event, horizon, n_boot=n_boot), f"etiqueta: {label}")
            except ValueError as e:
                rows.append({"escenari": f"etiqueta: {label}", "fita": event, "horitzó": horizon, "error": str(e)})
    for g in GRACE_VALUES:
        with definitions(grace=g):
            rows += _summarise(benchmark.run(v, event, horizon, n_boot=n_boot),
                               f"GRACE_MONTHS = {g:g}" + (" (oficial)" if g == 3.0 else ""))
    return pd.DataFrame(rows)
