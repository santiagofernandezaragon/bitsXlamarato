"""Comparació de models per fita i horitzó, amb els mateixos landmarks i els mateixos folds.

Models:
  naive            logística amb només el pendent clàssic (ΔFS sense l'ítem que defineix la fita)
  lizio            línia base de Lizio et al. 2026 (BMJ Neurol Open): edat, subescala bulbar
                   i capacitat vital. Aquí sense l'ítem 3 (defineix la PEG) i aplicada a cada visita.
                   Lizio la va publicar per a la PEG a 6 mesos; per a la VNI fem l'anàleg
                   respiratori (edat, ítems 10-11, capacitat vital) i l'anomenem 'lizio_like'.
                   La capacitat vital (`fvc_pct`) entra quan el carregador l'aporti (P1).
  dynamic_logistic tots els predictors + història fins a la visita (`features_for(..., dynamic=True)`)
  dynamic_xgboost  igual, amb XGBoost

Diagnòstic de dades absents (`missingness=True`). XGBoost tracta els NaN com a informació; la
logística els omple amb la mediana. Si XGBoost guanya per això, aprèn QUAN falta una dada (sovint
depèn de l'assaig o de la neteja, no del pacient) i no funcionarà a la consulta. Variants:
  dynamic_xgboost_imputed   XGBoost amb els NaN omplerts amb la mediana (sense info de buits)
  dynamic_logistic_missing  logística + indicadors de dada absent (amb info de buits)
  missing_only              logística NOMÉS amb els indicadors de dada absent: quant prediu
                            el target saber quines variables falten?
Lectura: si dynamic_xgboost >> dynamic_xgboost_imputed, o missing_only té una AUC alta,
els buits són una drecera.

Tots es validen amb els MATEIXOS folds per pacient (`group_folds` sobre el mateix dataset), de
manera que les diferències no vénen de la partició.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import clone

from . import metrics as M
from .dynamic import _fit, dynamic_dataset
from .evaluation import group_folds
from .features import features_for
from .risk import make_models

ID, T = "subject_id", "months_from_onset"

LEAKAGE_AUC = 0.95   # per sobre d'això, sospitar d'una fuita abans de celebrar-ho

BASELINE_FEATURES = {
    "peg": {"naive": ["delta_fs_wo_peg"],
            "lizio": ["age", "bulbar_wo_peg", "fvc_pct"]},
    "niv": {"naive": ["delta_fs_wo_niv"],
            "lizio_like": ["age", "resp_wo_niv", "fvc_pct"]},
    "death": {"naive": ["delta_fs"]},
}


@dataclass
class Benchmark:
    event: str
    horizon: float
    n_rows: int
    n_patients: int
    prevalence: float
    features: dict = field(default_factory=dict)      # model -> variables usades
    results: dict = field(default_factory=dict)       # model -> {mètrica: (valor, lo, hi)}
    oof: pd.DataFrame | None = None
    warnings: list = field(default_factory=list)
    missing: pd.DataFrame | None = None               # missingness_table (si missingness=True)


def _missingness_models() -> dict:
    from sklearn.impute import MissingIndicator, SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    xgb = make_models()["xgboost"]
    return {
        "dynamic_xgboost_imputed": make_pipeline(SimpleImputer(strategy="median"), xgb),
        "dynamic_logistic_missing": make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                                                  StandardScaler(), LogisticRegression(max_iter=2000)),
        "missing_only": make_pipeline(MissingIndicator(features="all"), LogisticRegression(max_iter=2000)),
    }


def missingness_table(data: pd.DataFrame, feats: list[str]) -> pd.DataFrame:
    """% de files amb cada variable absent, segons el target (ponderat per pacient).

    Una diferència gran entre target=1 i target=0 és el que una drecera pot aprofitar.
    """
    w, y = data["weight"], data["target"]
    rows = []
    for c in feats:
        miss = data[c].isna().astype(float)
        p1 = float(np.average(miss[y == 1], weights=w[y == 1])) if (y == 1).any() else np.nan
        p0 = float(np.average(miss[y == 0], weights=w[y == 0])) if (y == 0).any() else np.nan
        rows.append({"variable": c, "absent_target1": round(p1, 3), "absent_target0": round(p0, 3),
                     "diferència": round(p1 - p0, 3)})
    out = pd.DataFrame(rows)
    return out.reindex(out["diferència"].abs().sort_values(ascending=False).index).reset_index(drop=True)


def _specs(event: str, data: pd.DataFrame, all_feats: list[str], missingness: bool = False) -> dict:
    models = make_models()
    usable = [c for c in all_feats if data[c].notna().any()]
    specs = {}
    for name, cols in BASELINE_FEATURES.get(event, {}).items():
        cols = [c for c in cols if c in data.columns and data[c].notna().any()]
        if cols:
            specs[name] = (models["logistic"], cols)
    specs["dynamic_logistic"] = (models["logistic"], usable)
    specs["dynamic_xgboost"] = (models["xgboost"], usable)
    if missingness:
        has_nan = [c for c in usable if data[c].isna().any()]
        for name, model in _missingness_models().items():
            cols = has_nan if name == "missing_only" else usable
            if cols:
                specs[name] = (model, cols)
    return specs


def run(v: pd.DataFrame, event: str = "peg", horizon: float = 6, n_splits: int = 5,
        n_boot: int = 500, missingness: bool = False) -> Benchmark:
    all_feats = features_for(event, dynamic=True)
    extra = {c for cols in BASELINE_FEATURES.get(event, {}).values() for c in cols}
    data = dynamic_dataset(v, event, horizon, all_feats + sorted(extra - set(all_feats)))
    all_feats = [c for c in all_feats if c in data.columns]
    y, w, groups = data["target"], data["weight"], data[ID]
    if y.nunique() < 2:
        raise ValueError(f"'{event}' a {horizon:g} mesos: una sola classe.")

    bm = Benchmark(event, horizon, len(data), groups.nunique(), float(np.average(y, weights=w)))
    oof = data[[ID, "_t", "target", "weight"]].rename(columns={"_t": T})
    folds = group_folds(y, groups, n_splits)
    if missingness:
        bm.missing = missingness_table(data, [c for c in all_feats if data[c].isna().any()])
    for name, (model, cols) in _specs(event, data, all_feats, missingness).items():
        X = data[cols]
        pred = np.full(len(y), np.nan)
        for tr, te in folds:
            m = clone(model)
            _fit(m, X.iloc[tr], y.iloc[tr], w.iloc[tr])
            pred[te] = m.predict_proba(X.iloc[te])[:, 1]
        oof[f"p_{name}"] = pred
        bm.features[name] = cols
        bm.results[name] = M.patient_bootstrap(y, pred, groups, w, n=n_boot)
        if bm.results[name]["auc"][0] > LEAKAGE_AUC:
            bm.warnings.append(f"{name}: AUC {bm.results[name]['auc'][0]:.3f} > {LEAKAGE_AUC}: "
                               "revisar possibles fuites abans de creure-s'ho")
    bm.oof = oof
    if missingness and {"dynamic_xgboost", "dynamic_xgboost_imputed"} <= set(bm.results):
        gap = bm.results["dynamic_xgboost"]["auc"][0] - bm.results["dynamic_xgboost_imputed"]["auc"][0]
        mo = bm.results.get("missing_only", {}).get("auc", (np.nan,))[0]
        if gap > 0.02 or mo > 0.65:
            bm.warnings.append(f"dades absents: XGBoost amb NaN - XGBoost imputat = {gap:+.3f} AUC; "
                               f"AUC només amb indicadors d'absència = {mo:.3f}. Possible drecera.")
    return bm


def table(bms: list[Benchmark]) -> pd.DataFrame:
    """Taula llarga: fita, horitzó, model, mètrica amb IC en text."""
    rows = []
    for bm in bms:
        for name, res in bm.results.items():
            row = {"fita": bm.event, "horitzó": bm.horizon, "model": name,
                   "n_pacients": bm.n_patients, "prevalença": round(bm.prevalence, 3)}
            for k, (val, lo, hi) in res.items():
                row[k] = f"{val:.3f} [{lo:.3f}-{hi:.3f}]"
            rows.append(row)
    return pd.DataFrame(rows)


def save_report(bm: Benchmark, out_dir: Path) -> Path:
    """Calibratge i corba de decisió de cada model + mètriques en JSON."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = Path(out_dir) / f"benchmark_{bm.event}_{int(bm.horizon)}m"
    out.mkdir(parents=True, exist_ok=True)
    o = bm.oof
    names = list(bm.results)

    if bm.missing is not None:
        bm.missing.to_csv(out / "missingness.csv", index=False)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    ax1.plot([0, 1], [0, 1], "k--", lw=0.8)
    for name in names:
        ct = M.calibration_table(o["target"], o[f"p_{name}"], o["weight"])
        ax1.plot(ct["predita"], ct["observada"], marker="o", label=name)
        nb = M.net_benefit(o["target"], o[f"p_{name}"], o["weight"])
        ax2.plot(nb["llindar"], nb["model"], label=name)
    ax2.plot(nb["llindar"], nb["tothom"], "k:", label="actuar en tothom")
    ax2.axhline(0, color="k", lw=0.8, label="no actuar en ningú")
    lo = min(-0.05, float(nb["model"].min()) - 0.02) if len(names) else -0.05
    ax2.set_ylim(lo, max(0.05, bm.prevalence + 0.05))
    ax1.set(xlabel="Probabilitat predita", ylabel="Freqüència observada",
            title=f"Calibratge · {bm.event} a {bm.horizon:g} m")
    ax2.set(xlabel="Llindar de risc per actuar", ylabel="Benefici net", title="Corba de decisió")
    ax1.legend(fontsize=8); ax2.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out / "calibration_dca.png", dpi=150); plt.close(fig)

    (out / "metrics.json").write_text(json.dumps({
        "event": bm.event, "horizon_months": bm.horizon, "n_rows": bm.n_rows,
        "n_patients": bm.n_patients, "prevalence_patient_weighted": bm.prevalence,
        "features": bm.features, "results": bm.results, "warnings": bm.warnings,
    }, indent=2, default=float))
    return out
