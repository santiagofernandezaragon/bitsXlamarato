"""Pipeline de risc: tindrà la fita (PEG / VNI / mort) en els propers H mesos?

Flux:
    visites -> prepare_visits -> landmark_dataset (1 fila/pacient, target binari)
           -> CV per pacient amb regressió logística (model base) i XGBoost
           -> prediccions fora de mostra: AUC amb IC, Brier, calibratge
           -> model final + SHAP / coeficients -> reports/ i models/
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.calibration import calibration_curve
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score, roc_curve
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .config import RANDOM_STATE
from .evaluation import bootstrap_ci, group_folds, landmark_dataset
from .features import event_times, features_for


def impute_median(model):
    """Posa la imputació amb la mediana davant d'un model. En fer fit dins de cada fold, la mediana
    surt només dels pacients d'entrenament."""
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True)
                         .set_output(transform="pandas"), model)


def make_models(impute_all: bool = True) -> dict:
    """Logística (sempre imputada) i XGBoost.

    impute_all: l'XGBoost també rep les dades imputades, sense NaN (per defecte). Amb False aprèn del fet que una
    variable FALTI, i a PRO-ACT això pot identificar l'assaig en lloc de l'estat del pacient.
    """
    from xgboost import XGBClassifier

    xgb = XGBClassifier(n_estimators=300, max_depth=3, learning_rate=0.05,
                        subsample=0.8, colsample_bytree=0.8, eval_metric="logloss",
                        random_state=RANDOM_STATE, n_jobs=-1)
    return {
        "logistic": make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                  LogisticRegression(max_iter=1000)),
        # Mateixa imputació per mediana que la logística: sense això XGBoost aprèn que "falta el
        # pes / l'FVC" vol dir PEG, cosa que depèn de l'assaig i no del pacient (interpretacio.txt).
        "xgboost": impute_median(xgb) if impute_all else xgb,
    }


@dataclass
class RiskResult:
    event: str
    horizon: float
    n: int
    prevalence: float
    metrics: dict = field(default_factory=dict)       # model -> {auc, auc_lo, auc_hi, brier}
    oof: pd.DataFrame | None = None                    # subject_id, target, p_<model>
    models: dict = field(default_factory=dict)         # models finals entrenats amb tot
    features: list = field(default_factory=list)


def build_dataset(visits: pd.DataFrame, event: str, horizon: float,
                  features: list[str] | None = None) -> pd.DataFrame:
    features = features if features is not None else features_for(event)
    ev = event_times(visits)
    feats = [c for c in features if c in visits.columns]
    return landmark_dataset(visits, ev[event], horizon, feats, death_time=ev["death"])


def run(visits: pd.DataFrame, event: str = "peg", horizon: float = 6,
        features: list[str] | None = None, n_splits: int = 5, impute_all: bool = True) -> RiskResult:
    features = features if features is not None else features_for(event)
    data = build_dataset(visits, event, horizon, features)
    feats = [c for c in features if c in data.columns]
    X, y, groups = data[feats], data["target"], data["subject_id"]
    if y.nunique() < 2:
        raise ValueError(f"El target '{event}' a {horizon} mesos només té una classe (n={len(y)}).")

    res = RiskResult(event, horizon, len(data), float(y.mean()), features=feats)
    oof = data[["subject_id", "target"]].copy()
    for name, model in make_models(impute_all).items():
        pred = np.full(len(y), np.nan)
        for tr, te in group_folds(y, groups, n_splits):
            m = clone(model).fit(X.iloc[tr], y.iloc[tr])
            pred[te] = m.predict_proba(X.iloc[te])[:, 1]
        oof[f"p_{name}"] = pred
        auc, lo, hi = bootstrap_ci(roc_auc_score, y, pred)
        res.metrics[name] = {"auc": auc, "auc_lo": lo, "auc_hi": hi,
                             "brier": float(brier_score_loss(y, pred))}
        res.models[name] = clone(model).fit(X, y)
    res.oof = oof
    return res


# ---------------------------------------------------------------- informes
def save_report(res: RiskResult, X_all: pd.DataFrame, out_dir: Path, model_dir: Path | None = None) -> Path:
    """Desa mètriques (JSON), ROC + calibratge, SHAP / coeficients i els models."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tag = f"{res.event}_{int(res.horizon)}m"
    out = Path(out_dir) / tag
    out.mkdir(parents=True, exist_ok=True)

    (out / "metrics.json").write_text(json.dumps({
        "event": res.event, "horizon_months": res.horizon, "n": res.n,
        "prevalence": res.prevalence, "features": res.features, "models": res.metrics,
    }, indent=2))
    res.oof.to_csv(out / "oof_predictions.csv", index=False)

    y = res.oof["target"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5))
    for name, m in res.metrics.items():
        p = res.oof[f"p_{name}"]
        fpr, tpr, _ = roc_curve(y, p)
        ax1.plot(fpr, tpr, label=f"{name}  AUC {m['auc']:.2f} [{m['auc_lo']:.2f}-{m['auc_hi']:.2f}]")
        frac, mean_p = calibration_curve(y, p, n_bins=10, strategy="quantile")
        ax2.plot(mean_p, frac, marker="o", label=name)
    ax1.plot([0, 1], [0, 1], "k--", lw=0.8)
    ax1.set(xlabel="1 - especificitat", ylabel="Sensibilitat", title=f"ROC · {res.event} a {res.horizon:g} mesos")
    ax2.plot([0, 1], [0, 1], "k--", lw=0.8)
    ax2.set(xlabel="Probabilitat predita", ylabel="Freqüència observada", title="Calibratge")
    ax1.legend(fontsize=8); ax2.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out / "roc_calibration.png", dpi=150); plt.close(fig)

    # Coeficients de la logística (estandarditzats -> comparables)
    lr = res.models["logistic"][-1]
    pd.Series(lr.coef_[0], index=res.features, name="coef_std").sort_values() \
        .to_csv(out / "logistic_coefficients.csv")

    # SHAP de l'XGBoost
    try:
        import shap
        Xs = X_all[res.features]
        xgb = res.models["xgboost"]
        if hasattr(xgb, "steps"):           # pipeline imputador + XGBoost: SHAP sobre les dades imputades
            Xs = pd.DataFrame(xgb[:-1].transform(Xs), columns=res.features, index=Xs.index)
            xgb = xgb[-1]
        sv = shap.TreeExplainer(xgb).shap_values(Xs)
        shap.summary_plot(sv, Xs, show=False)
        plt.tight_layout(); plt.savefig(out / "shap_summary.png", dpi=150); plt.close()
    except Exception as e:  # SHAP no ha de tombar el pipeline
        print(f"[risk] SHAP no disponible: {e}")

    if model_dir is not None:
        import joblib
        Path(model_dir).mkdir(parents=True, exist_ok=True)
        joblib.dump({"models": res.models, "features": res.features, "event": res.event,
                     "horizon": res.horizon, "metrics": res.metrics},
                    Path(model_dir) / f"risk_{tag}.joblib")
    return out
