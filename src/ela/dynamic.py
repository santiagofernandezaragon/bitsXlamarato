"""Prioritat 1 · Predicció dinàmica (landmarking): la predicció s'actualitza a CADA visita.

Cada visita de cada pacient és un punt de predicció (landmark) s:
    X(s) = estat a la visita + història fins a s (pendent, canvi recent, nº de visites)
    y(s) = 1 si la fita arriba dins (s, s + H]

Regles:
  - Només s'usen dades de visites <= s (`features.add_history`).
  - S'exclouen els landmarks on la fita ja ha passat (fita <= s).
  - Riscos competitius: si el pacient MOR dins la finestra sense la fita, y = 0 i és un cas
    CONEGUT (no censura). Així P(y=1) és la incidència acumulada de la fita a H mesos,
    en lloc de la probabilitat sobreestimada que dona tractar la mort com a censura.
    Només si la mort és com a molt GRACE_MONTHS després de l'última visita (si no, la fita
    podria haver passat sense que la veiéssim).
  - Desconegut (fora): sense fita ni mort i seguiment < s + H.
  - Validació i pesos per PACIENT: cada pacient pesa igual encara que tingui moltes visites.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import brier_score_loss, roc_auc_score

from .evaluation import bootstrap_ci, group_folds
from .features import GRACE_MONTHS, event_times, features_for
from .risk import make_models

ID, T = "subject_id", "months_from_onset"


def dynamic_dataset(v: pd.DataFrame, event: str, horizon: float,
                    features: list[str] | None = None) -> pd.DataFrame:
    """Una fila per (pacient, visita) amb target binari a H mesos."""
    feats = [c for c in (features or features_for(event, dynamic=True)) if c in v.columns]
    ev = event_times(v)
    d = v[[ID, *feats]].assign(_t=v[T]).join(ev, on=ID)
    s, te, death = d["_t"], d[event], d["death"]

    already = te.notna() & (te <= s)
    hit = te.notna() & (te > s) & (te <= s + horizon)
    died_in_window = (death.notna() & (death > s) & (death <= s + horizon) & ~hit
                      & ((death <= d["last_visit"] + GRACE_MONTHS) | (event == "death")))
    followed = d["last_visit"] >= s + horizon
    keep = ~already & (hit | died_in_window | followed)

    out = d.loc[keep, [ID, "_t", *feats]].copy()
    out["target"] = hit[keep].astype(int)
    out["weight"] = 1.0 / out.groupby(ID)[ID].transform("size")
    return out.reset_index(drop=True)


@dataclass
class DynamicResult:
    event: str
    horizon: float
    n_rows: int
    n_patients: int
    prevalence: float
    features: list
    metrics: dict = field(default_factory=dict)
    metrics_by_visit: pd.DataFrame | None = None
    oof: pd.DataFrame | None = None
    models: dict = field(default_factory=dict)


def _auc(y, p, w=None):
    return roc_auc_score(y, p, sample_weight=w) if len(np.unique(y)) > 1 else np.nan


def run(v: pd.DataFrame, event: str = "peg", horizon: float = 6,
        features: list[str] | None = None, n_splits: int = 5) -> DynamicResult:
    data = dynamic_dataset(v, event, horizon, features)
    feats = [c for c in data.columns if c not in {ID, "_t", "target", "weight"}]
    X, y, w, groups = data[feats], data["target"], data["weight"], data[ID]
    if y.nunique() < 2:
        raise ValueError(f"Target '{event}' a {horizon} mesos amb una sola classe.")

    res = DynamicResult(event, horizon, len(data), groups.nunique(), float(np.average(y, weights=w)), feats)
    oof = data[[ID, "_t", "target", "weight"]].rename(columns={"_t": T})
    oof["visit_idx"] = data["visit_idx"] if "visit_idx" in data else 0
    for name, model in make_models().items():
        pred = np.full(len(y), np.nan)
        for tr, te in group_folds(y, groups, n_splits):
            m = clone(model)
            _fit(m, X.iloc[tr], y.iloc[tr], w.iloc[tr])
            pred[te] = m.predict_proba(X.iloc[te])[:, 1]
        oof[f"p_{name}"] = pred
        auc, lo, hi = bootstrap_ci(roc_auc_score, y, pred)
        res.metrics[name] = {"auc": auc, "auc_lo": lo, "auc_hi": hi,
                             "auc_patient_weighted": float(_auc(y, pred, w)),
                             "brier": float(brier_score_loss(y, pred, sample_weight=w))}
        final = clone(model)
        _fit(final, X, y, w)
        res.models[name] = final
    res.oof = oof

    # Com millora la predicció a mesura que s'acumulen visites?
    bucket = oof["visit_idx"].clip(upper=4).map(lambda k: f"{k}" if k < 4 else "4+")
    rows = []
    for b, g in oof.groupby(bucket):
        row = {"visita": b, "n": len(g), "prevalença": g["target"].mean()}
        for name in res.models:
            row[f"auc_{name}"] = _auc(g["target"], g[f"p_{name}"])
        rows.append(row)
    res.metrics_by_visit = pd.DataFrame(rows)
    return res


def _fit(model, X, y, w):
    """Ajusta amb pesos per pacient (sklearn Pipeline o XGBoost)."""
    if hasattr(model, "steps"):
        model.fit(X, y, **{f"{model.steps[-1][0]}__sample_weight": w})
    else:
        model.fit(X, y, sample_weight=w)


def predict_patient(model, features: list[str], visits_patient: pd.DataFrame) -> pd.Series:
    """Risc a cada visita d'un pacient (per a l'app): una probabilitat per visita."""
    vp = visits_patient.sort_values(T)
    X = vp.reindex(columns=features)
    return pd.Series(model.predict_proba(X)[:, 1], index=vp[T].values, name="risk")


def save_report(res: DynamicResult, out_dir: Path, model_dir: Path | None = None,
                example_visits: pd.DataFrame | None = None) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.calibration import calibration_curve

    tag = f"dynamic_{res.event}_{int(res.horizon)}m"
    out = Path(out_dir) / tag
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(json.dumps({
        "event": res.event, "horizon_months": res.horizon, "n_rows": res.n_rows,
        "n_patients": res.n_patients, "prevalence_patient_weighted": res.prevalence,
        "features": res.features, "models": res.metrics,
        "by_visit": res.metrics_by_visit.to_dict(orient="records"),
    }, indent=2, default=float))
    res.metrics_by_visit.to_csv(out / "metrics_by_visit.csv", index=False)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    mv = res.metrics_by_visit
    for name in res.models:
        ax1.plot(mv["visita"], mv[f"auc_{name}"], marker="o", label=name)
        frac, mp = calibration_curve(res.oof["target"], res.oof[f"p_{name}"], n_bins=10, strategy="quantile")
        ax2.plot(mp, frac, marker="o", label=name)
    ax1.set(xlabel="Nº de visita del landmark", ylabel="AUC", title=f"{res.event} a {res.horizon:g} m: AUC per visita")
    ax2.plot([0, 1], [0, 1], "k--", lw=0.8)
    ax2.set(xlabel="Probabilitat predita", ylabel="Freqüència observada", title="Calibratge (tots els landmarks)")
    ax1.legend(); ax2.legend()
    fig.tight_layout(); fig.savefig(out / "auc_by_visit_calibration.png", dpi=150); plt.close(fig)

    if example_visits is not None:  # trajectòria de risc d'uns quants pacients
        fig, ax = plt.subplots(figsize=(7, 4))
        model = res.models["logistic"]
        ev_t = event_times(example_visits)[res.event]
        before = example_visits[ID].map(ev_t).isna() | (example_visits[T] < example_visits[ID].map(ev_t))
        pats = [(sid, g) for sid, g in example_visits[before].groupby(ID) if len(g) >= 3][:6]
        for sid, g in pats:  # només visites ABANS de la fita
            r = predict_patient(model, res.features, g)
            ax.plot(r.index, r.values, marker="o", label=str(sid))
        ax.set(xlabel="Mesos des de l'inici de símptomes", ylabel=f"P({res.event} en {res.horizon:g} m)",
               ylim=(0, 1), title="Risc actualitzat a cada visita")
        ax.legend(fontsize=7, title="pacient")
        fig.tight_layout(); fig.savefig(out / "patient_trajectories.png", dpi=150); plt.close(fig)

    if model_dir is not None:
        import joblib
        Path(model_dir).mkdir(parents=True, exist_ok=True)
        joblib.dump({"models": res.models, "features": res.features, "event": res.event,
                     "horizon": res.horizon, "metrics": res.metrics}, Path(model_dir) / f"{tag}.joblib")
    return out
